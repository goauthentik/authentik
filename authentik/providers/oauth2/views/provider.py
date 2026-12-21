"""authentik OAuth2 OpenID well-known views"""

from typing import Any
from urllib.parse import SplitResult, urlsplit

from django.core.cache import cache
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, reverse
from django.views import View
from guardian.shortcuts import get_anonymous_user
from structlog.stdlib import get_logger

from authentik.common.oauth.constants import (
    ACR_AUTHENTIK_DEFAULT,
    GRANT_TYPE_AUTHORIZATION_CODE,
    GRANT_TYPE_CLIENT_CREDENTIALS,
    GRANT_TYPE_DEVICE_CODE,
    GRANT_TYPE_IMPLICIT,
    GRANT_TYPE_PASSWORD,
    GRANT_TYPE_REFRESH_TOKEN,
    PKCE_METHOD_PLAIN,
    PKCE_METHOD_S256,
    SCOPE_OPENID,
)
from authentik.core.expression.exceptions import PropertyMappingExpressionException
from authentik.lib.config import CONFIG
from authentik.providers.oauth2.dpop import DPOP_SUPPORTED_ALGS
from authentik.providers.oauth2.models import (
    OAuth2DynamicClientRegistration,
    OAuth2Provider,
    ResponseMode,
    ResponseTypes,
    ScopeMapping,
)
from authentik.providers.oauth2.mtls import supported_auth_methods
from authentik.providers.oauth2.utils import cors_allow

LOGGER = get_logger()

# Discovery entries a client may also call on the mutual TLS hostname (RFC 8705 §5).
MTLS_ENDPOINTS = (
    "token_endpoint",
    "revocation_endpoint",
    "introspection_endpoint",
    "device_authorization_endpoint",
    "registration_endpoint",
    "userinfo_endpoint",
)


def mtls_endpoint_origin() -> SplitResult | None:
    """`oauth2.mtls_endpoint_origin` if it's a bare `https://host[:port]` origin, else None."""
    origin = CONFIG.get("oauth2.mtls_endpoint_origin", "")
    if not origin:
        return None
    parsed = urlsplit(origin)
    if parsed.scheme != "https" or not parsed.hostname:
        return None
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        return None
    if parsed.path.strip("/"):
        return None
    return parsed


def claims_cache_key(provider: OAuth2Provider) -> str:
    return f"authentik/providers/oauth2/provider_info/claims/{provider.pk}"


