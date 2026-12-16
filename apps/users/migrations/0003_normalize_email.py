from typing import ClassVar

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor
from django.db.migrations.operations.base import Operation


def normalize_addresses(apps: Apps, schema_editor: BaseDatabaseSchemaEditor) -> None:
    """Check every existing identity before updating any addresses."""
    user_model = apps.get_model("users", "CustomUser")
    users = user_model.objects.using(schema_editor.connection.alias)
    seen: dict[str, int] = {}
    changes: list[tuple[int, str]] = []

    for pk, email in users.order_by("pk").values_list("pk", "email").iterator():
        normalized = email.strip().lower()
        if not normalized:
            raise RuntimeError(f"Missing email for user ID {pk}")
        if normalized in seen:
            raise RuntimeError(
                f"Email conflict for user IDs {seen[normalized]} and {pk}",
            )
        seen[normalized] = pk
        if email != normalized:
            changes.append((pk, normalized))

    for pk, normalized in changes:
        users.filter(pk=pk).update(email=normalized)


class Migration(migrations.Migration):
    dependencies: ClassVar[list[tuple[str, str]]] = [
        ("users", "0002_customuser_preferred_language")
    ]
    operations: ClassVar[list[Operation]] = [
        migrations.RunPython(normalize_addresses, migrations.RunPython.noop),
    ]
