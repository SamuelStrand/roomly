from collections.abc import Mapping
from typing import Any, ClassVar

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models.functions import Lower, Trim
from django.http import HttpRequest
from django.utils.translation import get_language
from django.utils.translation import gettext_lazy as _
from rest_framework import serializers
from rest_framework.exceptions import AuthenticationFailed, ErrorDetail
from rest_framework.settings import api_settings
from rest_framework.validators import UniqueValidator
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from apps.api.exceptions import django_validation_detail
from apps.users.models import CustomUser

DUPLICATE_EMAIL = _("A user with this email already exists.")


class LoginSerializer(serializers.Serializer):
    """Validate the email and password submitted to the login endpoint."""

    email = serializers.EmailField(
        label=_("Email"), max_length=CustomUser.EMAIL_MAX_LENGTH
    )
    password = serializers.CharField(
        label=_("Password"),
        write_only=True,
        trim_whitespace=False,
    )

    def validate_email(self, email: str) -> str:
        return CustomUser.objects.normalize_email(email)

    def authenticate_user(self, request: HttpRequest) -> CustomUser:
        """Use the same credential check for sessions and token issuance."""
        self.is_valid(raise_exception=True)
        user = authenticate(request, **self.validated_data)
        if user is None or not user.is_active:
            raise serializers.ValidationError(
                {"detail": _("Invalid email or password.")},
                code="invalid_credentials",
            )
        return user


class AccessRefreshSerializer(serializers.Serializer):
    """Validate a refresh token and recheck the account before issuing access."""

    refresh = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate_refresh(self, value: str) -> RefreshToken:
        try:
            token = RefreshToken(value)
            JWTAuthentication().get_user(token)
        except (TokenError, AuthenticationFailed) as error:
            raise AuthenticationFailed(
                _("Invalid or expired refresh token."),
                code="invalid_refresh",
            ) from error
        return token


class UserProfileSerializer(serializers.ModelSerializer):
    """Expose an account profile to its owner or a superuser."""

    role_label = serializers.CharField(
        label=_("Role label"),
        source="get_role_display",
        read_only=True,
    )

    class Meta:
        model = CustomUser
        fields = (
            "id",
            "email",
            "full_name",
            "phone",
            "identity_number",
            "role",
            "role_label",
            "preferred_language",
            "is_active",
        )
        read_only_fields = fields


class UserLookupSerializer(serializers.ModelSerializer):
    """Expose only the identity fields needed by staff."""

    class Meta:
        model = CustomUser
        fields = ("id", "full_name")
        read_only_fields = fields


class UserFilterSerializer(serializers.Serializer):
    """Validate the optional directory filters."""

    name = serializers.CharField(
        required=False,
        max_length=CustomUser.FULL_NAME_MAX_LENGTH,
    )
    role = serializers.ChoiceField(choices=CustomUser.Role.choices, required=False)
    is_active = serializers.BooleanField(required=False)


class UserInputSerializer(serializers.ModelSerializer):
    """Accept only the fields declared for the current operation."""

    def get_fields(self) -> dict[str, serializers.Field]:
        """Keep regular and concurrent email conflicts consistent."""
        fields = super().get_fields()
        email = fields.get("email")
        if email is not None:
            for validator in email.validators:
                if isinstance(validator, UniqueValidator):
                    validator.message = DUPLICATE_EMAIL
        return fields

    def to_internal_value(self, data: Any) -> dict[str, Any]:
        """Reject extra fields and normalize email before uniqueness checks."""
        if isinstance(data, Mapping):
            unknown = sorted(set(data) - set(self.fields))
            if unknown:
                raise serializers.ValidationError(
                    {
                        name: [
                            ErrorDetail(
                                _("This field is not writable."),
                                code="not_writable",
                            ),
                        ]
                        for name in unknown
                    },
                )
            email = data.get("email")
            if isinstance(email, str):
                data = dict(data.items())
                data["email"] = CustomUser.objects.normalize_email(email)
        return super().to_internal_value(data)