class ProviderInfoView(View):
    """OpenID-compliant Provider Info"""

    provider: OAuth2Provider

    def get_info(self, provider: OAuth2Provider) -> dict[str, Any]:
        """Get dictionary for OpenID Connect information"""
        scopes = list(
            ScopeMapping.objects.filter(provider=provider).values_list("scope_name", flat=True)
        )
        if SCOPE_OPENID not in scopes:
            scopes.append(SCOPE_OPENID)
        config = {
            "issuer": provider.get_issuer(self.request),
            "authorization_endpoint": self.request.build_absolute_uri(
                reverse("authentik_providers_oauth2:authorize")
            ),
            "token_endpoint": self.request.build_absolute_uri(
                reverse("authentik_providers_oauth2:token")
            ),
            "userinfo_endpoint": self.request.build_absolute_uri(
                reverse("authentik_providers_oauth2:userinfo")
            ),
            "end_session_endpoint": self.request.build_absolute_uri(
                reverse(
                    "authentik_providers_oauth2:end-session",
                    kwargs={"application_slug": provider.application.slug},
                )
            ),
            "introspection_endpoint": self.request.build_absolute_uri(
                reverse("authentik_providers_oauth2:token-introspection")
            ),
            "revocation_endpoint": self.request.build_absolute_uri(
                reverse("authentik_providers_oauth2:token-revoke")
            ),
            "device_authorization_endpoint": self.request.build_absolute_uri(
                reverse("authentik_providers_oauth2:device")
            ),
            "backchannel_logout_supported": True,
            "backchannel_logout_session_supported": True,
            "frontchannel_logout_supported": True,
            "frontchannel_logout_session_supported": True,
            "response_types_supported": [
                ResponseTypes.CODE,
                ResponseTypes.ID_TOKEN,
                ResponseTypes.ID_TOKEN_TOKEN,
                ResponseTypes.CODE_TOKEN,
                ResponseTypes.CODE_ID_TOKEN,
                ResponseTypes.CODE_ID_TOKEN_TOKEN,
            ],
            "response_modes_supported": [
                ResponseMode.QUERY,
                ResponseMode.FRAGMENT,
                ResponseMode.FORM_POST,
            ],
            "jwks_uri": self.request.build_absolute_uri(
                reverse(
                    "authentik_providers_oauth2:jwks",
                    kwargs={"application_slug": provider.application.slug},
                )
            ),
            "grant_types_supported": [
                GRANT_TYPE_AUTHORIZATION_CODE,
                GRANT_TYPE_REFRESH_TOKEN,
                GRANT_TYPE_IMPLICIT,
                GRANT_TYPE_CLIENT_CREDENTIALS,
                GRANT_TYPE_PASSWORD,
                GRANT_TYPE_DEVICE_CODE,
            ],
            "id_token_signing_alg_values_supported": [provider.jwt_alg],
            # See: http://openid.net/specs/openid-connect-core-1_0.html#SubjectIDTypes
            "subject_types_supported": ["public"],
            # Tokens can be bound whenever certificates can be read at all.
            "tls_client_certificate_bound_access_tokens": bool(supported_auth_methods()),
            "token_endpoint_auth_methods_supported": [
                "client_secret_post",
                "client_secret_basic",
                *supported_auth_methods(),
            ],
            "acr_values_supported": [ACR_AUTHENTIK_DEFAULT],
            "scopes_supported": scopes,
            # https://openid.net/specs/openid-connect-core-1_0.html#RequestObject
            "request_parameter_supported": False,
            "claims_supported": self.get_claims_cached(provider),
            "claims_parameter_supported": False,
            "code_challenge_methods_supported": [PKCE_METHOD_PLAIN, PKCE_METHOD_S256],
            "dpop_signing_alg_values_supported": sorted(DPOP_SUPPORTED_ALGS),
        }
        if provider.encryption_key_id:
            config["id_token_encryption_alg_values_supported"] = ["RSA-OAEP-256"]
            config["id_token_encryption_enc_values_supported"] = ["A256CBC-HS512"]
        try:
            _ = provider.dcr_configuration
            config["registration_endpoint"] = self.request.build_absolute_uri(
                reverse(
                    "authentik_providers_oauth2:dynamic-client-registration",
                    kwargs={"application_slug": provider.application.slug},
                )
            )
        except OAuth2DynamicClientRegistration.DoesNotExist:
            pass
        # A dedicated mutual TLS hostname serves the same back-channel paths (RFC 8705 §5).
        if origin := mtls_endpoint_origin():
            config["mtls_endpoint_aliases"] = {
                key: origin._replace(path=urlsplit(config[key]).path).geturl()
                for key in MTLS_ENDPOINTS
                if key in config
            }
        return config

    def get_claims_cached(self, provider: OAuth2Provider) -> list[str]:
        """Same as self.get_claims but cached to avoid re-evaluating property-mappings"""
        key = claims_cache_key(provider)
        ttl_seconds = 60 * 60
        claims = cache.get(key)
        if not claims:
            claims = self.get_claims(provider)
            cache.set(key, claims, ttl_seconds)
        return claims

    def get_claims(self, provider: OAuth2Provider) -> list[str]:
        """Get a list of supported claims based on configured scope mappings"""
        default_claims = [
            "sub",
            "iss",
            "aud",
            "exp",
            "iat",
            "auth_time",
            "acr",
            "amr",
            "nonce",
        ]
        user = get_anonymous_user()
        for scope in ScopeMapping.objects.filter(provider=provider).order_by("scope_name"):
            value = None
            try:
                value = scope.evaluate(
                    user=user,
                    request=self.request,
                    provider=provider,
                )
            except PropertyMappingExpressionException:
                continue
            if value is None:
                continue
            if not isinstance(value, dict):
                continue
            default_claims.extend(value.keys())
        return default_claims

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """OpenID-compliant Provider Info"""
        return JsonResponse(self.get_info(self.provider), json_dumps_params={"indent": 2})

    def dispatch(
        self, request: HttpRequest, application_slug: str, *args: Any, **kwargs: Any
    ) -> HttpResponse:
        # Since this view only supports get, we can statically set the CORS headers
        self.provider: OAuth2Provider = get_object_or_404(
            # Not dynamic client registration: its join and the LIMIT get() adds take Postgres
            # longer to plan than a separate query takes to run
            OAuth2Provider.objects.select_related("application", "signing_key"),
            application__slug=application_slug,
        )
        response = super().dispatch(request, *args, **kwargs)
        cors_allow(request, response, self.provider.redirect_uris)
        return response
