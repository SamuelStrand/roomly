from typing import Any

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.spaces.models import Building, Equipment, Space, SpaceEquipment, SpaceType

# name: (Russian, Kazakh)
BUILDINGS = {
    "Main building": ("Главный корпус", "Бас ғимарат"),
    "Library": ("Библиотека", "Кітапхана"),
}
SPACE_TYPES = {
    "Lecture hall": ("Лекционная аудитория", "Дәріс залы"),
    "Computer lab": ("Компьютерный класс", "Компьютер сыныбы"),
    "Meeting room": ("Переговорная", "Кеңес бөлмесі"),
}
EQUIPMENT = {
    "Projector": ("Проектор", "Проектор"),
    "Whiteboard": ("Маркерная доска", "Маркер тақтасы"),
    "Computers": ("Компьютеры", "Компьютерлер"),
    "Video conferencing": ("Видеосвязь", "Бейнебайланыс"),
}
# (building, number, floor, capacity, type, (name, Russian, Kazakh), equipment)
ROOMS = (
    (
        "Main building",
        "101",
        1,
        120,
        "Lecture hall",
        ("Big lecture hall", "Большая аудитория", "Үлкен дәріс залы"),
        ("Projector", "Whiteboard"),
    ),
    (
        "Main building",
        "204",
        2,
        25,
        "Computer lab",
        ("Programming lab", "Класс программирования", "Бағдарламалау сыныбы"),
        ("Computers", "Projector"),
    ),
    (
        "Main building",
        "305",
        3,
        10,
        "Meeting room",
        ("Dean's meeting room", "Переговорная деканата", "Деканат кеңес бөлмесі"),
        ("Video conferencing", "Whiteboard"),
    ),
    (
        "Library",
        "12",
        1,
        8,
        "Meeting room",
        ("Group study room", "Комната для групповой работы", "Топтық жұмыс бөлмесі"),
        ("Whiteboard",),
    ),
)


class Command(BaseCommand):
    """Demo catalog in English, Russian and Kazakh: python manage.py seed_spaces."""

    help = "Create or update the demo buildings, room types, equipment and rooms."

    def save_names(
        self,
        model: type[Building | SpaceType | Equipment],
        names: dict[str, tuple[str, str]],
    ) -> dict[str, Any]:
        """Create or update records by the English name. Return name -> record."""
        records: dict[str, Any] = {}
        for name, (name_ru, name_kk) in names.items():
            records[name], _ = model.objects.update_or_create(
                name=name,
                defaults={"name_ru": name_ru, "name_kk": name_kk},
            )
        return records

    @transaction.atomic
    def handle(self, *args: Any, **options: Any) -> None:
        """Running the command again changes nothing and creates no copies."""
        buildings = self.save_names(Building, BUILDINGS)
        space_types = self.save_names(SpaceType, SPACE_TYPES)
        equipment = self.save_names(Equipment, EQUIPMENT)

        for building, number, floor, capacity, space_type, names, items in ROOMS:
            room, _ = Space.objects.update_or_create(
                building=buildings[building],
                number=number,
                defaults={
                    "name": names[0],
                    "name_ru": names[1],
                    "name_kk": names[2],
                    "floor": floor,
                    "capacity": capacity,
                    "space_type": space_types[space_type],
                    "is_active": True,
                },
            )
            for item in items:
                SpaceEquipment.objects.get_or_create(
                    space=room, equipment=equipment[item]
                )

        self.stdout.write(
            self.style.SUCCESS(
                f"Demo catalog: {len(buildings)} buildings, {len(space_types)} "
                f"room types, {len(equipment)} equipment items, {len(ROOMS)} rooms."
            )
        )
