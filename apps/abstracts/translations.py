# Python modules
from typing import Any

# Django modules
from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Model
from django.utils.translation import get_language, get_supported_language_variant
from django.utils.translation import gettext_lazy as _

# Django REST Framework
from rest_framework.serializers import CharField, Field, Serializer, ValidationError

TRANSLATIONS_SUFFIX = "_translations"
TRANSLATION_REQUIRED_MESSAGE = _("Enter the text in all three languages.")


# ----------------------------------------------
# Language codes and stored text
#
def get_language_codes() -> tuple[str, ...]:
    """Return the supported language codes: ("en", "ru", "kk")."""
    return tuple(language_code for language_code, _name in settings.LANGUAGES)


def get_language_code(language: str | None = None) -> str:
    """
    Return a supported language code.

    "ru-RU" gives "ru", None gives the active language,
    an unknown language gives the default "en".
    """
    try:
        return get_supported_language_variant(
            language or get_language() or settings.LANGUAGE_CODE
        )
    except LookupError:
        return settings.LANGUAGE_CODE


def get_translation_field_name(field_name: str, language: str) -> str:
    """
    Return the model field that keeps the text in the language.

    English is the canonical field itself: name, name_ru, name_kk.
    """
    if language == settings.LANGUAGE_CODE:
        return field_name
    return f"{field_name}_{language}"


def get_translated_value(
    instance: Model,
    field_name: str,
    language: str | None = None,
) -> str:
    """Return the text in the language. Old rows fall back to English."""
    canonical_value: str = getattr(instance, field_name)
    translation_field_name: str = get_translation_field_name(
        field_name=field_name,
        language=get_language_code(language),
    )
    return getattr(instance, translation_field_name, "") or canonical_value


def get_translations(instance: Model, field_name: str) -> dict[str, str]:
    """All saved versions of the text :{"en":...,"ru":..,"kk":...}
    Used by detail responses and by event snapshots"""
    return {
        language: getattr(
            instance,
            get_translation_field_name(field_name=field_name, language=language),
        )
        for language in get_language_codes()
    }


# ----------------------------------------------
# Django REST Framework
#
class TranslationsSerializer(Serializer):
    """Input for <field>_translations: {"en": ..., "ru": ..., "kk": ...}."""

    def __init__(
        self,
        *args: Any,
        max_length: int | None = None,
        **kwargs: Any,
    ) -> None:
        """Keep the max length of the model field."""
        self.text_max_length = max_length
        super().__init__(*args, **kwargs)

    def get_fields(self) -> dict[str, Field]:
        """One required, non-blank text field for each language."""
        return {
            language: CharField(max_length=self.text_max_length)
            for language in get_language_codes()
        }

    def validate(self, attrs: dict[str, str]) -> dict[str, str]:
        """PATCH skips missing fields, so check that all languages are sent."""
        missing_errors: dict[str, str] = {
            language: self.fields[language].error_messages["required"]
            for language in get_language_codes()
            if language not in attrs
        }
        if missing_errors:
            raise ValidationError(missing_errors, code="required")
        return attrs


class TranslatedTextField(Field):
    """Read-only text in the request language, with the English fallback."""

    def __init__(self, **kwargs: Any) -> None:
        """Read the whole object: the field needs all its language columns."""
        kwargs["source"] = "*"
        kwargs["read_only"] = True
        super().__init__(**kwargs)

    def to_representation(self, value: Model) -> str:
        """Return the text of this field in the active language."""
        return get_translated_value(instance=value, field_name=self.field_name)


