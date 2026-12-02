import time 
import uuid
from concurrent.futures import ThreadPoolExecutor

from django.test import SimpleTestCase, override_settings
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from apps.api.rate_limit import client_ip, hit, rate_limit
from apps.users.models import CustomUser

factory = APIRequestFactory()

def make_view(scope: str, per: str = "minute"):
    class Probe(APIView):
        permission_classes = []

        @rate_limit(scope=scope, limit=1, per=per, bucket=uuid.uuid4().hex)
        def get(self, request):
            return Response()

    return Probe.as_view()


def status(view, user=None) -> int:
    request = factory.get("/")
    if user:
        force_authenticate(request, user=user)
    return view(request).status_code


class RateLimitTests(SimpleTestCase):
    def test_automacity(self) -> None:
        key = f"test:{uuid.uuid4().hex}"
        with ThreadPoolExecutor(max_workers=50) as pool:
            counts = list(pool.map(lambda _:hit(key, 5000)[0], range(50)))
        self.assertEqual(sorted(counts), list(range(1,51)))

    def test_expiry(self) -> None:
        view = make_view("ip", per="second")
        self.assertEqual(status(view), 200)
        response = view(factory.get("/"))
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response["Retry-After"], "1")
        time.sleep(1.1)
        self.assertEqual(status(view), 200)

    def test_redis_failure(self) -> None:
        view = make_view("ip")
        with override_settings(RATE_REDIS_URL="redis://127.0.0.1:1/0"):
            self.assertEqual(status(view), 503)

    def test_scopes(self) -> None:
        user = CustomUser(pk=1)
        by_user = make_view("user")
        self.assertEqual(status(by_user), 403)
        self.assertEqual(status(by_user, user), 200)
        self.assertEqual(status(by_user, user), 429)
        mixed = make_view("user_or_ip")
        self.assertEqual(status(mixed), 200)
        self.assertEqual(status(mixed), 429)
        self.assertEqual(status(mixed, user), 200)

    def test_proxy_trust(self) -> None:
        request = factory.get(
            "/", REMOTE_ADDR="10.0.0.1", HTTP_X_FORWARDED_FOR="6.6.6.6, 9.9.9.9"
        )
        self.assertEqual(client_ip(request), "10.0.0.1")
        with override_settings(RATE_TRUSTED_PROXIES=["10.0.0.0/8"]):
            self.assertEqual(client_ip(request), "9.9.9.9")