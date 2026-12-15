from django.core.exceptions import NON_FIELD_ERRORS
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError
from django.db.models.deletion import ProtectedError
from django.http import Http404
from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy
from rest_framework.exceptions import (
    APIException, 
    ErrorDetail, 
    ValidationError, 
    NotFound,
)
from rest_framework.response import Response
from rest_framework.settings import api_settings
from rest_framework.status import HTTP_409_CONFLICT, HTTP_503_SERVICE_UNAVAILABLE
from rest_framework.views import exception_handler as drf_exception_handler

SQLITE_UNIQUE = {
    "spaces_space.building_id, spaces_space.number": "space_unique_building_number",
    "spaces_spaceequipment.space_id, spaces_spaceequipment.equipment_id": (
        "space_equipment_unique_pair"
    ),
    "schedules_openinghours.space_id, schedules_openinghours.weekday": (
        "unique_space_weekday"
    ),
}

CHECK_CONSTRAINTS = {
    "space_capacity_positive",
    "booking_start_before_end",
    "weekday_range_0_6",
    "opening_before_closing",
    "blocked_period_start_before_end",
}

UNIQUE_CONSTRAINTS = set(SQLITE_UNIQUE.values())

# PostgreSQL standard SQLSTATE codes.
PG_UNIQUE_VIOLATION = "23505"
PG_CHECK_VIOLATION = "23514"


class Conflict(APIException):
    """Return an HTTP 409 error."""

    status_code = HTTP_409_CONFLICT
    default_detail = gettext_lazy("This operation conflicts with existing data.")
    default_code = "conflict"


class ServiceUnavailable(APIException):
    """Return an HTTP 503 error."""

    status_code = HTTP_503_SERVICE_UNAVAILABLE
    default_detail = gettext_lazy("Service temporarily unavailable.")
    default_code = "service_unavailable"


def constraint_code(exc: IntegrityError) -> str | None:
    """Return the constraint code."""
    cause = exc.__cause__

    sqlstate = getattr(cause, "sqlstate", None)
    diag = getattr(cause, "diag", None)
    name = getattr(diag, "constraint_name", None)

    if sqlstate == PG_UNIQUE_VIOLATION and name in UNIQUE_CONSTRAINTS:
        return name
    if sqlstate == PG_CHECK_VIOLATION and name in CHECK_CONSTRAINTS:
        return name

    kind = getattr(cause, "sqlite_errorname", None)
    prefix, _, value = str(cause).partition(":")
    value = value.strip()

    if kind == "SQLITE_CONSTRAINT_UNIQUE" and prefix == "UNIQUE constraint failed":
        return SQLITE_UNIQUE.get(value)
    if (
        kind == "SQLITE_CONSTRAINT_CHECK"
        and prefix == "CHECK constraint failed"
        and value in CHECK_CONSTRAINTS
    ):
        return value
    return None


def django_validation_detail(
    exc: DjangoValidationError,
) -> dict[str, list[ErrorDetail]]:
    """Convert Django validation errors."""
    groups = getattr(exc, "error_dict", None)
    if groups is None:
        groups = {NON_FIELD_ERRORS: exc.error_list}

    return {
        api_settings.NON_FIELD_ERRORS_KEY if field == NON_FIELD_ERRORS else field: [
            ErrorDetail(next(iter(error)), code=error.code or "invalid")
            for error in errors
        ]
        for field, errors in groups.items()
    }


def error_details(data: object) -> dict[str, object] | list[object]:
    """Format error codes and messages."""
    if isinstance(data, dict):
        return {key: error_details(value) for key, value in data.items()}
    if isinstance(data, list):
        return [error_details(value) for value in data]

    return {"code": getattr(data, "code", None) or "error", "message": str(data)}


def api_exception_handler(
    exc: Exception, context: dict[str, object]
) -> Response | None:
    """Handle API errors."""
    if isinstance(exc, DjangoValidationError):
        exc = ValidationError(django_validation_detail(exc))
    elif isinstance(exc, Http404):
        exc=NotFound(_("Resource not found."))
    elif isinstance(exc, ProtectedError):
        exc = Conflict(
            _("This record is referenced by other records."), code="protected"
        )
    elif isinstance(exc, IntegrityError):
        code = constraint_code(exc)
        if code is not None:
            exc = Conflict(code=code)

    response = drf_exception_handler(exc, context)
    if response is not None:
        details = response.data
        if isinstance(details, list):
            details = {api_settings.NON_FIELD_ERRORS_KEY: details}
        response.data = {"errors": error_details(details)}

    return response
