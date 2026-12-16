from unittest.mock import patch

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import IntegrityError, transaction
from rest_framework.test import APITestCase

from apps.api.views import ContractExampleViewSet
from apps.spaces.models import Building, Space, SpaceType
from apps.users.models import CustomUser

LIST_URL = "/api/v1/example/"
VALIDATE_URL = "/api/v1/example/validate/"


class ContractExampleTests(APITestCase):
    """Check the API contract through its routes."""

    @classmethod
    def setUpTestData(cls) -> None:
        """Create an admin and a room."""
        cls.user = CustomUser.objects.create_superuser(
            email="admin@example.com", full_name="Test Admin"
        )
        cls.building = Building.objects.create(name="Main")
        cls.space = Space.objects.create(
            building=cls.building,
            space_type=SpaceType.objects.create(name="Classroom"),
            name="Room 101",
            number="101",
            floor=1,
            capacity=10,
        )

    def setUp(self) -> None:
        """Sign in for the API requests."""
        self.client.force_login(self.user)

    def test_first_page(self) -> None:
        """Check the first page and its next link."""
        response = self.client.get(LIST_URL)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "count": 21,
                "next": f"http://testserver{LIST_URL}?page=2",
                "previous": None,
                "results": [{"number": number} for number in range(1, 21)],
            },
        )

    def test_second_page(self) -> None:
        """Check the last item and the previous link."""
        response = self.client.get(LIST_URL, {"page": 2})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "count": 21,
                "next": None,
                "previous": f"http://testserver{LIST_URL}",
                "results": [{"number": 21}],
            },
        )

    def test_valid_post(self) -> None:
        """Check that valid input is returned."""
        response = self.client.post(VALIDATE_URL, {"number": 1}, format="json")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"number": 1})

    def test_invalid_post(self) -> None:
        """Check the code and message for invalid input."""
        response = self.client.post(VALIDATE_URL, {"number": 0}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json(),
            {
                "errors": {
                    "number": [
                        {
                            "code": "min_value",
                            "message": (
                                "Ensure this value is greater than or equal to 1."
                            ),
                        }
                    ],
                },
            },
        )

    def test_unauthenticated_request(self) -> None:
        """Check that sign-in is required."""
        self.client.logout()
        response = self.client.get(LIST_URL)

        self.assertEqual(response.status_code, 401)
        self.assertEqual(
            response.json(),
            {
                "errors": {
                    "detail": {
                        "code": "not_authenticated",
                        "message": "Authentication credentials were not provided.",
                    },
                },
            },
        )

    def test_django_validation_errors(self) -> None:
        """Check Django field and general validation errors."""
        field_error = ValidationError("Wrong number.", code="wrong_number")
        general_error = ValidationError("Wrong data.")
        general_details = [{"code": "invalid", "message": "Wrong data."}]
        cases = (
            (
                ValidationError(
                    {"number": field_error, NON_FIELD_ERRORS: general_error}
                ),
                {
                    "number": [{"code": "wrong_number", "message": "Wrong number."}],
                    "non_field_errors": general_details,
                },
            ),
            (ValidationError([general_error]), {"non_field_errors": general_details}),
        )
        for error, details in cases:
            with self.subTest(error=error):
                with patch.object(
                    ContractExampleViewSet, "get_queryset", side_effect=error
                ):
                    response = self.client.get(LIST_URL)

                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {"errors": details})

    def test_protected_record(self) -> None:
        """Check the error when a room still uses a building."""
        buildings = Building.objects.filter(pk=self.building.pk)
        with patch.object(
            ContractExampleViewSet, "get_queryset", side_effect=buildings.delete
        ):
            response = self.client.get(LIST_URL)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json(),
            {
                "errors": {
                    "detail": {
                        "code": "protected",
                        "message": "This record is referenced by other records.",
                    },
                },
            },
        )

    def test_supported_constraints(self) -> None:
        """Check the errors for known check and unique constraints."""
        cases = (
            (self.space.pk, {"capacity": 0}, "space_capacity_positive"),
            (
                Space.objects.create(
                    building=self.building,
                    space_type=self.space.space_type,
                    name="Room 102",
                    number="102",
                    floor=1,
                    capacity=10,
                ).pk,
                {"number": self.space.number},
                "space_unique_building_number",
            ),
        )
        for pk, values, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(IntegrityError) as caught, transaction.atomic():
                    Space.objects.filter(pk=pk).update(**values)
                with patch.object(
                    ContractExampleViewSet, "get_queryset", side_effect=caught.exception
                ):
                    response = self.client.get(LIST_URL)

                self.assertEqual(response.status_code, 409)
                self.assertEqual(
                    response.json(),
                    {
                        "errors": {
                            "detail": {
                                "code": code,
                                "message": (
                                    "This operation conflicts with existing data."
                                ),
                            },
                        },
                    },
                )

    def test_unknown_integrity_error(self) -> None:
        """Check that Django logs an unknown database error."""
        with self.assertRaises(IntegrityError) as caught, transaction.atomic():
            Building.objects.create(name=self.building.name)

        self.client.raise_request_exception = False
        with (
            patch.object(
                ContractExampleViewSet, "get_queryset", side_effect=caught.exception
            ),
            self.assertLogs("django.request", level="ERROR") as logs,
        ):
            response = self.client.get(LIST_URL)

        self.assertEqual(response.status_code, 500)
        self.assertIs(response.exc_info[1], caught.exception)
        self.assertEqual(logs.records[0].status_code, 500)

    def test_admin_route(self) -> None:
        """Check that the admin page opens."""
        response = self.client.get("/admin/")

        self.assertEqual(response.status_code, 200)


