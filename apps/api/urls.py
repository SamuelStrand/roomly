from rest_framework.routers import SimpleRouter

from apps.api.views import ContractExampleViewSet

app_name = "api"

router = SimpleRouter()
router.register(
    prefix="example",
    viewset=ContractExampleViewSet,
    basename="contract-example",
)

urlpatterns = router.urls
