"""authentik OAuth2 Dynamic Client Registration (RFC 7591) and Management (RFC 7592)"""

import json
import time
from hmac import compare_digest
from typing import Any

from django.db import transaction
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.text import slugify
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from structlog.stdlib import get_logger

from authentik.api.authentication import validate_auth
from authentik.common.oauth.constants import SCOPE_AUTHENTIK_DCR
from authentik.core.apps import AppAccessWithoutBindings
from authentik.core.models import Application, User
from authentik.lib.generators import generate_id, generate_key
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
    ScopeMapping,
    generate_client_secret,
)

LOGGER = get_logger()

AUTH_METHOD_TO_CLIENT_TYPE = {
    "client_secret_basic": ClientType.CONFIDENTIAL,
    "client_secret_post": ClientType.CONFIDENTIAL,
    "none": ClientType.PUBLIC,
}
DEFAULT_AUTH_METHOD = "client_secret_basic"
DEFAULT_RESPONSE_TYPES = ["code"]
SUPPORTED_RESPONSE_TYPES = {
    "code",
    "id_token",
    "token",
    "code id_token",
    "code token",
    "id_token token",
    "code id_token token",
}
# Client metadata that is stored as sent and returned to the client
# (RFC 7591 §2, OpenID Connect Dynamic Client Registration §2).
STORED_CLIENT_METADATA = {
    "client_name",
    "client_uri",
    "logo_uri",
    "contacts",
    "tos_uri",
    "policy_uri",
    "software_id",
    "software_version",
    "application_type",
}
# Fields provisioned by authentik that a client must not send in an update (RFC 7592 §2.2).
SERVER_PROVISIONED_FIELDS = {
    "registration_access_token",
    "registration_client_uri",
    "client_secret_expires_at",
    "client_id_issued_at",
}


class DCRError(Exception):
    """Error in a registration or configuration request, rendered as RFC 7591 §3.2.2 error"""

    def __init__(self, error: str, description: str, status: int = 400):
        super().__init__(description)
        self.error = error
        self.description = description
        self.status = status

    def response(self) -> JsonResponse:
        return JsonResponse(
            {"error": self.error, "error_description": self.description}, status=self.status
        )


def _dcr_error(error: str, description: str, status: int = 400) -> JsonResponse:
    return DCRError(error, description, status).response()


def _unauthorized(description: str) -> JsonResponse:
    response = _dcr_error("invalid_token", description, status=401)
    response["WWW-Authenticate"] = 'Bearer error="invalid_token"'
    return response


def parse_client_metadata(request: HttpRequest) -> dict[str, Any]:
    """Parse the JSON client metadata document of a registration or update request"""
    try:
        metadata = json.loads(request.body)
    except json.JSONDecodeError, UnicodeDecodeError:
        raise DCRError("invalid_client_metadata", "Request body must be valid JSON.") from None
    if not isinstance(metadata, dict):
        raise DCRError("invalid_client_metadata", "Request body must be a JSON object.")
    return metadata


def parse_redirect_uris(metadata: dict[str, Any]) -> list[RedirectURI]:
    raw_uris = metadata.get("redirect_uris")
    if not raw_uris or not isinstance(raw_uris, list):
        raise DCRError(
            "invalid_redirect_uri", "redirect_uris is required and must be a non-empty list."
        )
    if not all(isinstance(uri, str) for uri in raw_uris):
        raise DCRError("invalid_redirect_uri", "All redirect_uris must be strings.")
    return [RedirectURI(matching_mode=RedirectURIMatchingMode.STRICT, url=uri) for uri in raw_uris]


def parse_grant_types(metadata: dict[str, Any], dcr: OAuth2DynamicClientRegistration) -> list[str]:
    requested = metadata.get("grant_types", [GrantType.AUTHORIZATION_CODE])
    if not isinstance(requested, list):
        raise DCRError("invalid_client_metadata", "grant_types must be an array.")
    if dcr.allowed_grant_types:
        requested = [grant for grant in requested if grant in dcr.allowed_grant_types]
    return [grant for grant in requested if grant in GrantType.values] or [
        GrantType.AUTHORIZATION_CODE
    ]


def parse_response_types(metadata: dict[str, Any]) -> list[str]:
    requested = metadata.get("response_types", DEFAULT_RESPONSE_TYPES)
    if not isinstance(requested, list) or not all(isinstance(x, str) for x in requested):
        raise DCRError("invalid_client_metadata", "response_types must be an array of strings.")
    return [x for x in requested if x in SUPPORTED_RESPONSE_TYPES] or DEFAULT_RESPONSE_TYPES


