from django.urls import include, path
from rest_framework.routers import SimpleRouter

from apps.api.views import ContractExampleViewSet
from apps.bookings.views import BookingViewSet

app_name = "api"

router = SimpleRouter()
router.register(
    prefix="example",
    viewset=ContractExampleViewSet,
    basename="contract-example",
)
router.register(prefix="bookings", viewset=BookingViewSet, basename="booking")

urlpatterns = [
    path("auth/", include("apps.users.urls")),
    *router.urls,
]
