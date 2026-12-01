from rest_framework.routers import SimpleRouter

from apps.api.views import ContractExampleViewSet

app_name = "api"

router = SimpleRouter(trailing_slash=False)
router.register(
    prefix="example", 
    viewset=ContractExampleViewSet, 
    basename="contract-example"
)

urlpatterns = router.urls