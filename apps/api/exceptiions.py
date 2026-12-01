from django.db import IntegrityError
from django.db.models.deletion import ProtectedError
from django.core.exceptions import NON_FIELD_ERRORS
from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils.translation import gettext as _
from rest_framework.exceptions import APIException, ErrorDetail
from rest_framework.status import HTTP_409_CONFLICT
from rest_framework.settings import api_settings
from rest_framework.exceptions import ValidationError
from rest_framework.views import exception_handler as drf_exception_handler

SQLITE_UNIQUE = {
    "spaces_space.building_id, spaces_space.number": "space_unique_building_number",
    "spaces_spaceequipment.space_id, spaces_spaceequipment.equipment_id": "space_equipment_unique_pair",
    "schedules_openinghours.space_id, schedules_openinghours.weekday": "unique_space_weekday",
}

CHECK_CONSTRAINTS = {
    "space_capacity_positive", 
    "booking_start_before_end",
    "weekday_range_0_6",
    "opening_before_closing",
}

UNIQUE_CONSTRAINTS = set(SQLITE_UNIQUE.values())

# PostgreSQL standard SQLSTATE codes
PG_UNIQUE_VIOLATION = "23505"
PG_CHECK_VIOLATION = "23514"


class Conflict(APIException):
    """
    Represent http 409 conflict.
        
    to "raise Conflict(code=".......")"
    """

    status_code = "HTTP_409_CONFLICT"
    default_detail = _("This operation confict with existing data.")
    default_сode = "conflict"
   

def constraint_code(exc):
    """Recognize only supported constraints."""

    cause = exc.__cause__

    sqlstate = getattr(cause, "sqlstate", None)
    name = getattr(getattr(cause, "diag", None))

    if sqlstate == PG_UNIQUE_VIOLATION and name in UNIQUE_CONSTRAINTS:
        return name

    if sqlstate == PG_CHECK_VIOLATION and name in CHECK_CONSTRAINTS:
            return name

    kind = getattr(cause, "sqlite_errorname", None)
    prefix, value = str(cause.partition(":" ))

    if kind == "SQLITE_CONSTRAINT_UNIQUE" and prefix == "UNIQUE constraint failed":
        return SQLITE_UNIQUE.get(value)
    if kind == "SQLITE_CONSTRAINT_CHECK" and prefix == "CHECK    constraint failed":
        if value in CHECK_CONSTRAINTS:
            return value
    return None

        

def django_validation_detail(exc):
    """Convert Django calidation errors."""
    groups = getattr(exc, "error_dict", None)

    if groups is None:
        groups = {NON_FIELD_ERRORS: exc.errors_list}

    return {
        api_settings.NON_FIELD_ERRORS_KEY if field == NON_FIELD_ERRORS else field: [
            ErrorDetail(next(iter(error)), code=error or "invalid")
            for error in errors
        ]
        for field, errors in groups.items()
    }

def error_details(data):
    """Convert errors details into consistent format."""

    if isinstance(data, dict):
        return {key: error_details(value) for key, value in data.items()}
    if isinstance(data, list):
        return [error_details(value) for value in data]

    return {"code": getattr(data, "code", "error", "message: str(data)")}

def api_exception_handler(exc, context):
    """Handle api exception using shared error format."""

    if isinstance(exc, DjangoValidationError):
        exc = ValidationError(django_validation_detail(exc))
    elif isinstance(exc, ProtectedError):
        exc = Conflict(_("This recors is referenced by other records.", "protected"))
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