class LocalizedErrorTest(APITestCase):
    """Check that error codes stay the same while messages are translated"""

    @classmethod
    def setUpTestData(cls) -> None:
        """Create an admin and a building used by a room"""
        cls.user = CustomUser.objects.create_superuser(
            email="admin@example.com", full_name="Test admin"
        )
        cls.building = Building.objects.create(name="Main")
        Space.objects.create(
            building=cls.building,
            space_type=SpaceType.objects.create(name="Classroom"),
            name="Room101",
            number="101",
            floor=1,
            capacity=10,
        )

    def setUp(self) -> None:
        """Sign in for the API requests"""
        self.client.force_login(self.user)

    def use_language(self, language: str) -> None:
        """Save the language: the middleware reads it on each request"""
        CustomUser.objects.filter(pk=self.user.pk).update(preferred_language=language)

    def test_field_error(self) -> None:
        """A DRF field error in three languages"""
        messages = {
            "en": "Ensure this value is greater than or equal to 1.",
            "ru": "Убедитесь, что это значение больше либо равно 1.",
            "kk": "Бұл мән кемінде 1 болуы керек.",
        }
        for language, message in messages.items():
            self.use_language(language)
            with self.subTest(language=language):
                response = self.client.post(VALIDATE_URL, {"number": 0}, format="json")

                self.assertEqual(response.status_code, 400)
                self.assertEqual(
                    response.json(),
                    {"errors": {"number": [{"code": "min_value", "message": message}]}},
                )

    def test_project_error(self) -> None:
        """A ROOMLY conflict error from the project catalog."""
        messages = {
            "en": "This record is referenced by other records.",
            "ru": "На эту запись ссылаются другие записи.",
            "kk": "Бұл жазбаға басқа жазбалар сілтеме жасайды.",
        }

        buildings = Building.objects.filter(pk=self.building.pk)
        for language, message in messages.items():
            self.use_language(language)
            with (
                self.subTest(language=language),
                patch.object(
                    ContractExampleViewSet,
                    "get_queryset",
                    side_effect=buildings.delete,
                ),
            ):
                response = self.client.get(LIST_URL)

                self.assertEqual(response.status_code, 409)
                self.assertEqual(
                    response.json(),
                    {"errors": {"detail": {"code": "protected", "message": message}}},
                )
