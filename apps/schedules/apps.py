from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class SchedulesConfig(AppConfig):
    """Configure the schedules application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.schedules"
    verbose_name = _("Schedules")

    def ready(self) -> None:
        from . import signals  # noqa: F401
