from typing import Any

from django.contrib import admin, messages
from django.contrib.admin.models import CHANGE, LogEntry
from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import QuerySet
from django.forms import ModelForm
from django.http import HttpRequest, HttpResponse
from django.utils.functional import Promise
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext
from unfold.admin import ModelAdmin
from unfold.decorators import display
from unfold.forms import AdminPasswordChangeForm

from apps.users.forms import CustomUserChangeForm, CustomUserCreationForm
from apps.users.language import invalidate_preferred_language_on_commit
from apps.users.models import CustomUser
from apps.users.services import lock_usable_admin_ids

Fieldsets = tuple[tuple[str | Promise, dict[str, Any]], ...]


def can_view_users(request: HttpRequest) -> bool:
    """Apply the user Admin's permissions to the sidebar link."""
    model_admin = admin.site.get_model_admin(CustomUser)
    return model_admin.has_view_permission(request)


def can_view_groups(request: HttpRequest) -> bool:
    """Apply the restricted group Admin's permissions to navigation."""
    model_admin = admin.site.get_model_admin(Group)
    return model_admin.has_view_permission(request)


@admin.register(CustomUser)
class CustomUserAdmin(UserAdmin, ModelAdmin):
    """Let superusers manage accounts and authorized staff view profiles."""

    form = CustomUserChangeForm
    add_form = CustomUserCreationForm
    change_password_form = AdminPasswordChangeForm

    list_display = (
        "id",
        "email",
        "full_name",
        "display_role",
        "is_active",
        "is_deleted",
    )
    list_display_links = ("id", "email")
    list_filter = (
        "role",
        "is_active",
        "is_staff",
        ("deleted_at", admin.EmptyFieldListFilter),
    )
    search_fields = ("email", "full_name__name_contains", "phone", "identity_number")
    ordering = ("email",)
    list_per_page = 50
    list_filter_sheet = True
    readonly_fields = (
        "id",
        "created_at",
        "updated_at",
        "deleted_at",
        "last_login",
    )
    filter_horizontal = ("groups", "user_permissions")
    actions = ("mark_as_deleted",)

    fieldsets: Fieldsets = (
        (
            _("Profile"),
            {
                "classes": ("tab",),
                "fields": (
                    "id",
                    "email",
                    "full_name",
                    "phone",
                    "identity_number",
                    "role",
                    "preferred_language",
                ),
            },
        ),
        (_("Password"), {"classes": ("tab",), "fields": ("password",)}),
        (
            _("Permissions"),
            {
                "classes": ("tab",),
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ),
            },
        ),
        (
            _("Dates"),
            {
                "classes": ("tab",),
                "fields": (
                    "last_login",
                    "created_at",
                    "updated_at",
                    "deleted_at",
                ),
            },
        ),
    )
    add_fieldsets: Fieldsets = (
        (
            _("Profile"),
            {
                "classes": ("wide", "tab"),
                "fields": (
                    "email",
                    "full_name",
                    "phone",
                    "identity_number",
                    "role",
                    "preferred_language",
                    "password1",
                    "password2",
                ),
            },
        ),
        (
            _("Permissions"),
            {
                "classes": ("tab",),
                "fields": (
                    "is_active",
                    "is_staff",
                    "is_superuser",
                    "groups",
                    "user_permissions",
                ),
            },
        ),
    )
    view_fieldsets: Fieldsets = (
        (
            _("Profile"),
            {
                "classes": ("tab",),
                "fields": (
                    "id",
                    "email",
                    "full_name",
                    "phone",
                    "identity_number",
                    "role",
                    "preferred_language",
                    "is_active",
                ),
            },
        ),
        (
            _("Dates"),
            {
                "classes": ("tab",),
                "fields": (
                    "last_login",
                    "created_at",
                    "updated_at",
                    "deleted_at",
                ),
            },
        ),
    )

    def get_fieldsets(
        self,
        request: HttpRequest,
        obj: CustomUser | None = None,
    ) -> Fieldsets:
        """Hide password and authorization fields from view-only staff."""
        if not request.user.is_superuser:
            return self.view_fieldsets
        if obj is None:
            return self.add_fieldsets
        return self.fieldsets

    def save_model(
        self,
        request: HttpRequest,
        obj: CustomUser,
        form: ModelForm,
        change: bool,
    ) -> None:
        """Invalidate the preference cache after an Admin language edit."""
        super().save_model(request, obj, form, change)
        if "preferred_language" in form.changed_data:
            invalidate_preferred_language_on_commit(obj)

    def changeform_view(
        self,
        request: HttpRequest,
        object_id: str | None = None,
        form_url: str = "",
        extra_context: dict[str, Any] | None = None,
    ) -> HttpResponse:
        """Load the account only after locking against concurrent archiving."""
        if (
            request.method == "POST"
            and object_id is not None
            and self.has_change_permission(request)
        ):
            with transaction.atomic():
                lock_usable_admin_ids()
                return super().changeform_view(
                    request,
                    object_id,
                    form_url,
                    extra_context,
                )
        return super().changeform_view(request, object_id, form_url, extra_context)

    def has_add_permission(self, request: HttpRequest) -> bool:
        """Require a superuser even if add permission was granted directly."""
        return request.user.is_superuser and super().has_add_permission(
            request,
        )

    def has_change_permission(
        self,
        request: HttpRequest,
        obj: CustomUser | None = None,
    ) -> bool:
        """Restrict profile, permission and password changes to superusers."""
        return request.user.is_superuser and super().has_change_permission(
            request,
            obj,
        )

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: CustomUser | None = None,
    ) -> bool:
        """Disable standard single and bulk user deletion in this Admin."""
        return False

    @display(
        description=_("Role"),
        ordering="role",
        label={
            CustomUser.Role.STUDENT: "info",
            CustomUser.Role.TEACHER: "success",
            CustomUser.Role.HEADMAN: "warning",
            CustomUser.Role.MODERATOR: "danger",
        },
    )
    def display_role(self, obj: CustomUser) -> tuple[str, str]:
        """Show the university role as a label without granting rights."""
        return obj.role, obj.get_role_display()

    @admin.display(
        boolean=True,
        description=_("Marked deleted"),
        ordering="deleted_at",
    )
    def is_deleted(self, obj: CustomUser) -> bool:
        """Show the marker using Django's standard boolean icon."""
        return obj.deleted_at is not None

    @admin.action(
        description=_("Mark selected users as deleted"),
        permissions=["change"],
    )
    def mark_as_deleted(
        self,
        request: HttpRequest,
        queryset: QuerySet[CustomUser],
    ) -> None:
        """Mark users atomically without changing their other fields."""
        if not self.has_change_permission(request):
            raise PermissionDenied

        with transaction.atomic(using=queryset.db):
            users = list(queryset.filter(deleted_at__isnull=True))
            for user in users:
                user.delete(using=queryset.db)
            LogEntry.objects.log_actions(
                user_id=request.user.pk,
                queryset=users,
                action_flag=CHANGE,
                change_message=_("Marked as deleted."),
            )

        marked_count = len(users)

        message = ngettext(
            "%(count)d user was marked as deleted. Activity is unchanged.",
            "%(count)d users were marked as deleted. Activity is unchanged.",
            marked_count,
        ) % {"count": marked_count}
        self.message_user(request, message, level=messages.SUCCESS)


