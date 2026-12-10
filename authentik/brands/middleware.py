"""Inject brand into current request"""

from collections.abc import Callable

from django.conf import settings
from django.http.request import HttpRequest
from django.http.response import HttpResponse
from django.utils.translation import check_for_language, override

from authentik.brands.utils import get_brand_for_request
from authentik.lib.tracing.otel_django_middleware import TracedMiddleware


class BrandMiddleware(TracedMiddleware):
    """Add current brand to http request"""

    get_response: Callable[[HttpRequest], HttpResponse]

    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]):
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        locale_to_set = None
        if not hasattr(request, "brand"):
            brand = get_brand_for_request(request)
            request.brand = brand
            locale = brand.default_locale
            # The language selector stores its choice in the language cookie, which
            # LocaleMiddleware has already applied. The brand's locale is only a default.
            cookie_locale = request.COOKIES.get(settings.LANGUAGE_COOKIE_NAME)
            if locale != "" and not check_for_language(cookie_locale):
                locale_to_set = locale
        if locale_to_set:
            with override(locale_to_set):
                return self.get_response(request)
        return self.get_response(request)
