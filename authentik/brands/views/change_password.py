from urllib.parse import urljoin

from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.urls import reverse
from django.views import View


class ChangePasswordView(View):
    """Well-known change-password endpoint, see https://w3c.github.io/webappsec-change-password-url/"""

    def get(self, request: HttpRequest) -> HttpResponse:
        return HttpResponseRedirect(urljoin(reverse("authentik_core:if-user"), "settings"))
