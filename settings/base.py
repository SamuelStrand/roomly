import os
from datetime import timedelta

from django.apps import apps
from django.http import HttpRequest
from django.urls import reverse_lazy
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _
from django.utils.translation import gettext_noop

from settings.beat import BEAT_SCHEDULE
from settings.conf import *

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT_URLCONF = "settings.urls"
WSGI_APPLICATION = "settings.wsgi.application"
ASGI_APPLICATION = "settings.asgi.application"
AUTH_USER_MODEL = "users.CustomUser"
LOGIN_REDIRECT_URL = reverse_lazy("admin:index")


DJANGO_AND_THIRD_PARTY_APPS = [
    "unfold",
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
]

PROJECT_APPS = [
    "apps.abstracts.apps.AbstractsConfig",
    "apps.users.apps.UsersConfig",
    "apps.spaces.apps.SpacesConfig",
    "apps.bookings.apps.BookingsConfig",
    "apps.schedules.apps.SchedulesConfig",
    "apps.notifications.apps.NotificationsConfig",
    "apps.api",
]

INSTALLED_APPS = DJANGO_AND_THIRD_PARTY_APPS + PROJECT_APPS

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "AUTH_HEADER_TYPES": ("Bearer",),
    "ROTATE_REFRESH_TOKENS": False,
    "CHECK_USER_IS_ACTIVE": True,
}

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.users.authentication.AccountJWTAuthentication",
        "apps.users.authentication.AccountSessionAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_PAGINATION_CLASS": "apps.api.pagination.RoomlyPagination",
    "EXCEPTION_HANDLER": "apps.api.exceptions.api_exception_handler",
}

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.users.middleware.PreferredLanguageMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "UserAttributeSimilarityValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "MinimumLengthValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "CommonPasswordValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation."
            "NumericPasswordValidator"
        ),
    },
]

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.redis.RedisCache",
        "LOCATION": REDIS_CACHE_URL,
        "KEY_PREFIX": f"{REDIS_KEY_PREFIX}:cache",
        "TIMEOUT": 300,
        "OPTIONS": {
            "socket_connect_timeout": REDIS_SOCKET_TIMEOUT,
            "socket_timeout": REDIS_SOCKET_TIMEOUT,
        },
    }
}

CELERY_BROKER_TRANSPORT_OPTIONS = {
    "max_retries": 2,
    "global_keyprefix": f"{REDIS_KEY_PREFIX}:broker:",
    "socket_connect_timeout": REDIS_SOCKET_TIMEOUT,
    "socket_timeout": REDIS_SOCKET_TIMEOUT,
}

#Internationalization
LANGUAGE_CODE = "en"
LANGUAGES = [
    ("en", _("English")),
    ("ru", _("Russian")),
    ("kk", _("Kazakh")),
]
LOCALE_PATHS=(os.path.join(BASE_DIR, "locale"),)
TIME_ZONE = "Asia/Qyzylorda"
USE_I18N = True
USE_TZ = True

CELERY_TIMEZONE = TIME_ZONE
CELERY_ENABLE_UTC = USE_TZ
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_IGNORE_RESULT = True

