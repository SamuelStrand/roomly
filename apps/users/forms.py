from typing import Any, ClassVar

from django.contrib.auth.forms import BaseUserCreationForm, UserChangeForm
from django.core.exceptions import ValidationError
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _
from unfold.forms import UnfoldReadOnlyPasswordHashWidget
from unfold.widgets import UnfoldAdminPasswordWidget

from apps.users.models import CustomUser
from apps.users.services import would_remove_last_admin


class CustomUserCreationForm(BaseUserCreationForm):
    """Validate matching passwords and hash them when creating an account."""

    class Meta:
        """Replace Django's username model and fields with Roomly's user."""

        model = CustomUser
        fields = (
            "email",
            "full_name",
            "phone",
            "identity_number",
            "role",
            "preferred_language",
            "is_active",
            "is_staff",
            "is_superuser",
            "groups",
            "user_permissions",
        )
        field_classes: ClassVar[dict[str, type]] = {}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Style required password inputs without changing validation."""
        super().__init__(*args, **kwargs)
        for name in ("password1", "password2"):
            self.fields[name].widget = UnfoldAdminPasswordWidget(
                attrs={"autocomplete": "new-password"},
            )

    def clean_email(self) -> str:
        """Normalize the address before checking email uniqueness."""
        return CustomUser.objects.normalize_email(self.cleaned_data["email"])


class CustomUserChangeForm(UserChangeForm):
    """Edit account details while retaining the disabled password hash."""

    class Meta:
        """Expose account fields and Django's read-only password widget."""

        model = CustomUser
        fields = (
            "email",
            "full_name",
            "password",
            "phone",
            "identity_number",
            "role",
            "preferred_language",
            "is_active",
            "is_staff",
            "is_superuser",
            "groups",
            "user_permissions",
        )
        field_classes: ClassVar[dict[str, type]] = {}

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Style the password hash when the Admin exposes that field."""
        super().__init__(*args, **kwargs)
        password = self.fields.get("password")
        if password is not None:
            password.widget = UnfoldReadOnlyPasswordHashWidget()
            password.help_text = format_html(
                "{} {}",
                _("Passwords cannot be viewed."),
                format_html(
                    '<a href="{}" class="text-primary-600 '
                    'dark:text-primary-500">{}</a>',
                    "../password/",
                    _("Change password"),
                ),
            )

    def clean_email(self) -> str:
        """Apply the manager's email convention to profile edits too."""
        return CustomUser.objects.normalize_email(self.cleaned_data["email"])

    def clean(self) -> dict[str, Any]:
        """Reject edits that would leave the site without an administrator."""
        cleaned = super().clean()
        account = self.instance
        flags = ("is_active", "is_staff", "is_superuser")
        if account.pk is None or not any(flag in self.changed_data for flag in flags):
            return cleaned

        if would_remove_last_admin(
            account.pk,
            is_active=cleaned.get("is_active", account.is_active),
            is_staff=cleaned.get("is_staff", account.is_staff),
            is_superuser=cleaned.get("is_superuser", account.is_superuser),
        ):
            raise ValidationError(
                _("Keep at least one active staff superuser."),
                code="last_active_superuser",
            )
        return cleaned
