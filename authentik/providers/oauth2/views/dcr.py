"""authentik OAuth2 Dynamic Client Registration (RFC 7591)"""

import json
import time
from typing import Any

from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.utils.decorators import method_decorator
from django.utils.text import slugify
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from structlog.stdlib import get_logger

from authentik.api.authentication import validate_auth
from authentik.common.oauth.constants import SCOPE_AUTHENTIK_DCR
from authentik.core.apps import AppAccessWithoutBindings
from authentik.core.models import Application, User
from authentik.lib.generators import generate_id
from authentik.policies.engine import PolicyEngine
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import (
    AccessToken,
    ClientType,
    GrantType,
    OAuth2DynamicClientRegistration,
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    generate_client_secret,
)
from authentik.providers.oauth2.mtls import (
    PKI,
    PKI_IDENTITY_FIELDS,
    SELF_SIGNED,
    SELF_SIGNED_IDENTITY_FIELDS,
    certificate_matches,
    supported_auth_methods,
    validate_client_metadata,
)

LOGGER = get_logger()

AUTH_METHOD_TO_CLIENT_TYPE = {
    "client_secret_basic": ClientType.CONFIDENTIAL,
    "client_secret_post": ClientType.CONFIDENTIAL,
    "none": ClientType.PUBLIC,
    PKI: ClientType.CONFIDENTIAL,
    SELF_SIGNED: ClientType.CONFIDENTIAL,
}


def _client_auth_metadata(metadata: dict) -> tuple[str, dict, bool]:
    """Read the client authentication part of a registration request.

    Returns the auth method, the `mtls_client_metadata` to store (empty unless the client
    authenticates by certificate), and whether its tokens are bound to its certificate.
    Raises ValueError for invalid metadata."""
    auth_method = metadata.get("token_endpoint_auth_method", "client_secret_basic")
    if not isinstance(auth_method, str):
        raise ValueError("Invalid token_endpoint_auth_method.")
    bound_tokens = metadata.get("tls_client_certificate_bound_access_tokens", False)
    if not isinstance(bound_tokens, bool):
        raise ValueError("Expected a boolean token-binding setting.")
    mtls = {}
    if auth_method in (PKI, SELF_SIGNED):
        if auth_method not in supported_auth_methods():
            raise ValueError(f"{auth_method} isn't supported by this server.")
        # Keep only the fields that identify the certificate. A tls_client_auth client may also
        # register jwks or jwks_uri for other purposes, such as signed request objects.
        identity = PKI_IDENTITY_FIELDS if auth_method == PKI else SELF_SIGNED_IDENTITY_FIELDS
        mtls = {"token_endpoint_auth_method": auth_method} | {
            key: metadata[key] for key in identity if key in metadata
        }
        validate_client_metadata(mtls)
    return auth_method, mtls, bound_tokens


def _dcr_error(
    error: str, description: str, status: int = 400, headers: dict[str, str] | None = None
) -> JsonResponse:
    return JsonResponse(
        {"error": error, "error_description": description}, status=status, headers=headers
    )