def parse_auth_method(metadata: dict[str, Any]) -> str:
    auth_method = metadata.get("token_endpoint_auth_method", DEFAULT_AUTH_METHOD)
    if auth_method not in AUTH_METHOD_TO_CLIENT_TYPE:
        return DEFAULT_AUTH_METHOD
    return auth_method


def unique_provider_name(base: str, exclude_pk: int | None = None) -> str:
    """Provider names are unique, client names are not: suffix the name when it is taken"""
    candidate = base
    counter = 1
    while OAuth2Provider.objects.filter(name=candidate).exclude(pk=exclude_pk).exists():
        candidate = f"{base} ({counter})"
        counter += 1
    return candidate


def apply_client_metadata(
    provider: OAuth2Provider,
    metadata: dict[str, Any],
    dcr: OAuth2DynamicClientRegistration,
) -> None:
    """Apply the metadata of a registration or update request to `provider`"""
    auth_method = parse_auth_method(metadata)
    provider.client_type = AUTH_METHOD_TO_CLIENT_TYPE[auth_method]
    provider.grant_types = parse_grant_types(metadata, dcr)
    provider.redirect_uris = parse_redirect_uris(metadata)
    stored = {key: metadata[key] for key in STORED_CLIENT_METADATA if key in metadata}
    stored["token_endpoint_auth_method"] = auth_method
    stored["response_types"] = parse_response_types(metadata)
    client_name = metadata.get("client_name")
    if isinstance(client_name, str) and client_name:
        provider.name = unique_provider_name(client_name, exclude_pk=provider.pk)
        stored["client_name"] = client_name
    else:
        stored.pop("client_name", None)
    # Keep values provisioned at registration that an update must not change
    for key in ("client_id_issued_at",):
        if key in provider.registration_metadata:
            stored[key] = provider.registration_metadata[key]
    provider.registration_metadata = stored


def client_information(provider: OAuth2Provider, request: HttpRequest) -> dict[str, Any]:
    """Client Information Response (RFC 7591 §3.2.1, RFC 7592 §3): all registered metadata,
    including the values provisioned by authentik."""
    info: dict[str, Any] = {
        "client_id": provider.client_id,
        "redirect_uris": [uri.url for uri in provider.redirect_uris],
        "grant_types": provider.grant_types,
        "token_endpoint_auth_method": DEFAULT_AUTH_METHOD,
        "response_types": DEFAULT_RESPONSE_TYPES,
        "scope": " ".join(
            ScopeMapping.objects.filter(provider=provider)
            .order_by("scope_name")
            .values_list("scope_name", flat=True)
        ),
        "subject_type": "public",
    }
    info.update(provider.registration_metadata)
    if provider.client_type == ClientType.CONFIDENTIAL:
        info["client_secret"] = provider.client_secret
        info["client_secret_expires_at"] = 0
    if provider.registration_access_token and provider.dcr_parent_id:
        info["registration_access_token"] = provider.registration_access_token
        info["registration_client_uri"] = request.build_absolute_uri(
            reverse(
                "authentik_providers_oauth2:dynamic-client-configuration",
                kwargs={
                    "application_slug": provider.dcr_parent.application.slug,
                    "client_id": provider.client_id,
                },
            )
        )
    return info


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
        if not access_token or SCOPE_AUTHENTIK_DCR not in access_token.scope:
            return None
        return access_token

    def _check_policy_access(self, request: HttpRequest, user: User) -> bool:
        engine = PolicyEngine(self.application, user, request)
        engine.empty_result = AppAccessWithoutBindings.get()
        engine.use_cache = False
        engine.mode = self.application.policy_engine_mode
        engine.build()
        return engine.result.passing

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
            return _unauthorized(
                "A valid access token with the "
                f"'{SCOPE_AUTHENTIK_DCR}' scope is required to register clients."
            )

        if not self._check_policy_access(request, access_token.user):
            LOGGER.info("DCR registration rejected by policy", slug=application_slug)
            return _dcr_error(
                "access_denied", "Policy check failed for client registration.", status=403
            )

        # --- Create OAuth2Provider ---------------------------------------
        provider = OAuth2Provider(
            name=generate_id(),
            client_id=generate_id(),
            client_secret=generate_client_secret(),
            registration_access_token=generate_key(),
            registration_metadata={"client_id_issued_at": int(time.time())},
            dcr_parent=self.provider,
            sub_mode=self.provider.sub_mode,
            include_claims_in_id_token=self.provider.include_claims_in_id_token,
            authorization_flow=self.dcr.override_authorization_flow
            or self.provider.authorization_flow,
            invalidation_flow=self.dcr.override_invalidation_flow
            or self.provider.invalidation_flow,
            access_token_validity=self.dcr.access_token_validity
            or self.provider.access_token_validity,
            refresh_token_validity=self.dcr.refresh_token_validity
            or self.provider.refresh_token_validity,
        )
        try:
            metadata = parse_client_metadata(request)
            apply_client_metadata(provider, metadata, self.dcr)
        except DCRError as exc:
            return exc.response()
        provider.save()

        if self.dcr.override_property_mappings.exists():
            provider.property_mappings.set(self.dcr.override_property_mappings.all())
        else:
            provider.property_mappings.set(self.provider.property_mappings.all())

        client_name = provider.registration_metadata.get("client_name", "")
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

        return JsonResponse(client_information(provider, request), status=201)

    def dispatch(
        self, request: HttpRequest, application_slug: str, *args: Any, **kwargs: Any
    ) -> HttpResponse:
        self.application = get_object_or_404(Application, slug=application_slug)
        self.provider = get_object_or_404(OAuth2Provider, pk=self.application.provider_id)

        try:
            self.dcr = OAuth2DynamicClientRegistration.objects.get(provider=self.provider)
        except OAuth2DynamicClientRegistration.DoesNotExist:
            return _dcr_error(
                "not_found",
                "Dynamic client registration is not enabled for this provider.",
                status=404,
            )

        return super().dispatch(request, application_slug, *args, **kwargs)


