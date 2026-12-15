from django.db import migrations, models
from django.db.models.functions import Lower, Trim


class Migration(migrations.Migration):
    dependencies = [("users", "0003_normalize_email")]
    operations = [
        migrations.AddConstraint(
            model_name="customuser",
            constraint=models.UniqueConstraint(
                Lower(Trim("email")),
                name="users_unique_normalized_email",
            ),
        ),
    ]
