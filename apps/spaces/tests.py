import csv
import io
from datetime import date, datetime, time, timedelta
from typing import Any
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.models import Model
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone, translation
from kombu.exceptions import OperationalError
from redis.exceptions import ConnectionError as RedisConnectionError
from rest_framework.test import APITestCase

from apps.bookings.models import Booking
from apps.schedules.models import OpeningHours
from apps.spaces import catalog, exports, usage
from apps.spaces.models import Building, Equipment, Space, SpaceEquipment, SpaceType
from apps.spaces.tasks import (
    build_room_usage_summary,
    export_room_inventory,
    refresh_catalog_cache,
)
from apps.users.models import CustomUser
from settings.beat import BEAT_SCHEDULE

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
                data = response.json()
                self.assertEqual((data["id"], data["name"]), (record_id, "Library"))
                self.assertEqual(data["name_translations"], NEW_TRANSLATIONS)
                self.assertEqual(data, self.client.get(detail_url).json())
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

    def test_name_filter(self) -> None:
        """?name= searches the displayed name in EN, RU and KK; count follows."""
        self.create_record(Building)
        Building.objects.create(name="Sport hall", name_ru="Спортзал", name_kk="")
        cases = (
            ("en", "main", ["Main building"]),
            ("ru", "Главный", ["Главный корпус"]),
            ("kk", "ғимарат", ["Бас ғимарат"]),
            # Empty Kazakh name: the English fallback is searched.
            ("kk", "sport", ["Sport hall"]),
        )
        for language, text, names in cases:
            with self.subTest(language=language, text=text):
                self.sign_in(self.user, language)
                response = self.client.get("/api/v1/buildings/", {"name": text})
                self.assertEqual(response.status_code, 200)
                data = response.json()
                self.assertEqual([row["name"] for row in data["results"]], names)
                self.assertEqual(data["count"], len(names))

    def test_lookup_list_and_detail_classes(self) -> None:
        """The list is short, the detail adds translations, input is write only."""
        building = self.create_record(Building)
        self.sign_in(self.user)
        row = self.client.get("/api/v1/buildings/").json()["results"][0]
        detail = self.client.get(f"/api/v1/buildings/{building.pk}/").json()
        self.assertEqual(set(row), {"id", "name"})
        self.assertEqual(detail["name_translations"], TRANSLATIONS)

    def test_student_cannot_write_lookups(self) -> None:
        """A student gets 403 on POST; a malformed translation is a field error."""
        self.sign_in(self.user)
        response = self.client.post(
            "/api/v1/buildings/", {"name_translations": TRANSLATIONS}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        self.sign_in(self.operator)
        response = self.client.post(
            "/api/v1/buildings/", {"name_translations": {"en": "X"}}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("name_translations", response.json()["errors"])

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
                self.assertEqual(
                    self.get_error_codes(response), {"detail": "protected"}
                )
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
        """Anonymous requests get 401 and PUT is not supported."""
        building = self.create_record(Building)

        self.assertEqual(self.client.get("/api/v1/buildings/").status_code, 401)
        self.sign_in(self.operator)
        response = self.client.put(
            f"/api/v1/buildings/{building.pk}/",
            {"name_translations": NEW_TRANSLATIONS},
            format="json",
        )
        self.assertEqual(response.status_code, 405)


ROOM_TRANSLATIONS = {"en": "Lecture hall", "ru": "Лекционный зал", "kk": "Дәрісхана"}


class SpaceTests(APITestCase):
    """CRUD, visibility and permissions of rooms and their equipment links."""

    sign_in = CatalogTests.sign_in
    get_error_codes = CatalogTests.get_error_codes

    @classmethod
    def setUpTestData(cls) -> None:
        """Create accounts, two buildings, a type, equipment and two rooms."""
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
                codename__regex=r"^(view|add|change|delete)_(space|spaceequipment)$",
            )
        )
        cls.main = Building.objects.create(name="Main", name_ru="Главный")
        cls.library = Building.objects.create(name="Library")
        cls.classroom = SpaceType.objects.create(name="Classroom")
        cls.projector = Equipment.objects.create(name="Projector", name_ru="Проектор")
        cls.board = Equipment.objects.create(name="Board")
        cls.room = Space.objects.create(
            building=cls.main,
            space_type=cls.classroom,
            name="Room 101",
            number="101",
            floor=1,
            capacity=30,
        )
        cls.closed_room = Space.objects.create(
            building=cls.library,
            space_type=cls.classroom,
            name="Old room",
            number="1",
            floor=1,
            capacity=10,
            is_active=False,
        )
        cls.link = SpaceEquipment.objects.create(
            space=cls.room, equipment=cls.projector
        )
        SpaceEquipment.objects.create(space=cls.closed_room, equipment=cls.board)

    def room_data(self, **values: Any) -> dict[str, Any]:
        """Input for a new room in the main building."""
        return {
            "building": self.main.pk,
            "space_type": self.classroom.pk,
            "name_translations": ROOM_TRANSLATIONS,
            "number": "202",
            "floor": 2,
            "capacity": 50,
            **values,
        }

    def get_ids(self, url: str, **params: Any) -> list[int]:
        """Ids on the first page of a list."""
        response = self.client.get(url, params)
        self.assertEqual(response.status_code, 200)
        return [item["id"] for item in response.json()["results"]]

    def test_room_crud(self) -> None:
        """An operator can create, read, change and delete a room."""
        self.sign_in(self.operator)

        response = self.client.post("/api/v1/spaces/", self.room_data(), format="json")
        self.assertEqual(response.status_code, 201)
        room_id: int = response.json()["id"]
        detail_url = f"/api/v1/spaces/{room_id}/"

        response = self.client.get(detail_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "Lecture hall")

        response = self.client.patch(detail_url, {"capacity": 60}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Space.objects.get(pk=room_id).capacity, 60)

        response = self.client.delete(detail_url)
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Space.objects.filter(pk=room_id).exists())

    def test_link_filters(self) -> None:
        """?space=&equipment= returns the exact pair; bad ids give 400."""
        SpaceEquipment.objects.create(space=self.room, equipment=self.board)
        self.sign_in(self.operator)
        ids = self.get_ids(
            "/api/v1/space-equipment/",
            space=self.room.pk,
            equipment=self.projector.pk,
        )
        self.assertEqual(ids, [self.link.pk])
        response = self.client.get("/api/v1/space-equipment/", {"space": "abc"})
        self.assertEqual(response.status_code, 400)

    def test_duplicate_link(self) -> None:
        """The same pair twice is rejected and no row is added."""
        self.sign_in(self.operator)
        before = SpaceEquipment.objects.count()
        response = self.client.post(
            "/api/v1/space-equipment/",
            {"space": self.room.pk, "equipment": self.projector.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(SpaceEquipment.objects.count(), before)

    def test_student_does_not_see_inactive_room_links(self) -> None:
        """Links of an inactive room are hidden even with ?space=."""
        self.sign_in(self.user)
        ids = self.get_ids("/api/v1/space-equipment/", space=self.closed_room.pk)
        self.assertEqual(ids, [])

    def test_room_write_answers_with_detail(self) -> None:
        """POST validates with the write class and answers like detail GET."""
        self.sign_in(self.operator)
        response = self.client.post("/api/v1/spaces/", self.room_data(), format="json")
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(data["name_translations"], ROOM_TRANSLATIONS)
        self.assertEqual(data, self.client.get(f"/api/v1/spaces/{data['id']}/").json())

    def test_room_list_query_count(self) -> None:
        """The room list needs the same number of queries for 2 and 12 rooms."""
        self.sign_in(self.operator)

        def count_queries() -> int:
            with CaptureQueriesContext(connection) as queries:
                self.client.get("/api/v1/spaces/")
            return len(queries)

        small = count_queries()
        for number in range(10):
            room = Space.objects.create(
                building=self.main,
                space_type=self.classroom,
                name=f"Room {number}",
                number=f"9{number}",
                floor=1,
                capacity=10,
            )
            SpaceEquipment.objects.create(space=room, equipment=self.board)
        self.assertEqual(count_queries(), small)

    def test_room_output(self) -> None:
        """Names of the room, building and equipment follow the account language."""
        Space.objects.filter(pk=self.room.pk).update(name_ru="Аудитория 101")
        self.sign_in(self.user, "ru")

        response = self.client.get(f"/api/v1/spaces/{self.room.pk}/")
        data = response.json()
        for key in ("name_translations", "created_at", "updated_at"):
            data.pop(key)

        self.assertEqual(
            data,
            {
                "id": self.room.pk,
                "building": self.main.pk,
                "building_name": "Главный",
                "space_type": self.classroom.pk,
                "space_type_name": "Classroom",
                "name": "Аудитория 101",
                "number": "101",
                "floor": 1,
                "capacity": 30,
                "is_active": True,
                "equipment": [{"id": self.projector.pk, "name": "Проектор"}],
            },
        )

    def test_invalid_room(self) -> None:
        """A duplicate number in one building and a zero capacity are rejected."""
        self.sign_in(self.operator)
        cases = (
            self.room_data(number="101"),
            self.room_data(capacity=0),
        )
        for data in cases:
            with self.subTest(data=data):
                response = self.client.post("/api/v1/spaces/", data, format="json")

                self.assertEqual(response.status_code, 400)
                self.assertEqual(Space.objects.count(), 2)

        response = self.client.post(
            "/api/v1/spaces/",
            self.room_data(building=self.library.pk, number="101"),
            format="json",
        )
        self.assertEqual(response.status_code, 201)

    def test_filters(self) -> None:
        """The list filters by building, type, capacity and equipment."""
        other = Space.objects.create(
            building=self.library,
            space_type=self.classroom,
            name="Reading room",
            number="2",
            floor=1,
            capacity=80,
        )
        self.sign_in(self.user)
        cases = (
            ({"building": self.main.pk}, [self.room.pk]),
            ({"building": self.library.pk}, [other.pk]),
            ({"min_capacity": 50}, [other.pk]),
            ({"equipment": self.projector.pk}, [self.room.pk]),
            ({"space_type": self.classroom.pk}, [other.pk, self.room.pk]),
        )
        for params, ids in cases:
            with self.subTest(params=params):
                self.assertEqual(
                    sorted(self.get_ids("/api/v1/spaces/", **params)), sorted(ids)
                )

        response = self.client.get("/api/v1/spaces/", {"min_capacity": "many"})
        self.assertEqual(response.status_code, 400)

    def test_inactive_rooms(self) -> None:
        """Regular accounts don't see inactive rooms or their links. Staff do."""
        self.sign_in(self.user)
        self.assertEqual(self.get_ids("/api/v1/spaces/"), [self.room.pk])
        self.assertEqual(
            self.get_ids("/api/v1/spaces/", is_active="false"), [self.room.pk]
        )
        self.assertEqual(
            self.client.get(f"/api/v1/spaces/{self.closed_room.pk}/").status_code, 404
        )
        self.assertEqual(self.get_ids("/api/v1/space-equipment/"), [self.link.pk])

        self.sign_in(self.operator)
        self.assertEqual(
            self.get_ids("/api/v1/spaces/", is_active="false"), [self.closed_room.pk]
        )
        self.assertEqual(len(self.get_ids("/api/v1/space-equipment/")), 2)

    def test_deactivate(self) -> None:
        """PATCH is_active=false hides the room from regular accounts."""
        self.sign_in(self.operator)

        response = self.client.patch(
            f"/api/v1/spaces/{self.room.pk}/", {"is_active": False}, format="json"
        )

        self.assertEqual(response.status_code, 200)
        self.sign_in(self.user)
        self.assertEqual(self.get_ids("/api/v1/spaces/"), [])

    def test_protected_room(self) -> None:
        """A room with opening hours is kept, DELETE answers 409."""
        OpeningHours.objects.create(
            space=self.room, weekday=0, opens_at="09:00", closes_at="18:00"
        )
        self.sign_in(self.operator)

        response = self.client.delete(f"/api/v1/spaces/{self.room.pk}/")

        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.get_error_codes(response), {"detail": "protected"})
        self.assertTrue(Space.objects.filter(pk=self.room.pk).exists())

    def test_link_crud(self) -> None:
        """Links can be created, changed and removed. Room and equipment stay."""
        self.sign_in(self.operator)

        response = self.client.post(
            "/api/v1/space-equipment/",
            {"space": self.room.pk, "equipment": self.board.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        link_id: int = response.json()["id"]

        response = self.client.post(
            "/api/v1/space-equipment/",
            {"space": self.room.pk, "equipment": self.board.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.get_error_codes(response), {"non_field_errors": ["unique"]}
        )

        response = self.client.patch(
            f"/api/v1/space-equipment/{self.link.pk}/",
            {"equipment": self.board.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

        response = self.client.delete(f"/api/v1/space-equipment/{link_id}/")
        self.assertEqual(response.status_code, 204)
        self.assertFalse(SpaceEquipment.objects.filter(pk=link_id).exists())
        self.assertTrue(Space.objects.filter(pk=self.room.pk).exists())
        self.assertTrue(Equipment.objects.filter(pk=self.board.pk).exists())

    def test_invalid_link(self) -> None:
        """A link to a missing room or equipment is rejected."""
        self.sign_in(self.operator)

        response = self.client.post(
            "/api/v1/space-equipment/",
            {"space": 999, "equipment": self.board.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.get_error_codes(response), {"space": ["does_not_exist"]})

    def test_regular_account(self) -> None:
        """A regular account can read rooms and links but not change them."""
        self.sign_in(self.user)
        responses = (
            self.client.post("/api/v1/spaces/", self.room_data(), format="json"),
            self.client.patch(
                f"/api/v1/spaces/{self.room.pk}/", {"capacity": 1}, format="json"
            ),
            self.client.delete(f"/api/v1/spaces/{self.room.pk}/"),
            self.client.post(
                "/api/v1/space-equipment/",
                {"space": self.room.pk, "equipment": self.board.pk},
                format="json",
            ),
            self.client.delete(f"/api/v1/space-equipment/{self.link.pk}/"),
        )
        for response in responses:
            with self.subTest(
                method=response.request["REQUEST_METHOD"],
                path=response.request["PATH_INFO"],
            ):
                self.assertEqual(response.status_code, 403)
        self.room.refresh_from_db()
        self.assertEqual(self.room.capacity, 30)


CATALOG_URL = "/api/v1/spaces/catalog/"
LOCAL_CACHE = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}


@override_settings(CACHES=LOCAL_CACHE)
class CatalogCacheTests(APITestCase):
    """The cached room catalog: hits, languages, invalidation and Redis errors."""

    sign_in = CatalogTests.sign_in

    @classmethod
    def setUpTestData(cls) -> None:
        """Create an account, a building, a type, equipment and two rooms."""
        cls.user = CustomUser.objects.create_user(
            email="student@example.com", full_name="Student", password=PASSWORD
        )
        cls.main = Building.objects.create(name="Main", name_ru="Главный")
        cls.classroom = SpaceType.objects.create(name="Classroom", name_ru="Аудитория")
        cls.projector = Equipment.objects.create(name="Projector", name_ru="Проектор")
        cls.room = Space.objects.create(
            building=cls.main,
            space_type=cls.classroom,
            name="Room 101",
            name_ru="Комната 101",
            number="101",
            floor=1,
            capacity=30,
        )
        SpaceEquipment.objects.create(space=cls.room, equipment=cls.projector)
        Space.objects.create(
            building=cls.main,
            space_type=cls.classroom,
            name="Old room",
            number="1",
            floor=1,
            capacity=10,
            is_active=False,
        )

    def setUp(self) -> None:
        """Start every test with an empty cache."""
        cache.clear()

    def get_catalog(self) -> list[dict[str, Any]]:
        """GET the catalog and check the status."""
        response = self.client.get(CATALOG_URL)
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_snapshot(self) -> None:
        """Only active rooms, localized names and no staff fields."""
        self.sign_in(self.user, "ru")

        self.assertEqual(
            self.get_catalog(),
            [
                {
                    "id": self.room.pk,
                    "name": "Комната 101",
                    "number": "101",
                    "floor": 1,
                    "capacity": 30,
                    "building": {"id": self.main.pk, "name": "Главный"},
                    "space_type": {"id": self.classroom.pk, "name": "Аудитория"},
                    "equipment": [{"id": self.projector.pk, "name": "Проектор"}],
                }
            ],
        )

    def test_cache_hit(self) -> None:
        """The second read comes from the cache, the database is read once."""
        self.sign_in(self.user)

        with patch.object(
            catalog, "build_catalog", wraps=catalog.build_catalog
        ) as build:
            first = self.get_catalog()
            second = self.get_catalog()

        self.assertEqual(first, second)
        self.assertEqual(build.call_count, 1)

    def test_languages_are_cached_apart(self) -> None:
        """Each language has its own snapshot."""
        names: dict[str, str] = {}
        for language in ("ru", "en"):
            self.sign_in(self.user, language)
            names[language] = self.get_catalog()[0]["name"]

        self.assertEqual(names, {"ru": "Комната 101", "en": "Room 101"})

    def test_change_refreshes_snapshot(self) -> None:
        """After a committed change the new room is visible and a refresh is queued."""
        self.sign_in(self.user)
        self.assertEqual(len(self.get_catalog()), 1)

        with (
            patch.object(refresh_catalog_cache, "delay") as delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            Space.objects.create(
                building=self.main,
                space_type=self.classroom,
                name="Room 102",
                number="102",
                floor=1,
                capacity=20,
            )

        self.assertEqual(len(self.get_catalog()), 2)
        delay.assert_called_once_with(cache.get(catalog.CATALOG_GENERATION_KEY))

    def test_rollback_keeps_cache(self) -> None:
        """A rolled-back write doesn't change the generation or queue a task."""
        self.sign_in(self.user)
        self.get_catalog()
        generation = cache.get(catalog.CATALOG_GENERATION_KEY)

        with (
            patch.object(refresh_catalog_cache, "delay") as delay,
            self.captureOnCommitCallbacks(execute=True),
        ):
            try:
                with transaction.atomic():
                    Space.objects.filter(pk=self.room.pk).first().save()
                    raise RuntimeError("rollback")
            except RuntimeError:
                pass

        self.assertEqual(cache.get(catalog.CATALOG_GENERATION_KEY), generation)
        delay.assert_not_called()

    def test_refresh_task(self) -> None:
        """The task fills all languages, an outdated task does nothing."""
        old_generation = catalog.new_generation()
        generation = catalog.new_generation()

        refresh_catalog_cache(old_generation)
        self.assertIsNone(cache.get(catalog.catalog_key(old_generation, "en")))

        refresh_catalog_cache(generation)
        for language in ("en", "ru", "kk"):
            with self.subTest(language=language):
                self.assertIsNotNone(
                    cache.get(catalog.catalog_key(generation, language))
                )

    def test_redis_unavailable(self) -> None:
        """Without Redis the catalog is read from the database."""
        self.sign_in(self.user)

        with (
            patch.object(cache, "get", side_effect=RedisConnectionError),
            self.assertLogs("apps.spaces.catalog", level="WARNING"),
        ):
            data = self.get_catalog()

        self.assertEqual([room["id"] for room in data], [self.room.pk])


EXPORTS_URL = "/api/v1/spaces/exports/"


@override_settings(CACHES=LOCAL_CACHE)
class SpaceExportTests(APITestCase):
    """Room inventory CSV: access, worker output, ownership, expiry and errors."""

    sign_in = CatalogTests.sign_in
    get_error_codes = CatalogTests.get_error_codes

    @classmethod
    def setUpTestData(cls) -> None:
        """Two catalog operators, a regular account and three rooms."""
        view_space = Permission.objects.get(
            content_type__app_label="spaces", codename="view_space"
        )
        cls.operator = CustomUser.objects.create_user(
            email="operator@example.com",
            full_name="Operator",
            password=PASSWORD,
            is_staff=True,
        )
        cls.other_operator = CustomUser.objects.create_user(
            email="other@example.com",
            full_name="Other operator",
            password=PASSWORD,
            is_staff=True,
        )
        cls.operator.user_permissions.add(view_space)
        cls.other_operator.user_permissions.add(view_space)
        cls.user = CustomUser.objects.create_user(
            email="student@example.com", full_name="Student", password=PASSWORD
        )

        main = Building.objects.create(name="Main", name_ru="Главный")
        classroom = SpaceType.objects.create(name="Classroom", name_ru="Аудитория")
        cls.projector = Equipment.objects.create(name="Projector", name_ru="Проектор")
        cls.big = Space.objects.create(
            building=main,
            space_type=classroom,
            name="=SUM(A1)",
            number="101",
            floor=1,
            capacity=40,
        )
        SpaceEquipment.objects.create(space=cls.big, equipment=cls.projector)
        Space.objects.create(
            building=main,
            space_type=classroom,
            name="Small room",
            number="102",
            floor=1,
            capacity=10,
        )
        Space.objects.create(
            building=main,
            space_type=classroom,
            name="Closed hall",
            number="103",
            floor=-1,
            capacity=80,
            is_active=False,
        )

    def setUp(self) -> None:
        """Empty cache and own rate-limit keys for every test."""
        cache.clear()
        rate_keys = override_settings(RATE_KEY_PREFIX=f"test:{uuid4().hex}")
        rate_keys.enable()
        self.addCleanup(rate_keys.disable)

    def request_export(self, data: dict[str, Any] | None = None) -> str:
        """POST an export, check 202 and return the job id."""
        with patch.object(export_room_inventory, "delay") as delay:
            response = self.client.post(EXPORTS_URL, data or {}, format="json")
        self.assertEqual(response.status_code, 202, response.content)
        job_id: str = response.json()["job_id"]
        delay.assert_called_once_with(job_id)
        self.assertEqual(response.json()["status"], "queued")
        return job_id

    def download(self, job_id: str) -> list[list[str]]:
        """GET the ready file and parse it."""
        response = self.client.get(f"{EXPORTS_URL}{job_id}/download/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/csv; charset=utf-8")
        text = response.content.decode("utf-8-sig")
        return list(csv.reader(io.StringIO(text)))

    def test_only_operators(self) -> None:
        """Anonymous and regular accounts can't request an export."""
        response = self.client.post(EXPORTS_URL, {}, format="json")
        self.assertEqual(response.status_code, 401)

        self.sign_in(self.user)
        response = self.client.post(EXPORTS_URL, {}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_export_flow(self) -> None:
        """202, queued, the worker builds the file, ready, filtered CSV."""
        self.sign_in(self.operator)
        job_id = self.request_export({"min_capacity": 20})

        response = self.client.get(f"{EXPORTS_URL}{job_id}/")
        self.assertEqual(response.json(), {"job_id": job_id, "status": "queued"})

        export_room_inventory(job_id)

        response = self.client.get(f"{EXPORTS_URL}{job_id}/")
        self.assertEqual(response.json(), {"job_id": job_id, "status": "ready"})
        rows = self.download(job_id)
        self.assertEqual(
            rows[0],
            [
                "Building",
                "Number",
                "Name",
                "Type",
                "Floor",
                "Capacity",
                "Active",
                "Equipment",
            ],
        )
        self.assertEqual(
            rows[1:],
            [
                [
                    "Main",
                    "101",
                    "'=SUM(A1)",
                    "Classroom",
                    "1",
                    "40",
                    "Yes",
                    "Projector",
                ],
                ["Main", "103", "Closed hall", "Classroom", "-1", "80", "No", ""],
            ],
        )

    def test_filters_and_language(self) -> None:
        """is_active and equipment filters, names in the requester's language."""
        self.sign_in(self.operator, "ru")
        job_id = self.request_export(
            {"is_active": True, "equipment": self.projector.pk}
        )
        export_room_inventory(job_id)

        rows = self.download(job_id)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][0], "Главный")
        self.assertEqual(rows[1][3], "Аудитория")
        self.assertEqual(rows[1][7], "Проектор")

    def test_invalid_filter(self) -> None:
        """Unsupported values are rejected before a job is created."""
        self.sign_in(self.operator)
        response = self.client.post(EXPORTS_URL, {"min_capacity": 0}, format="json")

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.get_error_codes(response), {"min_capacity": ["min_value"]}
        )

    def test_other_user_cannot_see_job(self) -> None:
        """Another operator gets 404 for status and download."""
        self.sign_in(self.operator)
        job_id = self.request_export()
        export_room_inventory(job_id)

        self.sign_in(self.other_operator)
        for url in (f"{EXPORTS_URL}{job_id}/", f"{EXPORTS_URL}{job_id}/download/"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(
                    response.json()["errors"]["detail"]["code"], "export_not_found"
                )

    def test_not_ready(self) -> None:
        """A queued job can't be downloaded yet."""
        self.sign_in(self.operator)
        job_id = self.request_export()

        response = self.client.get(f"{EXPORTS_URL}{job_id}/download/")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(
            response.json()["errors"]["detail"]["code"], "export_not_ready"
        )

    def test_job_expires(self) -> None:
        """The job is saved for 15 minutes, after that it is 404."""
        self.sign_in(self.operator)
        with patch.object(cache, "set", wraps=cache.set) as cache_set:
            job_id = self.request_export()
        self.assertEqual(cache_set.call_args.kwargs["timeout"], 15 * 60)

        cache.delete(exports.export_key(job_id))  # what Redis does after 15 minutes
        response = self.client.get(f"{EXPORTS_URL}{job_id}/")
        self.assertEqual(response.status_code, 404)

    def test_requester_checked_again(self) -> None:
        """Permission removed before the worker runs: the job fails."""
        self.sign_in(self.operator)
        job_id = self.request_export()
        self.operator.user_permissions.clear()

        export_room_inventory(job_id)

        self.operator.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="spaces", codename="view_space"
            )
        )
        response = self.client.get(f"{EXPORTS_URL}{job_id}/")
        self.assertEqual(
            response.json(),
            {"job_id": job_id, "status": "failed", "error": "forbidden"},
        )
        response = self.client.get(f"{EXPORTS_URL}{job_id}/download/")
        self.assertEqual(response.json()["errors"]["detail"]["code"], "export_failed")

    def test_queue_failure(self) -> None:
        """Broker down: 503 and no job is left."""
        self.sign_in(self.operator)
        with (
            patch.object(export_room_inventory, "delay", side_effect=OperationalError),
            patch(
                "apps.spaces.views.delete_export", wraps=exports.delete_export
            ) as delete,
            self.assertLogs("apps.spaces.views", level="ERROR"),
        ):
            response = self.client.post(EXPORTS_URL, {}, format="json")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(
            response.json()["errors"]["detail"]["code"], "service_unavailable"
        )
        job_id = delete.call_args.args[0]
        self.assertIsNone(exports.get_export(job_id))

    def test_redis_unavailable(self) -> None:
        """Redis down while reading the status: 503."""
        self.sign_in(self.operator)
        job_id = self.request_export()

        with (
            patch.object(cache, "get", side_effect=RedisConnectionError),
            self.assertLogs("apps.spaces.views", level="ERROR"),
        ):
            response = self.client.get(f"{EXPORTS_URL}{job_id}/")

        self.assertEqual(response.status_code, 503)

    def test_rate_limit(self) -> None:
        """Five exports per minute per user, the sixth is 429."""
        self.sign_in(self.operator)
        for _ in range(5):
            self.request_export()

        response = self.client.post(EXPORTS_URL, {}, format="json")
        self.assertEqual(response.status_code, 429)
        self.assertIn("Retry-After", response)


USAGE_URL = "/api/v1/spaces/usage-summary/"
TODAY = date(2026, 12, 10)


@override_settings(CACHES=LOCAL_CACHE)
class UsageSummaryTests(APITestCase):
    """Daily booking counts: window, statuses, snapshot and API."""

    sign_in = CatalogTests.sign_in

    @classmethod
    def setUpTestData(cls) -> None:
        """An operator, a student who books, and two rooms."""
        cls.operator = CustomUser.objects.create_user(
            email="operator@example.com",
            full_name="Operator",
            password=PASSWORD,
            is_staff=True,
        )
        cls.operator.user_permissions.add(
            Permission.objects.get(
                content_type__app_label="spaces", codename="view_space"
            )
        )
        cls.student = CustomUser.objects.create_user(
            email="student@example.com", full_name="Student", password=PASSWORD
        )
        main = Building.objects.create(name="Main")
        classroom = SpaceType.objects.create(name="Classroom")
        cls.room = Space.objects.create(
            building=main,
            space_type=classroom,
            name="A",
            number="101",
            floor=1,
            capacity=30,
        )
        cls.empty_room = Space.objects.create(
            building=main,
            space_type=classroom,
            name="B",
            number="102",
            floor=1,
            capacity=30,
        )

    def setUp(self) -> None:
        """Empty cache and the clock on TODAY at 07:00 (the Beat time)."""
        cache.clear()
        now = timezone.make_aware(datetime.combine(TODAY, time(7)))
        clock = patch("django.utils.timezone.now", return_value=now)
        clock.start()
        self.addCleanup(clock.stop)

    def book(self, day: date, status: str, hour: int = 10) -> Booking:
        """A one-hour booking of self.room on a local date."""
        start = timezone.make_aware(datetime.combine(day, time(hour)))
        return Booking.objects.create(
            user=self.student,
            space=self.room,
            purpose="Lecture",
            start_time=start,
            end_time=start + timedelta(hours=1),
            status=status,
        )

    def counts(self, summary: dict[str, Any]) -> dict[int, int]:
        """Room id -> number of bookings."""
        return {row["space"]: row["bookings"] for row in summary["rooms"]}

    def test_window_and_statuses(self) -> None:
        """Approved and completed in the 7 previous dates are counted, the rest not."""
        self.book(
            TODAY - timedelta(days=7), Booking.Status.APPROVED, hour=0
        )  # first day
        self.book(
            TODAY - timedelta(days=1), Booking.Status.COMPLETED, hour=23
        )  # last day
        self.book(TODAY - timedelta(days=3), Booking.Status.APPROVED)
        self.book(TODAY - timedelta(days=8), Booking.Status.APPROVED)  # too old
        self.book(TODAY, Booking.Status.APPROVED, hour=6)  # today isn't complete
        for excluded in (
            Booking.Status.PENDING,
            Booking.Status.REJECTED,
            Booking.Status.CANCELLED,
        ):
            self.book(TODAY - timedelta(days=2), excluded)
        archived = self.book(TODAY - timedelta(days=2), Booking.Status.APPROVED)
        Booking.objects.filter(pk=archived.pk).update(deleted_at=timezone.now())

        summary = usage.build_usage_summary()

        self.assertEqual(
            summary["window"], {"start": "2026-12-03", "end": "2026-12-09"}
        )
        self.assertEqual(self.counts(summary), {self.room.pk: 3, self.empty_room.pk: 0})
        self.assertEqual(summary["total_bookings"], 3)

    def test_task_saves_snapshot_once(self) -> None:
        """The Beat task saves one snapshot. A second run replaces it."""
        self.book(TODAY - timedelta(days=1), Booking.Status.APPROVED)

        self.assertEqual(build_room_usage_summary(), {"rooms": 2, "bookings": 1})
        self.book(TODAY - timedelta(days=2), Booking.Status.APPROVED)
        self.assertEqual(build_room_usage_summary(), {"rooms": 2, "bookings": 2})

        snapshot = cache.get(usage.USAGE_KEY)
        self.assertEqual(len(snapshot["rooms"]), 2)
        self.assertEqual(self.counts(snapshot)[self.room.pk], 2)

    def test_api_reads_snapshot(self) -> None:
        """The API answers from the snapshot and matches the task output."""
        self.book(TODAY - timedelta(days=1), Booking.Status.APPROVED)
        build_room_usage_summary()
        self.sign_in(self.operator)

        with patch.object(usage, "build_usage_summary") as build:
            response = self.client.get(USAGE_URL)

        build.assert_not_called()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["source"], "snapshot")
        self.assertEqual(self.counts(data), {self.room.pk: 1, self.empty_room.pk: 0})
        self.assertEqual(
            set(data["rooms"][0]), {"space", "building", "number", "bookings"}
        )

    def test_api_without_snapshot(self) -> None:
        """No snapshot or Redis down: the counts come from the database."""
        self.book(TODAY - timedelta(days=1), Booking.Status.APPROVED)
        self.sign_in(self.operator)

        response = self.client.get(USAGE_URL)
        self.assertEqual(response.json()["source"], "database")
        self.assertEqual(response.json()["total_bookings"], 1)

        with (
            patch.object(cache, "get", side_effect=RedisConnectionError),
            patch.object(cache, "set", side_effect=RedisConnectionError),
            self.assertLogs("apps.spaces.usage", level="WARNING"),
        ):
            response = self.client.get(USAGE_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["total_bookings"], 1)

    def test_empty_catalog(self) -> None:
        """Without rooms the answer is an empty list and 0."""
        Space.objects.all().delete()
        self.sign_in(self.operator)

        data = self.client.get(USAGE_URL).json()

        self.assertEqual(data["rooms"], [])
        self.assertEqual(data["total_bookings"], 0)

    def test_only_operators(self) -> None:
        """A regular account gets 403."""
        self.sign_in(self.student)
        self.assertEqual(self.client.get(USAGE_URL).status_code, 403)

    def test_beat_entry(self) -> None:
        """The daily Beat entry is active."""
        self.assertEqual(
            BEAT_SCHEDULE["build-room-usage-summary"]["task"],
            build_room_usage_summary.name,
        )


@override_settings(CACHES=LOCAL_CACHE)
class SpacesTranslationTests(APITestCase):
    """Labels, messages, export headers and demo data in EN, RU and KK."""

    sign_in = CatalogTests.sign_in

    def test_model_labels(self) -> None:
        """Model and field names follow the active language."""
        expected = {"en": ("Space", "Capacity"), "ru": ("Помещение", "Вместимость")}
        expected["kk"] = ("Бөлме", "Сыйымдылығы")
        for language, (model_name, field_name) in expected.items():
            with self.subTest(language=language), translation.override(language):
                self.assertEqual(str(Space._meta.verbose_name), model_name)
                self.assertEqual(
                    str(Space._meta.get_field("capacity").verbose_name), field_name
                )

    def test_demo_data(self) -> None:
        """The seed command can run twice and gives real names in three languages."""
        call_command("seed_spaces", stdout=io.StringIO())
        call_command("seed_spaces", stdout=io.StringIO())

        self.assertEqual(Space.objects.count(), 4)
        self.assertEqual(SpaceEquipment.objects.count(), 7)
        room = Space.objects.get(building__name="Main building", number="101")
        self.assertEqual(
            (room.name, room.name_ru, room.name_kk),
            ("Big lecture hall", "Большая аудитория", "Үлкен дәріс залы"),
        )

    def test_catalog_and_numbers_in_each_language(self) -> None:
        """The cached catalog is per language, ids and numbers stay the same."""
        call_command("seed_spaces", stdout=io.StringIO())
        user = CustomUser.objects.create_user(
            email="student@example.com", full_name="Student", password=PASSWORD
        )
        snapshots: dict[str, list[dict[str, Any]]] = {}
        for language in ("en", "ru", "kk"):
            self.sign_in(user, language)
            snapshots[language] = self.client.get(CATALOG_URL).json()

        room = {language: rooms[0] for language, rooms in snapshots.items()}
        self.assertEqual(
            {language: item["building"]["name"] for language, item in room.items()},
            {"en": "Library", "ru": "Библиотека", "kk": "Кітапхана"},
        )
        self.assertEqual(
            len({(item["id"], item["number"]) for item in room.values()}), 1
        )

    def test_validation_message(self) -> None:
        """A duplicate room number is explained in the user's language."""
        call_command("seed_spaces", stdout=io.StringIO())
        operator = CustomUser.objects.create_superuser(
            email="admin@example.com", full_name="Admin", password=PASSWORD
        )
        room = Space.objects.get(number="101")
        self.sign_in(operator, "kk")

        response = self.client.post(
            "/api/v1/spaces/",
            {
                "building": room.building_id,
                "space_type": room.space_type_id,
                "name_translations": {"en": "Copy", "ru": "Копия", "kk": "Көшірме"},
                "number": "101",
                "floor": 1,
                "capacity": 5,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Бұл ғимаратта осындай нөмірлі бөлме бар", str(response.json()))

    def test_export_headers(self) -> None:
        """CSV column names are translated."""
        call_command("seed_spaces", stdout=io.StringIO())
        with translation.override("kk"):
            content = exports.build_inventory_csv({})

        header = next(csv.reader(io.StringIO(content.lstrip("\ufeff"))))
        self.assertEqual(
            header,
            [
                "Ғимарат",
                "Нөмір",
                "Атауы",
                "Түрі",
                "Қабат",
                "Сыйымдылығы",
                "Белсенді",
                "Жабдық",
            ],
        )


@override_settings(
    DEBUG=True,
    ENV_ID="local",
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
)
class SeedShowcaseTests(APITestCase):
    """FIN-SPC-04: one command fills all ten models and is safe to repeat."""

    def run_seed(self) -> dict[str, int]:
        """Run the command and return the row count of each model."""
        from apps.spaces.management.commands.seed_showcase import model_counts

        with self.captureOnCommitCallbacks(execute=False):
            call_command("seed_showcase", stdout=io.StringIO())
        return model_counts()

    def test_all_models_and_rerun(self) -> None:
        """Every model has rows; the second run changes nothing."""
        first = self.run_seed()
        self.assertTrue(all(count > 0 for count in first.values()), first)
        self.assertEqual(self.run_seed(), first)

    def test_moderator_has_no_delete_rights(self) -> None:
        """The demo moderator gets the agreed role without delete rights."""
        self.run_seed()
        moderator = CustomUser.objects.get(email="moderator@roomly.example")
        permissions = moderator.get_all_permissions()
        self.assertIn("bookings.change_booking", permissions)
        self.assertFalse([name for name in permissions if ".delete_" in name])

    def test_busy_demo_day_is_skipped(self) -> None:
        """A rehearsal booking on the demo slot moves the demo to the next free day."""
        from apps.bookings.models import Booking
        from apps.notifications.models import Notification
        from apps.schedules.models import BlockedPeriod
        from apps.spaces.management.commands.seed_showcase import next_demo_day

        self.run_seed()
        room = Space.objects.get(building__name="KBTU Main Building", number="461")
        Notification.objects.all().delete()
        Booking.objects.all().delete()
        BlockedPeriod.objects.all().delete()
        busy_day = next_demo_day(room)
        Booking.objects.create(
            user=CustomUser.objects.get(email="student@roomly.example"),
            space=room,
            purpose="Rehearsal",
            start_time=timezone.make_aware(datetime.combine(busy_day, time(10))),
            end_time=timezone.make_aware(datetime.combine(busy_day, time(11))),
        )

        self.run_seed()

        demo = Booking.objects.get(purpose="Group study (demo)")
        self.assertGreater(timezone.localtime(demo.start_time).date(), busy_day)

    def test_rerun_moves_past_demo_forward(self) -> None:
        """Demo rows left in the past move to new dates; nothing is added."""
        from apps.bookings.models import Booking
        from apps.schedules.models import BlockedPeriod

        counts = self.run_seed()
        week_ago = timezone.now() - timedelta(days=7)
        Booking.objects.update(
            start_time=week_ago, end_time=week_ago + timedelta(hours=1)
        )
        BlockedPeriod.objects.update(
            start_time=week_ago, end_time=week_ago + timedelta(hours=1)
        )

        self.assertEqual(self.run_seed(), counts)

        today = timezone.localdate()
        block = BlockedPeriod.objects.get(reason="Maintenance (demo)")
        pending = Booking.objects.get(purpose="Group study (demo)")
        completed = Booking.objects.get(purpose="Seminar (demo)")
        self.assertGreater(timezone.localtime(block.start_time).date(), today)
        self.assertEqual(
            timezone.localtime(pending.start_time).date(),
            timezone.localtime(block.start_time).date(),
        )
        self.assertEqual(
            timezone.localtime(completed.start_time).date(),
            today - timedelta(days=1),
        )

    @override_settings(DEBUG=False)
    def test_refused_outside_local(self) -> None:
        """Production settings refuse the command."""
        with self.assertRaises(CommandError):
            call_command("seed_showcase", stdout=io.StringIO())
