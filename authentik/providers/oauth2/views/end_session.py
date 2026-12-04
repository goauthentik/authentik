"""oauth2 provider end_session Views"""

from re import fullmatch
from typing import cast
from urllib.parse import quote, urlparse

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404
from jwt import PyJWTError
from jwt import decode as jwt_decode

from authentik.brands.models import Brand
from authentik.brands.utils import get_request_brand
from authentik.common.oauth.constants import (
    FORBIDDEN_URI_SCHEMES,
    OAUTH2_BINDING,
    PLAN_CONTEXT_OIDC_LOGOUT_IFRAME_SESSIONS,
    PLAN_CONTEXT_POST_LOGOUT_REDIRECT_URI,
)
from authentik.core.models import Application, AuthenticatedSession, User
from authentik.crypto.models import CertificateKeyPair
from authentik.flows.models import Flow, in_memory_stage
from authentik.flows.planner import (
    PLAN_CONTEXT_APPLICATION,
    FlowPlanner,
)
from authentik.flows.stage import SessionEndStage
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.views import bad_request_message
from authentik.policies.views import PolicyAccessView
from authentik.providers.iframe_logout import IframeLogoutStageView
from authentik.providers.oauth2.errors import TokenError
from authentik.providers.oauth2.models import (
    AccessToken,
    JWTAlgorithms,
    OAuth2LogoutMethod,
    OAuth2Provider,
    OAuth2SessionLogin,
    RedirectURIMatchingMode,
)
from authentik.providers.oauth2.tasks import send_backchannel_logout_request
from authentik.providers.oauth2.utils import build_frontchannel_logout_url


def is_iframe_request(request: HttpRequest) -> bool:
    """Treat requests without Fetch Metadata as possible iframe callbacks."""
    return request.headers.get("Sec-Fetch-Dest") in (None, "iframe", "frame")


