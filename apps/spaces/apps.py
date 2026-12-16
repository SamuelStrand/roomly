from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class SpacesConfig(AppConfig):
    """Configure the spaces application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.spaces"
    verbose_name = _("Spaces")

    def ready(self) -> None:
        """Set up name search and catalog cache signals."""
        from apps.spaces import lookups, signals  # noqa: F401