CELERY_TASK_PUBLISH_RETRY = True
CELERY_TASK_PUBLISH_RETRY_POLICY = {
    "max_retries": 2,
    "interval_start": 0.2,
    "interval_step": 0.2,
    "interval_max": 0.5,
}
CELERY_BROKER_POOL_ACQUIRE_TIMEOUT = 2
CELERY_BEAT_SCHEDULE = BEAT_SCHEDULE

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "celery_dispatch_console": {"class": "logging.StreamHandler"},
    },
    "loggers": {
        "apps.schedules.views": {
            "handlers": ["celery_dispatch_console"],
            "level": "INFO",
            "propagate": False,
        },
        "apps.abstracts.dispatch": {
            "handlers": ["celery_dispatch_console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}


STATIC_URL = "static/"
STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# Keep these library messages when we run makemessages.
ADMIN_AND_TOKEN_MESSAGES = (
    gettext_noop("All applications"),
    gettext_noop("Type to search"),
    gettext_noop("Search apps and models..."),
    gettext_noop("Apply Filters"),
    gettext_noop("Reset filters"),
    gettext_noop("Filters"),
    gettext_noop("Run"),
    gettext_noop("Add row"),
    gettext_noop("Light"),
    gettext_noop("Dark"),
    gettext_noop("System"),
    gettext_noop("Go back"),
    gettext_noop("No results found"),
    gettext_noop("Nothing matched your search"),
    gettext_noop("Recent searches"),
    gettext_noop("No data"),
    gettext_noop(
        "This page yielded into no results. Create a new item or reset your filters."
    ),
    gettext_noop("Available shortcuts"),
    gettext_noop("General"),
    gettext_noop("Global shortcuts"),
    gettext_noop("Changelist shortcuts"),
    gettext_noop("Command tool shortcuts"),
    gettext_noop("Open command tool"),
    gettext_noop("Open shortcuts list"),
    gettext_noop("Toggle sidebar"),
    gettext_noop("Toggle dark/light mode"),
    gettext_noop("Toggle filter"),
    gettext_noop("Toggle password visibility"),
    gettext_noop("Create new record"),
    gettext_noop("Navigate"),
    gettext_noop("Open selection"),
    gettext_noop("Open selection in new tab"),
    gettext_noop("Close"),
    gettext_noop("Select"),
    gettext_noop("Next"),
    gettext_noop("Previous"),
    gettext_noop("Cancel"),
    gettext_noop("Submit"),
    gettext_noop("Return to site"),
    gettext_noop("This item will be deleted."),
    gettext_noop("You have been successfully logged out from the administration"),
    gettext_noop("Forgotten your password or username?"),
    gettext_noop(
        "After you've created a user, you’ll be able to edit more user options."
    ),
    gettext_noop("Summary"),
    gettext_noop("Objects"),
    gettext_noop("You don’t have permission to view or edit anything."),
    gettext_noop(
        "This object doesn’t have a change history. It probably wasn’t added "
        "via this admin site."
    ),
    gettext_noop("Recent actions"),
    gettext_noop("Yes, I’m sure"),
    gettext_noop("No, take me back"),
    gettext_noop("View"),
    gettext_noop("Remove from sorting"),
    gettext_noop("Toggle sorting"),
    gettext_noop("Show counts"),
    gettext_noop("Hide counts"),
    gettext_noop("Save and view"),
    gettext_noop("Clear all filters"),
    gettext_noop(
        "Please enter your old password, for security’s sake, and then enter "
        "your new password twice so we can verify you typed it in correctly."
    ),
    gettext_noop("Select %s to change"),
    gettext_noop("Given token not valid for any token type"),
    gettext_noop("Token is invalid"),
    gettext_noop("Token is expired"),
    gettext_noop("Token has wrong type"),
    gettext_noop("Authorization header must contain two space-delimited values"),
)


def sidebar_item(title: Promise, icon: str, model: str) -> dict[str, object]:
    """Show a link only if the user can open the model list."""

    def can_view(request: HttpRequest) -> bool:
        from django.contrib import admin

        model_admin = admin.site.get_model_admin(apps.get_model(model))
        return model_admin.has_module_permission(
            request
        ) and model_admin.has_view_permission(request)

    name = model.lower().replace(".", "_")
    return {
        "title": title,
        "icon": icon,
        "link": reverse_lazy(f"admin:{name}_changelist"),
        "permission": can_view,
    }


UNFOLD = {
    "SITE_TITLE": _("Roomly Admin"),
    "SITE_HEADER": "Roomly",
    "SITE_SUBHEADER": _("Room booking administration"),
    "SITE_SYMBOL": "meeting_room",
    "SITE_URL": None,
    "SHOW_VIEW_ON_SITE": False,
    "SHOW_BACK_BUTTON": True,
    "BORDER_RADIUS": "8px",
    "COLORS": {
        "primary": {
            "50": "oklch(97% .014 254.604)",
            "100": "oklch(93.2% .032 255.585)",
            "200": "oklch(88.2% .059 254.128)",
            "300": "oklch(80.9% .105 251.813)",
            "400": "oklch(70.7% .165 254.624)",
            "500": "oklch(62.3% .214 259.815)",
            "600": "oklch(54.6% .245 262.881)",
            "700": "oklch(48.8% .243 264.376)",
            "800": "oklch(42.4% .199 265.638)",
            "900": "oklch(37.9% .146 265.522)",
            "950": "oklch(28.2% .091 267.935)",
        },
    },
    "SIDEBAR": {
        "show_search": True,
        "show_all_applications": True,
        "navigation": [
            {
                "title": _("Roomly"),
                "items": [
                    {
                        "title": _("Dashboard"),
                        "icon": "dashboard",
                        "link": reverse_lazy("admin:index"),
                    },
                ],
            },
            {
                "title": _("Users and Groups"),
                "separator": True,
                "items": [
                    {
                        "title": _("Users"),
                        "icon": "group",
                        "link": reverse_lazy(
                            "admin:users_customuser_changelist",
                        ),
                        "permission": "apps.users.admin.can_view_users",
                    },
                    {
                        "title": _("Groups"),
                        "icon": "admin_panel_settings",
                        "link": reverse_lazy("admin:auth_group_changelist"),
                        "permission": "apps.users.admin.can_view_groups",
                    },
                ],
            },
            {
                "title": _("Spaces"),
                "items": [
                    sidebar_item(_("Buildings"), "apartment", "spaces.Building"),
                    sidebar_item(_("Space types"), "category", "spaces.SpaceType"),
                    sidebar_item(_("Equipment"), "devices", "spaces.Equipment"),
                    sidebar_item(_("Spaces"), "meeting_room", "spaces.Space"),
                ],
            },
            {
                "title": _("Bookings"),
                "items": [
                    sidebar_item(_("Bookings"), "event_available", "bookings.Booking"),
                ],
            },
            {
                "title": _("Schedules"),
                "items": [
                    sidebar_item(
                        _("Opening hours"), "schedule", "schedules.OpeningHours"
                    ),
                    sidebar_item(
                        _("Blocked periods"), "event_busy", "schedules.BlockedPeriod"
                    ),
                ],
            },
            {
                "title": _("Notifications"),
                "items": [
                    sidebar_item(
                        _("Notifications"),
                        "notifications",
                        "notifications.Notification",
                    ),
                ],
            },
        ],
    },
}
