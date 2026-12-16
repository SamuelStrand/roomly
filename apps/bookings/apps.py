from django.apps import AppConfig
from django.utils.translation import gettext_lazy as _


class BookingsConfig(AppConfig):
    """Configure the bookings application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.bookings"
    verbose_name = _("Bookings")
