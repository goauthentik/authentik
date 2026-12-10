"""Device flow views"""

from typing import Any
from urllib.parse import urlencode

from django.http import HttpRequest, HttpResponse
from django.http.response import HttpResponseBase
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.timezone import now
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from rest_framework.throttling import AnonRateThrottle
from structlog.stdlib import get_logger

from authentik.common.oauth.constants import SCOPE_BOUND_KEY
from authentik.core.models import Application
from authentik.lib.config import CONFIG
from authentik.lib.utils.time import timedelta_from_string
from authentik.providers.oauth2.dpop import is_valid_jkt
from authentik.providers.oauth2.errors import DeviceCodeError
from authentik.providers.oauth2.models import DeviceToken, GrantType, OAuth2Provider, ScopeMapping
from authentik.providers.oauth2.utils import TokenResponse, extract_client_auth
from authentik.providers.oauth2.views.device_init import QS_KEY_CODE

LOGGER = get_logger()


@method_decorator(csrf_exempt, name="dispatch")
class DeviceView(View):
    """Device flow, devices can request tokens which users can verify"""

    client_id: str
    provider: OAuth2Provider
    scopes: set[str] = set()
    dpop_jkt: str | None = None

    def parse_request(self) -> None:
        """Parse incoming request"""
        client_id, _ = extract_client_auth(self.request)
        if not client_id:
            raise DeviceCodeError("invalid_client")
        provider = OAuth2Provider.objects.filter(client_id=client_id).first()
        if not provider:
            raise DeviceCodeError("invalid_client")
        try:
            _ = provider.application
        except Application.DoesNotExist:
            raise DeviceCodeError("invalid_client") from None
        if GrantType.DEVICE_CODE not in provider.grant_types:
            raise DeviceCodeError("invalid_client")
        self.provider = provider
        self.client_id = client_id

        scopes_to_check = set(self.request.POST.get("scope", "").split())
        default_scope_names = set(
            ScopeMapping.objects.filter(provider__in=[self.provider]).values_list(
                "scope_name", flat=True
            )
        )
        self.scopes = scopes_to_check
        if not scopes_to_check.issubset(default_scope_names):
            LOGGER.info(
                "Application requested scopes not configured, setting to overlap",
                scope_allowed=default_scope_names,
                scope_given=self.scopes,
            )
            self.scopes = self.scopes.intersection(default_scope_names)

        self.dpop_jkt = self.request.POST.get("dpop_jkt")
        if self.dpop_jkt and not is_valid_jkt(self.dpop_jkt):
            raise DeviceCodeError("invalid_dpop_jkt")

        # Key binding requires dpop_jkt at authorization time
        if SCOPE_BOUND_KEY in self.scopes and not self.dpop_jkt:
            raise DeviceCodeError("dpop_jkt_required")
        # dpop_jkt should only be set if requesting the key binding scope
        if SCOPE_BOUND_KEY not in self.scopes and self.dpop_jkt:
            raise DeviceCodeError("dpop_jkt_not_allowed")

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponseBase:
        throttle = AnonRateThrottle()
        throttle.rate = CONFIG.get("throttle.providers.oauth2.device", "20/hour")
        # num_requests and duration are missing from djangorestframework-stubs
        rate = throttle.parse_rate(throttle.rate)
        throttle.num_requests, throttle.duration = rate  # type: ignore[attr-defined]
        # AnonRateThrottle only reads attributes a plain HttpRequest/View also have
        if not throttle.allow_request(request, self):  # type: ignore[arg-type]
            return TokenResponse(DeviceCodeError("slow_down").create_dict(request), status=429)
        return super().dispatch(request, *args, **kwargs)

    def post(self, request: HttpRequest) -> HttpResponse:
        """Generate device token"""
        try:
            self.parse_request()
        except DeviceCodeError as exc:
            return TokenResponse(exc.create_dict(request), status=400)
        until = timedelta_from_string(self.provider.access_code_validity)
        token: DeviceToken = DeviceToken.objects.create(
            expires=now() + until,
            provider=self.provider,
            _scope=" ".join(self.scopes),
            dpop_jkt=self.dpop_jkt,
        )
        device_url = self.request.build_absolute_uri(
            reverse("authentik_providers_oauth2_root:device-login")
        )
        return TokenResponse(
            {
                "device_code": token.device_code,
                "verification_uri": device_url,
                "verification_uri_complete": (
                    device_url
                    + "?"
                    + urlencode(
                        {
                            QS_KEY_CODE: token.user_code,
                        }
                    )
                ),
                "user_code": token.user_code,
                "expires_in": int(until.total_seconds()),
                "interval": 5,
            }
        )
