# Vendored from django-types 0.24.0 (django-stubs/core/handlers/base.pyi). Changes:
# - `load_middleware` takes `is_async`, which Django added in 5.1
# - `get_response` returns `HttpResponse`, not `HttpResponseBase`: it always builds one
#   from `response_for_request`, and `ASGIHandler.get_response_async` overrides it
# Keep in sync when bumping; see typings/README.md
from collections.abc import Callable
from typing import Any

from django.http.request import HttpRequest
from django.http.response import HttpResponse, HttpResponseBase

logger: Any

class BaseHandler:
    def load_middleware(self, is_async: bool = False) -> None: ...
    def make_view_atomic(self, view: Callable[..., Any]) -> Callable[..., Any]: ...
    def get_exception_response(
        self, request: Any, resolver: Any, status_code: Any, exception: Any
    ) -> Any: ...
    def get_response(self, request: HttpRequest) -> HttpResponse: ...
    def process_exception_by_middleware(
        self, exception: Exception, request: HttpRequest
    ) -> HttpResponse: ...
