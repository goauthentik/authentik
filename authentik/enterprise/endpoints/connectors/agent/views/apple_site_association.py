from django.conf import settings
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views import View


class AppleAppSiteAssociation(View):
    def get(self, request: HttpRequest) -> HttpResponse:
        apps = [
            "232G855Y8N.io.goauthentik.platform",
            "232G855Y8N.io.goauthentik.platform.agent",
            "232G855Y8N.io.goauthentik.platform.psso",
            "232G855Y8N.io.goauthentik.platform.ssoe",
        ]
        if settings.DEBUG:
            apps += [
                "232G855Y8N.dev.authentik.platform",
                "232G855Y8N.dev.authentik.platform.agent",
                "232G855Y8N.dev.authentik.platform.psso",
                "232G855Y8N.dev.authentik.platform.ssoe",
            ]
        return JsonResponse({"authsrv": {"apps": apps}})
