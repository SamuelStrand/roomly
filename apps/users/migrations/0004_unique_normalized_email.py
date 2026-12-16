from typing import ClassVar

from django.db import migrations, models
from django.db.migrations.operations.base import Operation
from django.db.models.functions import Lower, Trim


class Migration(migrations.Migration):
    dependencies: ClassVar[list[tuple[str, str]]] = [("users", "0003_normalize_email")]
    operations: ClassVar[list[Operation]] = [
        migrations.AddConstraint(
            model_name="customuser",
            constraint=models.UniqueConstraint(
                Lower(Trim("email")),
                name="users_unique_normalized_email",
            ),
        ),
    ]