class UserCreateSerializer(UserInputSerializer):
    """Validate credentials and provision an account through its manager."""

    password = serializers.CharField(
        label=_("Password"),
        write_only=True,
        trim_whitespace=False,
    )

    class Meta:
        model = CustomUser
        fields = (
            "email",
            "full_name",
            "phone",
            "identity_number",
            "role",
            "password",
        )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Attach Django password policy errors to the password field."""
        account = CustomUser(email=attrs["email"], full_name=attrs["full_name"])
        try:
            validate_password(attrs["password"], user=account)
        except DjangoValidationError as error:
            details = django_validation_detail(error)
            raise serializers.ValidationError(
                {"password": details[api_settings.NON_FIELD_ERRORS_KEY]},
            ) from error
        return attrs

    def create(self, validated_data: dict[str, Any]) -> CustomUser:
        """Create the account with a hashed password and default permissions."""
        return CustomUser.objects.create_user(**validated_data)


class RegistrationSerializer(UserCreateSerializer):
    """Allow guests to create only a student account."""

    password_confirmation = serializers.CharField(
        label=_("Confirm password"),
        write_only=True,
        trim_whitespace=False,
        max_length=CustomUser.PASSWORD_MAX_LENGTH,
    )

    class Meta(UserCreateSerializer.Meta):
        fields = ("email", "full_name", "password", "password_confirmation")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Check password confirmation before validating the password policy."""
        if attrs["password"] != attrs.pop("password_confirmation"):
            raise serializers.ValidationError(
                {
                    "password_confirmation": [
                        ErrorDetail(
                            _("The passwords do not match."),
                            code="password_mismatch",
                        ),
                    ],
                },
            )
        return super().validate(attrs)

    def create(self, validated_data: dict[str, Any]) -> CustomUser:
        """Set the role and initial language on the server."""
        return super().create(
            {
                **validated_data,
                "role": CustomUser.Role.STUDENT,
                "preferred_language": get_language() or settings.LANGUAGE_CODE,
            },
        )


class UserEditSerializer(UserInputSerializer):
    """Allow changes to the account holder's name and contact details."""

    class Meta:
        model = CustomUser
        fields = ("full_name", "phone", "identity_number")

    def update(
        self,
        instance: CustomUser,
        validated_data: dict[str, Any],
    ) -> CustomUser:
        """Write only supplied fields and refresh the modification timestamp."""
        for name, value in validated_data.items():
            setattr(instance, name, value)
        if validated_data:
            instance.save(update_fields=(*validated_data, "updated_at"))
        return instance


class AdminUserEditSerializer(UserEditSerializer):
    """Let superusers also change login emails and university roles."""

    class Meta(UserEditSerializer.Meta):
        fields = (*UserEditSerializer.Meta.fields, "email", "role")


class PreferredLanguageSerializer(UserInputSerializer):
    """Validate the supported language supplied to the profile action."""

    class Meta:
        model = CustomUser
        fields = ("preferred_language",)
        extra_kwargs: ClassVar[dict[str, dict[str, bool]]] = {
            "preferred_language": {"required": True}
        }


def save_user(serializer: UserInputSerializer) -> CustomUser:
    """Turn a concurrent duplicate email into the usual field error."""
    try:
        with transaction.atomic():
            return serializer.save()
    except IntegrityError as error:
        email = serializer.validated_data.get("email")
        pk = getattr(serializer.instance, "pk", None)
        matching_users = (
            CustomUser.objects.alias(
                normalized_email=Lower(Trim("email")),
            )
            .filter(normalized_email=email)
            .exclude(pk=pk)
        )
        if email and matching_users.exists():
            raise serializers.ValidationError(
                {
                    "email": [
                        ErrorDetail(
                            DUPLICATE_EMAIL,
                            code="unique",
                        ),
                    ],
                },
            ) from error
        raise


class ChangePasswordSerializer(serializers.Serializer):
    """Check both passwords for the account passed by the view."""

    current_password = serializers.CharField(
        label=_("Current password"),
        write_only=True,
        trim_whitespace=False,
    )
    new_password = serializers.CharField(
        label=_("New password"),
        write_only=True,
        trim_whitespace=False,
    )

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        """Check the current password and validate a different replacement."""
        user = self.instance
        if not user.check_password(attrs["current_password"]):
            raise serializers.ValidationError(
                {
                    "current_password": [
                        ErrorDetail(
                            _("The current password is incorrect."),
                            code="incorrect_password",
                        ),
                    ],
                },
            )
        if attrs["new_password"] == attrs["current_password"]:
            raise serializers.ValidationError(
                {
                    "new_password": [
                        ErrorDetail(
                            _(
                                "The new password must differ "
                                "from the current password."
                            ),
                            code="password_unchanged",
                        ),
                    ],
                },
            )
        try:
            validate_password(attrs["new_password"], user=user)
        except DjangoValidationError as error:
            details = django_validation_detail(error)
            raise serializers.ValidationError(
                {"new_password": details[api_settings.NON_FIELD_ERRORS_KEY]},
            ) from error
        return attrs