class TranslatedFieldsSerializerMixin:
    """
    Mixin for a ModelSerializer with translated text.

    Meta.translated_fields = ("name",) gives two API fields:
    - "name": read only, the text in the request language;
    - "name_translations": write only, {"en", "ru", "kk"},
      required on create and optional on PATCH.

    Keep "name" in Meta.fields. Don't add "name_ru", "name_kk"
    or "name_translations" there.

    Fields in single_text_fields also accept one text for every language.
    """

    single_text_fields: tuple[str, ...] = ()

    def get_fields(self) -> dict[str, Field]:
        """Replace each translated field with the display and input fields."""
        fields: dict[str, Field] = super().get_fields()
        self.canonical_fields: dict[str, Field] = {}
        for field_name in self.Meta.translated_fields:
            model_field = self.Meta.model._meta.get_field(field_name)
            canonical_field: Field = fields[field_name]
            self.canonical_fields[field_name] = canonical_field
            single_text = field_name in self.single_text_fields
            if single_text:
                canonical_field.required = False
                canonical_field.write_only = True
            else:
                canonical_field.bind(field_name=field_name, parent=self)
                fields[field_name] = TranslatedTextField()
            fields[f"{field_name}{TRANSLATIONS_SUFFIX}"] = TranslationsSerializer(
                required=not single_text,
                write_only=True,
                max_length=model_field.max_length,
            )
        return fields

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Turn {"name_translations": {...}} into name, name_ru and name_kk."""
        attrs = super().validate(attrs)
        for field_name in self.Meta.translated_fields:
            translations_key = f"{field_name}{TRANSLATIONS_SUFFIX}"
            translations = attrs.pop(translations_key, None)
            if field_name in self.single_text_fields:
                text = attrs.pop(field_name, None)
                if text is not None:
                    if translations is not None:
                        raise ValidationError(
                            {field_name: _("Provide one text or its translations.")}
                        )
                    if self.instance is None or (
                        get_translated_value(self.instance, field_name) != text
                    ):
                        for language in get_language_codes():
                            attrs[get_translation_field_name(field_name, language)] = (
                                text
                            )
                    continue
                if translations is None and not self.partial:
                    raise ValidationError(
                        {
                            field_name: self.fields[field_name].error_messages[
                                "required"
                            ]
                        },
                        code="required",
                    )
            if translations is None:
                continue
            translations[settings.LANGUAGE_CODE] = self.validate_canonical_text(
                field_name=field_name,
                text=translations[settings.LANGUAGE_CODE],
            )
            for language, text in translations.items():
                attrs[get_translation_field_name(field_name, language)] = text
        return attrs

    def to_representation(self, instance: Model) -> dict[str, Any]:
        data = super().to_representation(instance)
        for field_name in self.single_text_fields:
            data[field_name] = get_translated_value(instance, field_name)
        return data

    def validate_canonical_text(self, field_name: str, text: str) -> str:
        """Check the English text with the model rules, such as unique=True."""
        try:
            return self.canonical_fields[field_name].run_validation(text)
        except ValidationError as error:
            raise ValidationError(
                {
                    f"{field_name}{TRANSLATIONS_SUFFIX}": {
                        settings.LANGUAGE_CODE: error.detail,
                    }
                }
            ) from error


# ----------------------------------------------
# Django Admin
#
class TranslatedFieldsFormMixin:
    """
    Mixin for an Admin ModelForm with translated text.

    translated_fields = ("name",): a new row, or a row where one of
    name, name_ru, name_kk changed, needs all three filled in.
    Old rows keep their English text when other fields change.
    """

    translated_fields: tuple[str, ...] = ()

    def clean(self) -> dict[str, Any]:
        """Check the language versions of each translated field together."""
        cleaned_data: dict[str, Any] = super().clean()
        for field_name in self.translated_fields:
            form_field_names: list[str] = [
                get_translation_field_name(field_name, language)
                for language in get_language_codes()
            ]
            is_text_changed: bool = any(
                name in self.changed_data for name in form_field_names
            )
            if not self.instance._state.adding and not is_text_changed:
                continue
            for name in form_field_names:
                if not cleaned_data.get(name):
                    self.add_error(
                        name,
                        DjangoValidationError(
                            TRANSLATION_REQUIRED_MESSAGE,
                            code="translation_required",
                        ),
                    )
        return cleaned_data
