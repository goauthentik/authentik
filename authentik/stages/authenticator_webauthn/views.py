"""WebAuthn Related Origin Requests"""

from django.http import Http404, HttpRequest, JsonResponse
from django.views import View

from authentik.stages.authenticator_webauthn.models import WebAuthnRPConfig
from authentik.stages.authenticator_webauthn.utils import get_request_host


class WebAuthnRelatedOriginsView(View):
    """Serve the Related Origin Requests document (WebAuthn Level 3, section 5.11).

    When a page asks for an RP ID that isn't its hostname or a parent domain of it, the browser
    fetches https://<RP ID>/.well-known/webauthn and only continues if the page's origin is
    listed there."""

    def get(self, request: HttpRequest) -> JsonResponse:
        rp_config = WebAuthnRPConfig.objects.filter(rp_id=get_request_host(request).lower()).first()
        if not rp_config or not rp_config.origins:
            raise Http404
        response = JsonResponse({"origins": rp_config.origins})
        response["Cache-Control"] = "max-age=300"
        return response
