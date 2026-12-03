from django.urls import include, path
from rest_framework.routers import SimpleRouter

from apps.api.views import ContractExampleViewSet
from apps.schedules.views import OpeningHoursViewSet
from apps.users.views import CustomUserViewSet
from apps.notifications.views import NotificationViewSet 

app_name = "api"

router = SimpleRouter()
router.register(
    prefix="example",
    viewset=ContractExampleViewSet,
    basename="contract-example",
)
router.register("opening-hours", OpeningHoursViewSet, basename="opening-hours")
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


urlpatterns = [
    path("auth/", include("apps.users.urls")),
    *router.urls,
]
