from typing import Any

from django.db.models import CharField, Model
from django.forms import ModelForm
from django.test import SimpleTestCase, TestCase
from django.test.utils import isolate_apps
from django.utils.translation import override
from rest_framework.serializers import ModelSerializer, ValidationError

from apps.abstracts.translations import (
    TranslatedFieldsFormMixin,
    TranslatedFieldsSerializerMixin,
    get_language_code,
    get_translated_value,
)
from apps.spaces.models import Building

TRANSLATIONS = {"en": "Main building", "ru": "Главный корпус", "kk": "Негізгі ғимарат"}


def make_example_classes() -> tuple[type[Model], type, type]:
    """Create an example model with a translated name,its serializer and form"""

    class ExampleBuilding(Model):
        """Example model:name is English,name_ru and name_kk are versions"""

        name = CharField(max_length=20)
        name_ru = CharField(max_length=20, blank=True, default="")
        name_kk = CharField(max_length=20, blank=True, default="")

        class Meta:
            """Meta data of the example model"""

            app_label = "abstracts"

    class ExampleBuildingSerializer(TranslatedFieldsSerializerMixin, ModelSerializer):
        """Example serializer that follows the translation contract"""

        class Meta:
            """Meta data of the Serializer"""

            model = ExampleBuilding
            fields = ("id", "name")
            translated_fields = ("name",)

    class ExampleBuildingForm(TranslatedFieldsFormMixin, ModelForm):
        """Example form that follows the translation contract"""

        translated_fields = ("name",)

        class Meta:
            """Meta data of the Form"""

            model = ExampleBuilding
            fields = ("name", "name_ru", "name_kk")

    return ExampleBuilding, ExampleBuildingSerializer, ExampleBuildingForm


class LanguageCodeTest(SimpleTestCase):
    """Check how a langguage code is chosen"""

    def test_language_codes(self) -> None:
        """Supported,regional, unkown and empty codes"""

        cases = (
            ("ru", "ru"),
            ("kk-KZ", "kk"),
            ("de", "en"),
            (None, "en"),
        )
        for language, expected in cases:
            with self.subTest(language=language):
                self.assertEqual(get_language_code(language), expected)

    def test_active_language(self) -> None:
        """Without an argument the active language is used"""
        with override("kk"):
            self.assertEqual(get_language_code(), "kk")


@isolate_apps("apps.abstracts")
class TranslatedFieldsTests(SimpleTestCase):
    """Check the <field>_translations contract on an example model"""

    def setUp(self) -> None:
        """Create the example classes"""
        self.model, self.serializer_class, self.form_class = make_example_classes()

    def test_display_value(self) -> None:
        """Each language shows its text.An old row shows English"""
        building = self.model(id=1, **self.get_model_values(TRANSLATIONS))
        old_building = self.model(id=2, name="Library")

        for language, text in TRANSLATIONS.items():
            with self.subTest(language=language), override(language):
                self.assertEqual(
                    self.serializer_class(building).data, {"id": 1, "name": text}
                )
                self.assertEqual(get_translated_value(old_building, "name"), "Library")

    def test_create_input(self) -> None:
        """The translations object is saved into three model fields"""
        serializer = self.serializer_class(data={"name_translations": TRANSLATIONS})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data, self.get_model_values(TRANSLATIONS))

    def test_invalid_input(self) -> None:
        """Missing,blank ,too long and partial translations are rejected"""
        cases: tuple[tuple[dict[str, Any], bool, dict[str, Any]], ...] = (
            ({}, False, {"name_translations": ["required"]}),
            (
                {"name_translations": {**TRANSLATIONS, "kk": " "}},
                False,
                {"name_translations": {"kk": ["blank"]}},
            ),
            (
                {"name_translations": {**TRANSLATIONS, "ru": "x" * 21}},
                False,
                {"name_translations": {"ru": ["max_length"]}},
            ),
            (
                {"name_translations": {"en": "Main"}},
                True,
                {"name_translations": {"ru": ["required"], "kk": ["required"]}},
            ),
        )

        for data, partial, codes in cases:
            with self.subTest(data=data, partial=partial):
                serializer = self.serializer_class(data=data, partial=partial)

                with self.assertRaises(ValidationError) as context:
                    serializer.is_valid(raise_exception=True)
                self.assertEqual(context.exception.get_codes(), codes)

    def test_patch_without_text(self) -> None:
        """PATCH of other fields keeps the stored text"""
        serializer = self.serializer_class(
            self.model(id=2, name="Library"), data={}, partial=True
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data, {})

    def test_admin_form(self) -> None:
        """A new text needs all languages,old rows can stay English only"""
        new_form = self.form_class(data={"name": "Main", "name_ru": "", "name_kk": ""})
        old_building = self.model(id=2, name="Library")
        old_building._state.adding = False
        old_form = self.form_class(
            data={"name": "Library", "name_ru": "", "name_kk": ""},
            instance=old_building,
        )
        self.assertEqual(
            new_form.errors.get_json_data(),
            {
                "name_ru": [
                    {
                        "message": "Enter the text in all three languages.",
                        "code": "translation_required",
                    }
                ],
                "name_kk": [
                    {
                        "message": "Enter the text in all three languages.",
                        "code": "translation_required",
                    }
                ],
            },
        )
        self.assertTrue(old_form.is_valid(), old_form.errors)

    def test_admin_form_with_initial_name(self) -> None:
        """A new row needs all languages even when the name was prefilled"""
        form = self.form_class(
            initial={"name": "Main"},
            data={"name": "Main", "name_ru": "", "name_kk": ""},
        )

        self.assertNotIn("name", form.changed_data)
        self.assertEqual(
            sorted(form.errors.as_data()),
            ["name_kk", "name_ru"],
        )

    def get_model_values(self, translations: dict[str, str]) -> dict[str, str]:
        """Return the model field values for the translations"""
        return {
            "name": translations["en"],
            "name_ru": translations["ru"],
            "name_kk": translations["kk"],
        }


class TranslatedUniqueTests(TestCase):
    """Check that the English text keeps the model rules, such as unique=True"""

    class BuildingSerializer(TranslatedFieldsSerializerMixin, ModelSerializer):
        """Building with a translated unique name"""

        class Meta:
            """Meta data of the Serializer"""

            model = Building
            fields = ("id", "name")
            translated_fields = ("name",)

    def test_duplicate_name(self) -> None:
        """A second building with the same English name gets 400, not 500"""
        Building.objects.create(name="Main building")
        serializer = self.BuildingSerializer(data={"name_translations": TRANSLATIONS})

        with self.assertRaises(ValidationError) as context:
            serializer.is_valid(raise_exception=True)
        self.assertEqual(
            context.exception.get_codes(),
            {"name_translations": {"en": ["unique"]}},
        )

    def test_same_name_on_update(self) -> None:
        """A building can keep its own name when its translations change"""
        building = Building.objects.create(name="Main building")
        serializer = self.BuildingSerializer(
            building, data={"name_translations": TRANSLATIONS}, partial=True
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