admin.site.unregister(Group)


@admin.register(Group)
class RestrictedGroupAdmin(GroupAdmin, ModelAdmin):
    """Keep Django's Groups UI with authorization limited to superusers."""

    def has_module_permission(self, request: HttpRequest) -> bool:
        """Show authorization administration only to superusers."""
        return request.user.is_superuser and super().has_module_permission(
            request,
        )

    def has_view_permission(
        self,
        request: HttpRequest,
        obj: Group | None = None,
    ) -> bool:
        """Protect group details even when a view permission was granted."""
        return request.user.is_superuser and super().has_view_permission(
            request,
            obj,
        )

    def has_add_permission(self, request: HttpRequest) -> bool:
        """Allow only superusers to create groups."""
        return request.user.is_superuser and super().has_add_permission(
            request,
        )

    def has_change_permission(
        self,
        request: HttpRequest,
        obj: Group | None = None,
    ) -> bool:
        """Prevent non-superusers from changing group membership rights."""
        return request.user.is_superuser and super().has_change_permission(
            request,
            obj,
        )

    def has_delete_permission(
        self,
        request: HttpRequest,
        obj: Group | None = None,
    ) -> bool:
        """Allow only superusers to remove permission groups."""
        return request.user.is_superuser and super().has_delete_permission(
            request,
            obj,
        )