class EndSessionView(PolicyAccessView):
    """OIDC RP-Initiated Logout endpoint"""

    flow: Flow
    post_logout_redirect_uri: str | None

    def resolve_provider_application(self):
        self.application = get_object_or_404(Application, slug=self.kwargs["application_slug"])
        provider = self.application.get_provider()
        # Only OAuth2 providers (and their subclasses) support RP-initiated logout
        if not isinstance(provider, OAuth2Provider):
            raise Http404
        self.provider = provider
        # Set by BrandMiddleware
        brand: Brand = get_request_brand(self.request)
        flow = self.provider.invalidation_flow or brand.flow_invalidation
        if not flow:
            raise Http404
        self.flow = flow

    def handle_no_permission(self) -> HttpResponse:
        """RP-Initiated Logout is idempotent: an unauthenticated request is a
        valid no-op, so run the invalidation flow instead of redirecting to
        the authentication flow."""
        return self.get(self.request, *self.args, **self.kwargs)

    @property
    def oauth_provider(self) -> OAuth2Provider:
        """The provider, narrowed by resolve_provider_application()"""
        return cast(OAuth2Provider, self.provider)

    def validate(self):
        # Parse end session parameters
        query_dict = self.request.POST if self.request.method == "POST" else self.request.GET
        state = query_dict.get("state")
        request_redirect_uri = query_dict.get("post_logout_redirect_uri")
        id_token_hint = query_dict.get("id_token_hint")
        self.post_logout_redirect_uri = None

        # OIDC Certification: Verify id_token_hint. If invalid or missing, throw an error
        if id_token_hint:
            # Load a fresh provider instance that's not part of the flow
            # since it'll have the cryptography Certificate that can't be pickled
            provider = OAuth2Provider.objects.get(pk=self.oauth_provider.pk)
            key, alg = provider.jwt_key
            if alg != JWTAlgorithms.HS256:
                # Any algorithm other than HS256 means a signing key is set
                key = cast(CertificateKeyPair, provider.signing_key).public_key
            try:
                jwt_decode(
                    id_token_hint,
                    # PyJWT's key types omit the ML-DSA keys registered by
                    # authentik.lib.jwt_mldsa
                    key,  # ty: ignore[invalid-argument-type]
                    algorithms=[alg],
                    audience=provider.client_id,
                    issuer=provider.get_issuer(self.request),
                    # ID Tokens are short-lived; a logout request arriving
                    # after expiry is still legitimate and must succeed.
                    options={"verify_exp": False},
                )
            except PyJWTError:
                raise TokenError("invalid_request").with_cause(
                    "id_token_hint_decode_failed"
                ) from None

        if request_redirect_uri and self.oauth_provider.post_logout_redirect_uris:
            # OIDC Certification: id_token_hint required with post_logout_redirect_uri
            if not id_token_hint:
                raise TokenError("invalid_request").with_cause("id_token_hint_missing")
            if urlparse(request_redirect_uri).scheme in FORBIDDEN_URI_SCHEMES:
                raise TokenError("invalid_request").with_cause("post_logout_redirect_uri")
            for allowed in self.oauth_provider.post_logout_redirect_uris:
                if allowed.matching_mode == RedirectURIMatchingMode.STRICT:
                    if request_redirect_uri == allowed.url:
                        self.post_logout_redirect_uri = request_redirect_uri
                        break
                elif allowed.matching_mode == RedirectURIMatchingMode.REGEX:
                    if fullmatch(allowed.url, request_redirect_uri):
                        self.post_logout_redirect_uri = request_redirect_uri
                        break
            # OIDC Certification: OP MUST NOT perform post-logout redirection
            # if the supplied URI does not exactly match a registered one
            if self.post_logout_redirect_uri is None:
                raise TokenError("invalid_request").with_cause("invalid_post_logout_redirect_uri")

        # Append state to the redirect URI if both are present
        if self.post_logout_redirect_uri and state:
            separator = "&" if "?" in self.post_logout_redirect_uri else "?"
            self.post_logout_redirect_uri = (
                f"{self.post_logout_redirect_uri}{separator}state={quote(state, safe='')}"
            )

    def dispatch(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Preserve the running logout plan when a front-channel iframe calls back."""
        plan = request.session.get(SESSION_KEY_PLAN)
        # A top-level navigation starts a new logout, even if an iframe stage was abandoned.
        # Without Fetch Metadata, only the current iframe stage identifies a callback.
        if (
            is_iframe_request(request)
            and plan
            and plan.bindings
            and plan.bindings[0].stage.view == IframeLogoutStageView
        ):
            return HttpResponse(status=200)
        return super().dispatch(request, *args, **kwargs)

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Dispatch the flow planner for the invalidation flow"""
        try:
            self.validate()
        except TokenError as exc:
            return bad_request_message(
                self.request,
                exc.description,
            )
        planner = FlowPlanner(self.flow)
        planner.allow_empty_flows = True

        context = {
            PLAN_CONTEXT_APPLICATION: self.application,
        }

        if self.post_logout_redirect_uri:
            context[PLAN_CONTEXT_POST_LOGOUT_REDIRECT_URI] = self.post_logout_redirect_uri

        frontchannel_logout_url = None

        # An unauthenticated logout request (e.g. the session already expired) is a no-op:
        # there is no session to end and no tokens to revoke. We still run the invalidation
        # flow below, so that e.g. redirect stages are executed.
        if request.user.is_authenticated:
            provider = self.oauth_provider
            auth_session = AuthenticatedSession.from_request(request, cast(User, request.user))

            session_key = (
                auth_session.session.session_key if auth_session and auth_session.session else None
            )

            if provider.logout_method == OAuth2LogoutMethod.FRONTCHANNEL:
                frontchannel_logout_url = build_frontchannel_logout_url(
                    provider, request, session_key
                )

            login = OAuth2SessionLogin.objects.filter(
                session=auth_session,
                provider=provider,
            ).first()
            if (
                login
                and provider.logout_method == OAuth2LogoutMethod.BACKCHANNEL
                and provider.logout_uri
            ):
                send_backchannel_logout_request.send(
                    provider.pk,
                    login.iss,
                    login.sub,
                    session_key,
                )
            if login:
                # The RP is logged out of this session now. This also prevents a duplicate
                # logout when UserLogoutStage triggers the logout and session deletion signals
                login.delete()

            if frontchannel_logout_url:
                context[PLAN_CONTEXT_OIDC_LOGOUT_IFRAME_SESSIONS] = [
                    {
                        "url": frontchannel_logout_url,
                        "provider_name": provider.name,
                        "binding": OAUTH2_BINDING,
                        "provider_type": (
                            f"{provider._meta.app_label}.{provider._meta.model_name}"
                        ),
                    }
                ]

            access_tokens = AccessToken.objects.filter(
                user=request.user,
                provider=provider,
            )
            if auth_session:
                access_tokens = access_tokens.filter(session=auth_session)
            access_tokens.delete()

        plan = planner.plan(request, context)

        if frontchannel_logout_url:
            plan.insert_stage(in_memory_stage(IframeLogoutStageView))

        plan.append_stage(in_memory_stage(SessionEndStage))
        return plan.to_redirect(self.request, self.flow)

    def post(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Handle POST requests for logout (same as GET per OIDC spec)"""
        return self.get(request, *args, **kwargs)
