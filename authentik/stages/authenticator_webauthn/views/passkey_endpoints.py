from typing import Any
from urllib.parse import urljoin

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.urls import reverse
from django.views import View


class PasskeyEndpointsView(View):
    """Well-known passkey endpoints discovery document, see https://www.w3.org/TR/passkey-endpoints-1/"""

    def get(self, request: HttpRequest) -> HttpResponse:
        credentials_url = request.build_absolute_uri(
            urljoin(reverse("authentik_core:if-user"), "settings/credentials")
        )
        response = JsonResponse(
            {
                "enroll": credentials_url,
                "manage": credentials_url,
            }
        )

        # We omit `public` since middleware varies responses on Cookie.
        response["Cache-Control"] = "max-age=3600"
        return response

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        response = super().dispatch(request, *args, **kwargs)
        response["Access-Control-Allow-Origin"] = "*"
        return response
