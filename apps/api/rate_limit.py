import logging
from functools import cache, wraps
from ipaddress import ip_address, ip_network

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.translation import gettext_lazy
from redis import Redis
from redis.exceptions import RedisError
from rest_framework.exceptions import NotAuthenticated, Throttled

from apps.api.exceptions import ServiceUnavailable

logger = logging.getLogger(__name__)

SCOPES = ("ip", "user", "user_or_ip")
WINDOW_MS = {"second": 1000, "minute": 60_000}

COUNT_SCRIPT = """
local count = redis.call('INCR', KEYS[1])
local ttl = redis.call('PTTL', KEYS[1])
if ttl < 0 then
    redis.call('PEXPIRE', KEYS[1], ARGV[1])
    ttl = tonumber(ARGV[1])
end
return {count, ttl}
"""


@cache
def get_client(url: str) -> Redis:
    return Redis.from_url(
        url,
        socket_timeout=settings.REDIS_SOCKET_TIMEOUT,
        socket_connect_timeout=settings.REDIS_SOCKET_TIMEOUT,
    )



@cache
def get_script(url: str):
    return get_client(url).register_script(COUNT_SCRIPT)


def hit(key: str, window_ms: int) -> tuple[int, int]:
    count,ttl = get_script(settings.RATE_REDIS_URL)(keys=[key], args=[window_ms])
    return count, ttl



@cache
def parse_networks(raw: tuple[str, ...]) -> tuple:
    return tuple(ip_network(item, strict=False) for item in raw)


def is_trusted(ip: str, networks: tuple) -> bool:
    return any(ip_address(ip) in network for network in networks)


def client_ip(request) -> str:
    peer = request.META.get("REMOTE_ADDR", "")
    try:
        networks = parse_networks(tuple(settings.RATE_TRUSTED_PROXIES))
        if not networks or not is_trusted(peer, networks):
            return peer
        header = request.META.get("HTTP_X_FORWARDED_FOR", "")
        for hop in reversed([part.strip() for part in header.split(",") if part.strip()]):
            if not is_trusted(hop, networks):
                return str(ip_address(hop))
    except ValueError:
        return peer
    return peer


def identity(request, scope: str) -> str:
    if scope != "ip" and request.user.is_authenticated:
        return f"user:{request.user.pk}"
    if scope == "user":
        raise NotAuthenticated()
    return f"ip:{client_ip(request)}"


def rate_limit(scope: str, limit: int, per: str, bucket: str):
    if scope not in SCOPES:
        raise ImproperlyConfigured(f"scope must be one of {SCOPES}.")
    if per not in WINDOW_MS:
        raise ImproperlyConfigured(f"per must be one of {tuple(WINDOW_MS)}.")
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ImproperlyConfigured("limit must be a positive integer.")
    if not bucket or ":" in bucket:
        raise ImproperlyConfigured("bucket must be non-empty and contain no ':'.")


    def decarator(view):
        @wraps(view)
        def wrapper(self, request, *args, **kwargs):
            key = f"{settings.RATE_KEY_PREFIX}:{bucket}:{per}:{scope}:{identity(request, scope)}"
            try:
                count, ttl = hit(key, WINDOW_MS[per])
            except RedisError:
                logger.exception("Rate limit Redis failure")
                raise ServiceUnavailable() from None
            if count > limit:
                raise Throttled(
                    wait=max(ttl, 1000) / 1000,
                    detail=gettext_lazy("Too many requests.")
                )
            return view(self, request, *args, **kwargs)

        return wrapper

    return decarator