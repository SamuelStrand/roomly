from django.urls import include, path
from rest_framework.routers import SimpleRouter

from apps.api.views import ContractExampleViewSet
from apps.schedules.views import OpeningHoursViewSet
from apps.users.views import CustomUserViewSet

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

urlpatterns = [
    path("auth/", include("apps.users.urls")),
    *router.urls,
]
