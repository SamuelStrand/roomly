from rest_framework.routers import SimpleRouter

from apps.api.views import ContractExampleViewSet
from apps.schedules.views import OpeningHoursViewSet


app_name = "api"

router = SimpleRouter()
router.register(
    prefix="example",
    viewset=ContractExampleViewSet,
    basename="contract-example",
)
router.register("opening-hours", OpeningHoursViewSet, basename="opening-hours")

urlpatterns = router.urls
