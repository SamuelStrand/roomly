from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class AbstractsConfig(AppConfig):
    """Configure the abstracts application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.abstracts"
    verbose_name = _("Shared models")

    def ready(self) -> None:
        from apps.abstracts import lookups  # noqa: F401
