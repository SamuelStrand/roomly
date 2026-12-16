from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.utils import translation
from django.utils.cache import patch_vary_headers
from django.utils.translation.trans_real import parse_accept_lang_header

from apps.users.language import get_preferred_language


def get_anonymous_language(request: HttpRequest) -> str:
    """Choose the highest-weight supported language from the header."""
    header = request.headers.get("Accept-Language", "")
    for code, weight in parse_accept_lang_header(header):
        if weight == 0 or code == "*":
            continue
        try:
            return translation.get_supported_language_variant(code)
        except LookupError:
            continue
    return settings.LANGUAGE_CODE


class PreferredLanguageMiddleware:
    """Activate the language for the duration of a request."""

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        """Select a language and allow verified JWT credentials to refine it."""
        if request.user.is_authenticated:
            language = get_preferred_language(request.user)
        else:
            language = get_anonymous_language(request)
        with translation.override(language):
            request.LANGUAGE_CODE = language
            response = self.get_response(request)
            response.headers["Content-Language"] = request.LANGUAGE_CODE
            patch_vary_headers(
                response,
                ("Accept-Language", "Cookie", "Authorization"),
            )
            return response

        with translation.override(language):
            request.LANGUAGE_CODE = language
            response = self.get_response(request)
            response.headers["Content-Language"] = language
            patch_vary_headers(response, ("Accept-Language", "Cookie"))
        return response
