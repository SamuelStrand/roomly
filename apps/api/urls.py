from django.urls import include, path
from rest_framework.routers import SimpleRouter

from apps.api.views import ContractExampleViewSet
from apps.bookings.views import BookingViewSet
from apps.notifications.views import NotificationViewSet
from apps.schedules.permissions import TimetableEmailPermission
from apps.schedules.views import (
    BlockedPeriodViewSet,
    OpeningHoursViewSet,
    TimetableViewSet,
)
from apps.spaces.views import (
    BuildingViewSet,
    EquipmentViewSet,
    SpaceEquipmentViewSet,
    SpaceExportViewSet,
    SpaceTypeViewSet,
    SpaceViewSet,
)
from apps.users.views import CustomUserViewSet

app_name = "api"

router = SimpleRouter()
router.register(
    prefix="example",
    viewset=ContractExampleViewSet,
    basename="contract-example",
)
router.register(
    prefix="opening-hours",
    viewset=OpeningHoursViewSet,
    basename="opening-hours",
)
router.register(
    prefix="blocked-periods",
    viewset=BlockedPeriodViewSet,
    basename="blocked-period",
)
router.register(
    prefix="users",
    viewset=CustomUserViewSet,
    basename="user",
)
router.register(
    prefix="notifications",
    viewset=NotificationViewSet,
    basename="notification",
)
router.register(
    prefix="bookings",
    viewset=BookingViewSet,
    basename="booking",
)
router.register(
    prefix="buildings",
    viewset=BuildingViewSet,
    basename="building"
)
router.register(
    prefix="space-types",
    viewset=SpaceTypeViewSet,
    basename="space-type"
)
router.register(
    prefix="equipment",
    viewset=EquipmentViewSet,
    basename="equipment"
)
router.register(
    prefix="spaces/exports",
    viewset=SpaceExportViewSet,
    basename="space-export",
)
router.register(
    prefix="spaces",
    viewset=SpaceViewSet,
    basename="space",
)
router.register(
    prefix="space-equipment",
    viewset=SpaceEquipmentViewSet,
    basename="space-equipment",
)


urlpatterns = [
    path("auth/", include("apps.users.urls")),
    path(
        "schedules/rooms/<int:space_id>/timetable/",
        TimetableViewSet.as_view({"get": "retrieve"}),
        name="room-timetable",
    ),
    path(
        "schedules/rooms/<int:space_id>/timetable/email/",
        TimetableViewSet.as_view(
            {"post": "email"}, permission_classes=(TimetableEmailPermission,),
        ),
        name="room-timetable-email",
    ),
    *router.urls,
]