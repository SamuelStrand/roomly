from typing import Any

from django.contrib.auth.models import Permission
from django.db.models import Model
from rest_framework.test import APITestCase

from apps.spaces.models import Building, Equipment, Space, SpaceEquipment, SpaceType
from apps.users.models import CustomUser

PASSWORD = "Room-booking-2026"
TRANSLATIONS = {"en": "Main building", "ru": "Главный корпус", "kk": "Бас ғимарат"}
NEW_TRANSLATIONS = {
    "en": "Library",
    "ru": "Библиотека",
    "kk": "Кітапхана",
}

CATALOG_RESOURCES = (
    ("/api/v1/buildings/", Building),
    ("/api/v1/space-types/", SpaceType),
    ("/api/v1/equipment/", Equipment),
)


class CatalogTests(APITestCase):
    """CRUD, permissions and translations of the three catalog resources."""

    @classmethod
    def setUpTestData(cls) -> None:
        """Create a regular account, a catalog operator and a read-only staff user."""
        cls.user = CustomUser.objects.create_user(
            email="student@example.com", full_name="Student", password=PASSWORD
        )
        cls.operator = CustomUser.objects.create_user(
            email="operator@example.com", full_name="Operator", password=PASSWORD
        )
        cls.operator.is_staff = True
        cls.operator.save()
        cls.operator.user_permissions.set(
            Permission.objects.filter(
                content_type__app_label="spaces",
                codename__regex=r"^(view|add|change|delete)_(building|spacetype|equipment)$",
            )
        )
        cls.viewer = CustomUser.objects.create_user(
            email="viewer@example.com", full_name="Viewer", password=PASSWORD
        )
        cls.viewer.is_staff = True
        cls.viewer.save()
        cls.viewer.user_permissions.set(
            Permission.objects.filter(
                content_type__app_label="spaces", codename__startswith="view_"
            )
        )

    def sign_in(self, user: CustomUser, language: str = "en") -> None:
        """Sign in and save the language: the middleware reads it."""
        CustomUser.objects.filter(pk=user.pk).update(preferred_language=language)
        self.client.force_login(user)

    def create_record(self, model: type[Model]) -> Model:
        """Create a record with all three name versions."""
        return model.objects.create(
            name=TRANSLATIONS["en"],
            name_ru=TRANSLATIONS["ru"],
            name_kk=TRANSLATIONS["kk"],
        )

    def get_error_codes(self, response: Any) -> dict[str, Any]:
        """Return only the codes of an error response."""

        def codes(value: Any) -> Any:
            if isinstance(value, list):
                return [codes(item) for item in value]
            if "code" in value:
                return value["code"]
            return {key: codes(item) for key, item in value.items()}

        return codes(response.json()["errors"])

    def test_crud(self) -> None:
        """An operator can create, list, read, change and delete each resource."""
        self.sign_in(self.operator)
        for url, model in CATALOG_RESOURCES:
            with self.subTest(url=url):
                response = self.client.post(
                    url, {"name_translations": TRANSLATIONS}, format="json"
                )
                self.assertEqual(response.status_code, 201)
                record_id: int = response.json()["id"]
                detail_url = f"{url}{record_id}/"

                response = self.client.get(url)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["count"], 1)

                response = self.client.patch(
                    detail_url, {"name_translations": NEW_TRANSLATIONS}, format="json"
                )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json(), {"id": record_id, "name": "Library"})

                response = self.client.delete(detail_url)
                self.assertEqual(response.status_code, 204)
                self.assertFalse(model.objects.filter(pk=record_id).exists())

    def test_translations(self) -> None:
        """The name follows the account language. Old rows show English."""
        building = self.create_record(Building)
        old_building = Building.objects.create(name="Library")
        for language, name in TRANSLATIONS.items():
            with self.subTest(language=language):
                self.sign_in(self.user, language)

                response = self.client.get(f"/api/v1/buildings/{building.pk}/")
                old_response = self.client.get(f"/api/v1/buildings/{old_building.pk}/")

                self.assertEqual(response.json()["name"], name)
                self.assertEqual(old_response.json()["name"], "Library")

    def test_saved_translations(self) -> None:
        """POST stores all three versions in the model fields."""
        self.sign_in(self.operator)

        response = self.client.post(
            "/api/v1/equipment/", {"name_translations": TRANSLATIONS}, format="json"
        )

        equipment = Equipment.objects.get(pk=response.json()["id"])
        self.assertEqual(
            (equipment.name, equipment.name_ru, equipment.name_kk),
            (TRANSLATIONS["en"], TRANSLATIONS["ru"], TRANSLATIONS["kk"]),
        )

    def test_invalid_input(self) -> None:
        """Duplicate, missing and blank names are rejected without a new row."""
        self.create_record(SpaceType)
        self.sign_in(self.operator)
        cases = (
            (
                {"name_translations": TRANSLATIONS},
                {"name_translations": {"en": ["unique"]}},
            ),
            ({}, {"name_translations": ["required"]}),
            (
                {"name_translations": {**NEW_TRANSLATIONS, "kk": " "}},
                {"name_translations": {"kk": ["blank"]}},
            ),
        )
        for data, codes in cases:
            with self.subTest(data=data):
                response = self.client.post("/api/v1/space-types/", data, format="json")

                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.get_error_codes(response), codes)
                self.assertEqual(SpaceType.objects.count(), 1)

    def test_protected_delete(self) -> None:
        """A building, type or equipment used by a room is kept and gives 409."""
        building = self.create_record(Building)
        space_type = self.create_record(SpaceType)
        equipment = self.create_record(Equipment)
        space = Space.objects.create(
            building=building,
            space_type=space_type,
            name="Room 101",
            number="101",
            floor=1,
            capacity=10,
        )
        SpaceEquipment.objects.create(space=space, equipment=equipment)
        self.sign_in(self.operator)
        for (url, model), record in zip(
            CATALOG_RESOURCES, (building, space_type, equipment), strict=True
        ):
            with self.subTest(url=url):
                response = self.client.delete(f"{url}{record.pk}/")

                self.assertEqual(response.status_code, 409)
                self.assertEqual(self.get_error_codes(response), {"detail": "protected"})
                self.assertTrue(model.objects.filter(pk=record.pk).exists())

    def test_regular_account(self) -> None:
        """A regular account can read the catalog but not change it."""
        building = self.create_record(Building)
        detail_url = f"/api/v1/buildings/{building.pk}/"
        self.sign_in(self.user)

        self.assertEqual(self.client.get("/api/v1/buildings/").status_code, 200)
        self.assertEqual(self.client.get(detail_url).status_code, 200)
        requests = (
            self.client.post(
                "/api/v1/buildings/",
                {"name_translations": NEW_TRANSLATIONS},
                format="json",
            ),
            self.client.patch(
                detail_url, {"name_translations": NEW_TRANSLATIONS}, format="json"
            ),
            self.client.delete(detail_url),
        )
        for response in requests:
            with self.subTest(method=response.request["REQUEST_METHOD"]):
                self.assertEqual(response.status_code, 403)
        building.refresh_from_db()
        self.assertEqual(building.name, TRANSLATIONS["en"])

    def test_staff_without_permission(self) -> None:
        """Staff with only the view permission cannot add, change or delete."""
        equipment = self.create_record(Equipment)
        self.sign_in(self.viewer)

        responses = (
            self.client.post(
                "/api/v1/equipment/",
                {"name_translations": NEW_TRANSLATIONS},
                format="json",
            ),
            self.client.patch(
                f"/api/v1/equipment/{equipment.pk}/",
                {"name_translations": NEW_TRANSLATIONS},
                format="json",
            ),
            self.client.delete(f"/api/v1/equipment/{equipment.pk}/"),
        )
        for response in responses:
            with self.subTest(method=response.request["REQUEST_METHOD"]):
                self.assertEqual(response.status_code, 403)

    def test_anonymous_and_put(self) -> None:
        """Anonymous requests get 403 and PUT is not supported."""
        building = self.create_record(Building)

        self.assertEqual(self.client.get("/api/v1/buildings/").status_code, 403)
        self.sign_in(self.operator)
        response = self.client.put(
            f"/api/v1/buildings/{building.pk}/",
            {"name_translations": NEW_TRANSLATIONS},
            format="json",
        )
        self.assertEqual(response.status_code, 405)