@method_decorator(csrf_exempt, name="dispatch")
class DynamicClientRegistrationView(View):
    """RFC 7591 Dynamic Client Registration endpoint."""

    dcr: OAuth2DynamicClientRegistration
    application: Application
    provider: OAuth2Provider

    def _authenticate_access_token(self, request: HttpRequest) -> AccessToken | None:
        """Authenticate the request via a Bearer `AccessToken` carrying the
        `goauthentik.io/oidc/dcr` scope, mirroring how `SCOPE_AUTHENTIK_API`
        authenticates access to authentik's own API."""
        raw_token = validate_auth(request.headers.get("Authorization", "").encode())
        if not raw_token:
            return None
        access_token = AccessToken.objects.filter(
            token=raw_token, _scope__icontains=SCOPE_AUTHENTIK_DCR
        ).first()
        if (
            not access_token
            or SCOPE_AUTHENTIK_DCR not in access_token.scope
            or not certificate_matches(request, access_token.certificate_thumbprint)
        ):
            return None
        return access_token

    def _check_policy_access(self, request: HttpRequest, user: User) -> bool:
        engine = PolicyEngine(self.application, user, request)
        engine.empty_result = AppAccessWithoutBindings.get()
        engine.use_cache = False
        engine.mode = self.application.policy_engine_mode
        engine.build()
        return engine.result.passing

    def _certificate_auth_ready(self, auth_method: str) -> bool:
        """Certificate clients never receive a client secret, so their tokens are signed with the
        parent's signing key, and a PKI client verifies its chain against the parent's CAs."""
        if not self.provider.signing_key_id:
            LOGGER.warning(
                "DCR: certificate authentication needs a signing key", provider=self.provider.name
            )
            return False
        if auth_method == PKI and not self.provider.mtls_trusted_cas.exists():
            LOGGER.warning(
                "DCR: tls_client_auth needs trusted certificate authorities",
                provider=self.provider.name,
            )
            return False
        return True

    def _unique_app_slug(self, base: str) -> str:
        slug = slugify(base)[:200] or "client"
        candidate = slug
        counter = 1
        while Application.objects.filter(slug=candidate).exists():
            candidate = f"{slug}-{counter}"
            counter += 1
        return candidate

    @transaction.atomic
    def post(self, request: HttpRequest, application_slug: str) -> HttpResponse:
        # --- Access control -----------------------------------------------
        access_token = self._authenticate_access_token(request)
        if access_token is None:
            return _dcr_error(
                "invalid_token",
                "A valid access token with the "
                f"'{SCOPE_AUTHENTIK_DCR}' scope is required to register clients.",
                status=401,
                # RFC 6750 §3.1
                headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
            )

        if not self._check_policy_access(request, access_token.user):
            LOGGER.info("DCR registration rejected by policy", slug=application_slug)
            return _dcr_error(
                "access_denied", "Policy check failed for client registration.", status=403
            )

        # --- Parse request body ------------------------------------------
        try:
            metadata: dict[str, Any] = json.loads(request.body)
        except json.JSONDecodeError, UnicodeDecodeError:
            return _dcr_error("invalid_client_metadata", "Request body must be valid JSON.")

        if not isinstance(metadata, dict):
            return _dcr_error("invalid_client_metadata", "Request body must be a JSON object.")

        raw_uris = metadata.get("redirect_uris")
        if not raw_uris or not isinstance(raw_uris, list):
            return _dcr_error(
                "invalid_redirect_uri", "redirect_uris is required and must be a non-empty list."
            )
        if not all(isinstance(u, str) for u in raw_uris):
            return _dcr_error("invalid_redirect_uri", "All redirect_uris must be strings.")

        redirect_uris = [
            RedirectURI(matching_mode=RedirectURIMatchingMode.STRICT, url=uri) for uri in raw_uris
        ]

        # --- Resolve settings --------------------------------------------
        try:
            auth_method, mtls, bound_tokens = _client_auth_metadata(metadata)
        except ValueError as exc:
            return _dcr_error("invalid_client_metadata", str(exc))
        if mtls and not self._certificate_auth_ready(auth_method):
            return _dcr_error(
                "invalid_client_metadata",
                f"{auth_method} isn't enabled for this registration endpoint.",
            )
        client_type = AUTH_METHOD_TO_CLIENT_TYPE.get(auth_method, ClientType.CONFIDENTIAL)

        requested_grants = metadata.get("grant_types", [GrantType.AUTHORIZATION_CODE])
        if not isinstance(requested_grants, list):
            return _dcr_error("invalid_client_metadata", "grant_types must be an array.")
        if self.dcr.allowed_grant_types:
            requested_grants = [g for g in requested_grants if g in self.dcr.allowed_grant_types]
        grant_types = [g for g in requested_grants if g in GrantType.values] or [
            GrantType.AUTHORIZATION_CODE
        ]

        client_name = metadata.get("client_name", "")

        # --- Create OAuth2Provider ---------------------------------------
        provider = OAuth2Provider(
            name=client_name or generate_id(),
            client_id=generate_id(),
            client_secret=generate_client_secret(),
            client_type=client_type,
            mtls_client_metadata=mtls,
            signing_key_id=self.provider.signing_key_id if mtls or bound_tokens else None,
            tls_client_certificate_bound_access_tokens=bound_tokens,
            grant_types=grant_types,
            authorization_flow=self.dcr.override_authorization_flow
            or self.provider.authorization_flow,
            invalidation_flow=self.dcr.override_invalidation_flow
            or self.provider.invalidation_flow,
            access_token_validity=self.dcr.access_token_validity
            or self.provider.access_token_validity,
            refresh_token_validity=self.dcr.refresh_token_validity
            or self.provider.refresh_token_validity,
        )
        provider.redirect_uris = redirect_uris
        provider.save()
        if auth_method == PKI:
            provider.mtls_trusted_cas.set(self.provider.mtls_trusted_cas.all())

        if self.dcr.override_property_mappings.exists():
            provider.property_mappings.set(self.dcr.override_property_mappings.all())
        else:
            provider.property_mappings.set(self.provider.property_mappings.all())

        app_slug = self._unique_app_slug(client_name or provider.client_id)
        app = Application.objects.create(
            name=client_name or provider.client_id,
            slug=app_slug,
            provider=provider,
            group=self.dcr.default_application_group,
            policy_engine_mode=self.dcr.policy_engine_mode,
        )
        bindings = PolicyBinding.objects.filter(target=self.dcr)
        if not bindings.exists():
            bindings = PolicyBinding.objects.filter(target=self.application)
        new_bindings = []
        for binding in bindings:
            new_bindings.append(
                PolicyBinding(
                    # Copy over all fields except the target and primary key
                    **{
                        k.name: getattr(binding, k.name)
                        for k in PolicyBinding._meta.concrete_fields
                        if k.name != "target" and not k.primary_key
                    },
                    target=app,
                )
            )
        PolicyBinding.objects.bulk_create(new_bindings)

        LOGGER.info(
            "DCR: registered new client",
            client_id=provider.client_id,
            client_name=provider.name,
            registered_by=access_token.user.username,
        )

        # --- RFC 7591 §3.2.1 response -------------------------------------
        response_data: dict[str, Any] = {
            "client_id": provider.client_id,
            "client_id_issued_at": int(time.time()),
            "redirect_uris": raw_uris,
            "grant_types": grant_types,
            "token_endpoint_auth_method": (
                auth_method if auth_method in AUTH_METHOD_TO_CLIENT_TYPE else "client_secret_basic"
            ),
        }

        response_data.update(mtls)
        if "tls_client_certificate_bound_access_tokens" in metadata:
            response_data["tls_client_certificate_bound_access_tokens"] = bound_tokens
        if client_type == ClientType.CONFIDENTIAL and not mtls:
            response_data["client_secret"] = provider.client_secret
            response_data["client_secret_expires_at"] = 0

        if client_name:
            response_data["client_name"] = client_name

        return JsonResponse(response_data, status=201)

    def dispatch(
        self, request: HttpRequest, application_slug: str, *args: Any, **kwargs: Any
    ) -> HttpResponse:
        self.application = get_object_or_404(Application, slug=application_slug)
        self.provider = get_object_or_404(OAuth2Provider, pk=self.application.provider_id)

        try:
            self.dcr = OAuth2DynamicClientRegistration.objects.get(provider=self.provider)
        except OAuth2DynamicClientRegistration.DoesNotExist:
            return JsonResponse(
                {
                    "error": "not_found",
                    "error_description": (
                        "Dynamic client registration is not enabled for this provider."
                    ),
                },
                status=404,
            )

        return super().dispatch(request, application_slug, *args, **kwargs)
