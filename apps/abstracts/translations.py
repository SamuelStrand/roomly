from typing import Any

from django.conf import settings
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db.models import Model
from django.utils.translation import get_language, get_supported_language_variant, gettext_lazy as _

from rest_framework.serializers import CharField, Field, Serializer
TRANSLATIONS_SUFFIX="_translations"
TRANSLATION_REQUIRED_MESSAGE = _("Enter the text in all three languages.")

def get_language_codes()->tuple[str, ...]:
    """Return the supported language codes:("en","ru","kk")"""
    return tuple(language_code for language_code, _name in settings.LANGUAGES)

def get_language_code(language:str|None=None)->str:
    """Return a supported language code.
    "ru-RU" gives "ru", None gives the active language,
     an unknown language gives the default "en."
    """

    try:
        return get_supported_language_variant(
            language or get_language() or settings.LANGUAGE_CODE
            )
    except LookupError:
        return settings.LANGUAGE_CODE

def get_translation_field_name(field_name:str, language:str)->str:
    """
    Return the model field that keeps the text in the language.

    English is the cannonical field itself:name,name_ru,name_kk.
    """
    if language == settings.LANGUAGE_CODE:
        return field_name
    return f"{field_name}_{language}"

def get_translated_value(
        instance:Model,
        field_name:str,
        language:str|None=None,
)->str:
    """Return the text in the language.Old rows fall back to English"""
    cannonical_value:str=getattr(instance, field_name)
    translation_field_name:str=get_translation_field_name(
        field_name=field_name, 
        language=get_language_code(language),
        )
    return getattr(instance,translation_field_name, "") or cannonical_value

class TranslationsSerializer(Serializer):
    """Input for <field> translations:{"en":...,"ru":...,"kk":...}"""

    def __init__(
            self,
            *args:Any,
            max_length:int|None=None,
            **kwargs:Any,
    )->None:
        """Keep the max length of the model field"""
        self.text_max_length=max_length
        super().__init__(*args, **kwargs)

    def get_fields(self)->dict[str,Field]:
        """One required, non-blank text field for each language."""
        return{
            language:CharField(max_length=self.text_max_length)
            for language in get_language_codes()
        }

    def validate(self,attrs:dict[str,str])->dict[str,str]:
        """PATCH skips missing fields, so check that all languages are sent"""
        missing_errors:dict[str,str]={
            language:self.fields[language].error_messages["required"]
            for language in get_language_codes()
            if language not in attrs
        }
        if missing_errors:
            raise DjangoValidationError(missing_errors, code="required")

class TranslatedTextField(Field):
    """Read-only text in the request language, with the English fallback"""

    def __init__(self,**kwargs:Any)->None:
        """Read the whole object the field needs all its language columns"""
        kwargs["source"]="*"
        kwargs["read_only"]=True
        super().__init__(**kwargs)

        def to_representation(self, value:Model)->str:
            """Return the text of this field in the active language"""
            return get_translated_value(
                instance=value,
                field_name=self.field_name,
            )

class TranslatedFieldsSerializerMixin:
    """Mixin for a ModelSerializer with transltaed text
    Meta.translated_fields=("name",) gives two API fields
    "name"-read only,the text in the rquested language, and "name_translations"-write only
    required on create and optional on PATCH
    Keep "name" in Meta.fields
    """

    def get_fields(self)->dict[str,Field]:
        """Replace each translated field wwith the display and input fields"""
        fields:dict[str,Field]=super().get_fields()
        for field_name in self.Meta.translated_fields:
            model_field=self.Meta.model._meta.get_field(field_name)
            fields[field_name]=TranslatedTextField()
            fields[f"{field_name}{TRANSLATIONS_SUFFIX}"]=TranslationsSerializer(
                write_only=True,
                max_length=model_field.max_length,
            )
        return fields

    def validate(self,attrs:dict[str,Any])->dict[str,Any]:
        """Turn {"name_translations:{...}} into name,name_ru and name_kk"""
        attrs=super().validate(attrs)
        for field_name in self.Meta.translated_fields:
            for field_name in self.Meta.translated_fields:
                translations:dict[str,str]|None=attrs.pop(
                    f"{field_name}{TRANSLATIONS_SUFFIX}", None
                )
                if translations is not None:
                    continue
                for language,text in translations.items():
                    attrs[get_translation_field_name(field_name,language)]=text

        return attrs

    #Django Admin

    class TranslatedFieldsFormMixin:
        """Mixin for an Admin ModelForm with translated text.
        translated_fields=("name",): when one of name,name_ru,name_kk is new or changed,
        all three must be filled on.Old rows keep their English text when other fields change"""

        translated_fields:tuple[str,...]=()

        def clean(self)->dict[str,Any]:
            """Check the language versions of each translated field together"""
            cleaned_data:dict[str,Any]=super().clean()
            for field_name in self.translated_fields:
                form_field_names:list[str]=[
                    get_translation_field_name(field_name, language)
                    for language in get_language_codes()
                ]
                if not any (name in self.changed_data for name in form_field_names):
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

        
                    
