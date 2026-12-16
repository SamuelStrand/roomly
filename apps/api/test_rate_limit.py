import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from django.http import HttpRequest
from django.test import SimpleTestCase, override_settings
from django.utils import translation
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.test import (
    APIClient,
    APIRequestFactory,
    APITestCase,
    force_authenticate,
)
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken

from apps.api.rate_limit import client_ip, hit, rate_limit
from apps.users.models import CustomUser

factory = APIRequestFactory()


def make_view(scope: str, per: str = "minute") -> Callable[[HttpRequest], Response]:
    class Probe(APIView):
        permission_classes = ()

        @rate_limit(scope=scope, limit=1, per=per, bucket=uuid.uuid4().hex)
        def get(self, request: Request) -> Response:
            return Response()

    return Probe.as_view()


def status(
    view: Callable[[HttpRequest], Response], user: CustomUser | None = None
) -> int:
    request = factory.get("/")
    if user:
        force_authenticate(request, user=user)
    return view(request).status_code


class RateLimitTests(SimpleTestCase):
    def test_atomicity(self) -> None:
        key = f"test:{uuid.uuid4().hex}"
        with ThreadPoolExecutor(max_workers=50) as pool:
            counts = list(pool.map(lambda _: hit(key, 5000)[0], range(50)))
        self.assertEqual(sorted(counts), list(range(1, 51)))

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
        self.assertEqual(status(by_user), 401)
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

    def test_ip_scope_is_independent_of_account(self) -> None:
        view = make_view("ip")
        self.assertEqual(status(view, CustomUser(pk=1)), 200)
        self.assertEqual(status(view, CustomUser(pk=2)), 429)
        self.assertEqual(
            view(factory.get("/", REMOTE_ADDR="192.0.2.1")).status_code, 200
        )


@override_settings(ROOMLY_EMAIL_ENABLED=True)
class AccountQuotaTests(APITestCase):
    def setUp(self) -> None:
        self.user = CustomUser.objects.create_user(
            email="quota@example.com",
            full_name="Quota",
            password="password",
            preferred_language="ru",
        )
        self.client.force_login(self.user)
        self.jwt = APIClient()
        self.jwt.credentials(
            HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(self.user)}"
        )
        quota = override_settings(RATE_KEY_PREFIX=f"test:{uuid.uuid4().hex}")
        quota.enable()
        self.addCleanup(quota.disable)

    @patch("apps.notifications.views.send_unread_digest.delay")
    def test_session_and_jwt_share_minute_quota(self, delay: Mock) -> None:
        delay.return_value.id = "digest"
        url = "/api/v1/notifications/digest/"
        self.assertEqual(APIClient().post(url).status_code, 401)
        self.assertEqual(self.client.post(url).status_code, 202)
        self.assertEqual(self.jwt.post(url, REMOTE_ADDR="192.0.2.1").status_code, 202)
        for client in (self.jwt, self.client):
            response = client.post(url)
            self.assertEqual(response.status_code, 429)
            self.assertIn(int(response["Retry-After"]), range(55, 61))
            self.assertEqual(response["Content-Language"], "ru")
            self.assertEqual(
                response.data["errors"]["detail"]["message"], "Слишком много запросов."
            )
        self.assertEqual(delay.call_count, 2)
        other = CustomUser.objects.create_user(
            email="other@example.com", full_name="Other", password="password"
        )
        self.client.force_login(other)
        self.assertEqual(self.client.post(url).status_code, 202)

    def test_mixed_scope_uses_account_for_both_credentials(self) -> None:
        view = make_view("user_or_ip")
        request = factory.get("/")
        request.user = self.user
        self.assertEqual(view(request).status_code, 200)
        token = AccessToken.for_user(self.user)
        request = factory.get(
            "/", HTTP_AUTHORIZATION=f"Bearer {token}", REMOTE_ADDR="192.0.2.2"
        )
        with translation.override("en"):
            self.assertEqual(view(request).status_code, 429)
        self.assertEqual(status(view), 200)
