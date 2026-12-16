import logging
from collections.abc import Callable
from functools import cache, wraps
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from math import ceil
from typing import Any, cast

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils.translation import gettext
from redis import Redis
from redis.commands.core import Script
from redis.exceptions import RedisError
from rest_framework.exceptions import NotAuthenticated, Throttled
from rest_framework.request import Request as DRFRequest
from rest_framework.response import Response as DRFResponse

from apps.api.exceptions import ServiceUnavailable

Network = IPv4Network | IPv6Network
ViewMethod = Callable[..., DRFResponse]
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
def get_script(url: str) -> Script:
    """Return the cached Redis counter script."""
    return get_client(url).register_script(COUNT_SCRIPT)


def hit(key: str, window_ms: int) -> tuple[int, int]:
    """Increment the counter and return its remaining lifetime."""
    reply = get_script(settings.RATE_REDIS_URL)(
        keys=[key],
        args=[window_ms],
    )

    count,ttl = cast(list[int], reply)
    
    return count, ttl



@cache
def parse_networks(raw: tuple[str, ...]) -> tuple[Network, ...]:
    """Parse configured trusted proxy networks."""
    return tuple(ip_network(item, strict=False) for item in raw)


def is_trusted(ip: str, networks: tuple[Network, ...]) -> bool:
    """Check whether IP belongs to a trusted network."""
    return any(ip_address(ip) in network for network in networks)


def client_ip(request) -> str:
    peer = request.META.get("REMOTE_ADDR", "")
    try:
        networks = parse_networks(tuple(settings.RATE_TRUSTED_PROXIES))

        if not networks or not is_trusted(peer, networks):
            return peer
        
        header = request.META.get("HTTP_X_FORWARDED_FOR", "")

        for hop in reversed(
            [part.strip() for part in header.split(",") if part.strip()]
        ):
            if not is_trusted(hop, networks):
                return str(ip_address(hop))
            
    except ValueError:
        return peer
    
    return peer


def identity(request, scope: str) -> str:
    """Resolve the rate limit identity."""
    if scope != "ip" and request.user.is_authenticated:
        return f"user:{request.user.pk}"
    
    if scope == "user":
        raise NotAuthenticated()
    
    return f"ip:{client_ip(request)}"


def rate_limit(
    scope: str, 
    limit: int, 
    per: str, 
    bucket: str,
    ) -> Callable[[ViewMethod], ViewMethod]:
    """Limit a view method after authentication."""

    if scope not in SCOPES:
        raise ImproperlyConfigured(f"scope must be one of {SCOPES}.")
    
    if per not in WINDOW_MS:
        raise ImproperlyConfigured(f"per must be one of {tuple(WINDOW_MS)}.")
    
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ImproperlyConfigured("limit must be a positive integer.")
    
    if not bucket or ":" in bucket:
        raise ImproperlyConfigured("bucket must be non-empty and contain no ':'.")

    def decorator(view):
        @wraps(view)
        def wrapper(
            self: object, 
            request: DRFRequest, 
            *args: Any, 
            **kwargs: Any,
        ) -> DRFResponse:
            owner = identity(request, scope)
            key = f"{settings.RATE_KEY_PREFIX}:{bucket}:{per}:{scope}:{owner}"

            try:
                count, ttl = hit(key, WINDOW_MS[per])

            except RedisError:
                logger.exception("Rate limit Redis failure")
                raise ServiceUnavailable() from None
            
            if count > limit:
                error = Throttled(detail=gettext("Too many requests."))
                error.wait = max(1, ceil(ttl / 1000))
                raise error
            
            return view(self, request, *args, **kwargs)

        return wrapper

    return decorator