@method_decorator(csrf_exempt, name="dispatch")
class DynamicClientConfigurationView(View):
    """RFC 7592 Client Configuration endpoint for a dynamically registered client.

    Authenticated with the `registration_access_token` returned on registration."""

    http_method_names = ["get", "put", "delete", "options"]

    dcr: OAuth2DynamicClientRegistration
    parent: OAuth2Provider
    provider: OAuth2Provider

    def dispatch(
        self, request: HttpRequest, application_slug: str, client_id: str, *args, **kwargs
    ) -> HttpResponse:
        application = get_object_or_404(Application, slug=application_slug)
        self.parent = get_object_or_404(OAuth2Provider, pk=application.provider_id)
        try:
            self.dcr = OAuth2DynamicClientRegistration.objects.get(provider=self.parent)
        except OAuth2DynamicClientRegistration.DoesNotExist:
            return _dcr_error(
                "not_found",
                "Dynamic client registration is not enabled for this provider.",
                status=404,
            )
        if request.method not in [method.upper() for method in self.http_method_names]:
            return self.http_method_not_allowed(request)

        raw_token = validate_auth(request.headers.get("Authorization", "").encode())
        if not raw_token:
            return _unauthorized("A registration access token is required.")
        provider = OAuth2Provider.objects.filter(
            client_id=client_id, dcr_parent=self.parent
        ).first()
        # RFC 7592 §2.1: an unknown client and an invalid token are both answered with 401
        if (
            provider is None
            or not provider.registration_access_token
            or not compare_digest(provider.registration_access_token.encode(), raw_token.encode())
        ):
            return _unauthorized("Invalid registration access token.")
        self.provider = provider
        return super().dispatch(request, application_slug, client_id, *args, **kwargs)

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        return JsonResponse(client_information(self.provider, request))

    @transaction.atomic
    def put(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        try:
            metadata = parse_client_metadata(request)
            if metadata.get("client_id") != self.provider.client_id:
                raise DCRError("invalid_client_metadata", "client_id must match the registration.")
            forbidden = SERVER_PROVISIONED_FIELDS & metadata.keys()
            if forbidden:
                raise DCRError(
                    "invalid_client_metadata",
                    f"{', '.join(sorted(forbidden))} must not be included in an update.",
                )
            if "client_secret" in metadata and not (
                isinstance(metadata["client_secret"], str)
                and compare_digest(
                    metadata["client_secret"].encode(), self.provider.client_secret.encode()
                )
            ):
                raise DCRError("invalid_client_metadata", "client_secret does not match.")
            apply_client_metadata(self.provider, metadata, self.dcr)
        except DCRError as exc:
            return exc.response()
        self.provider.save()
        application = self.provider.application
        application.name = self.provider.name
        application.save()
        LOGGER.info("DCR: updated client", client_id=self.provider.client_id)
        return JsonResponse(client_information(self.provider, request))

    @transaction.atomic
    def delete(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        LOGGER.info("DCR: deleted client", client_id=self.provider.client_id)
        Application.objects.filter(provider=self.provider).delete()
        # Deleting the provider cascades to all codes and tokens issued to the client
        self.provider.delete()
        return HttpResponse(status=204)
