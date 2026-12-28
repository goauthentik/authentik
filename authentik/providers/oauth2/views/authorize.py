"""authentik OAuth2 Authorization views"""

from base64 import urlsafe_b64decode
from dataclasses import InitVar, dataclass, field
from datetime import timedelta
from http import HTTPStatus
from json import JSONDecodeError, dumps, loads
from re import error as RegexError
from re import fullmatch
from typing import Any
from urllib.parse import parse_qs, quote, urlencode, urlparse, urlsplit, urlunparse, urlunsplit
from uuid import uuid4

from django.conf import settings
from django.http import HttpRequest, HttpResponse, HttpResponseRedirect
from django.http.response import Http404, HttpResponseBadRequest
from django.shortcuts import get_object_or_404
from django.utils import timezone, translation
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt
from structlog.stdlib import get_logger

from authentik.common.oauth.constants import (
    FORBIDDEN_URI_SCHEMES,
    PKCE_METHOD_PLAIN,
    PKCE_METHOD_S256,
    PROMPT_CONSENT,
    PROMPT_LOGIN,
    PROMPT_NONE,
    QS_LOGIN_HINT,
    SCOPE_BOUND_KEY,
    SCOPE_GITHUB,
    SCOPE_OFFLINE_ACCESS,
    SCOPE_OPENID,
    TOKEN_TYPE,
    UI_LOCALES,
)
from authentik.core.models import Application
from authentik.events.models import Event, EventAction
from authentik.events.signals import get_login_event
from authentik.flows.challenge import (
    PLAN_CONTEXT_TITLE,
    AutosubmitChallenge,
    HttpChallengeResponse,
)
from authentik.flows.exceptions import FlowNonApplicableException
from authentik.flows.models import Flow, in_memory_stage
from authentik.flows.planner import PLAN_CONTEXT_APPLICATION, PLAN_CONTEXT_SSO, FlowPlanner
from authentik.flows.stage import PLAN_CONTEXT_PENDING_USER_IDENTIFIER, StageView
from authentik.lib.utils.time import timedelta_from_string
from authentik.lib.views import bad_request_message
from authentik.policies.types import PolicyRequest
from authentik.policies.views import PolicyAccessView, RequestValidationError
from authentik.providers.oauth2.client import OAuthClientContext, OAuthClientResolver
from authentik.providers.oauth2.dpop import is_valid_jkt
from authentik.providers.oauth2.errors import (
    AuthorizeError,
    ClientIdError,
    OAuth2Error,
    RedirectUriError,
)
from authentik.providers.oauth2.id_token import IDToken
from authentik.providers.oauth2.models import (
    AccessToken,
    AuthorizationCode,
    GrantType,
    OAuth2Provider,
    OAuth2SessionLogin,
    RedirectURIMatchingMode,
    ResponseMode,
    ResponseTypes,
    ScopeMapping,
    join_resources,
)
from authentik.providers.oauth2.resources import (
    RESOURCE_PARAM,
    ResourceIndicatorError,
    resolve_resources,
)
from authentik.providers.oauth2.utils import HttpResponseRedirectScheme
from authentik.providers.oauth2.views.userinfo import UserInfoView
from authentik.stages.consent.models import ConsentClient, ConsentMode, ConsentStage
from authentik.stages.consent.stage import (
    PLAN_CONTEXT_CONSENT_CLIENT,
    PLAN_CONTEXT_CONSENT_HEADER,
    PLAN_CONTEXT_CONSENT_PERMISSIONS,
)

LOGGER = get_logger()

PLAN_CONTEXT_PARAMS = "goauthentik.io/providers/oauth2/params"
# Client making the authorization request, as an `OAuthClientContext`. Set in the context of
# application access policies and of the authorization flow.
PLAN_CONTEXT_OAUTH_CLIENT = "oauth_client"
SESSION_KEY_LAST_LOGIN_UID = "authentik/providers/oauth2/last_login_uid"

ALLOWED_PROMPT_PARAMS = {PROMPT_NONE, PROMPT_CONSENT, PROMPT_LOGIN}


def consent_client_for(
    client: OAuthClientContext, redirect_uri: str | None = None
) -> ConsentClient | None:
    """Client consent is given to. Consent for the provider's registered client is given
    to its application, as it always has been; every other client gets its own consent,
    which neither the application's nor another client's consent can satisfy."""
    if client.is_registered_client:
        return None
    redirect_host = None
    if redirect_uri:
        redirect = urlparse(redirect_uri)
        # Redirect URIs of native apps may use a private-use scheme instead of a host
        redirect_host = redirect.hostname or redirect.scheme or None
        if redirect_host == urlparse(client.client_id).hostname:
            redirect_host = None
    return ConsentClient(
        client_id=client.client_id,
        name=client.display_name,
        redirect_host=redirect_host,
    )


@dataclass(slots=True)
class OAuthAuthorizationParams:
    """Parameters required to authorize an OAuth Client"""

    client_id: str
    redirect_uri: str
    response_type: str
    response_mode: str | None
    scope: set[str]
    state: str | None
    nonce: str | None
    prompt: set[str]
    grant_type: str

    provider: OAuth2Provider = field(default_factory=OAuth2Provider)

    request: str | None = None

    max_age: int | None = None

    code_challenge: str | None = None
    code_challenge_method: str | None = None
    dpop_jkt: str | None = None

    # Resolved client making the request. Params pickled into a flow plan before this
    # field existed have no `client` slot; `__setstate__` defaults it to None.
    client: OAuthClientContext | None = None
    # Resources (RFC 8707) the grant is restricted to, see `check_resources()`. Declared
    # after `client` for the same reason.
    resources: tuple[str, ...] = ()

    github_compat: InitVar[bool] = False
    raw_max_age: InitVar[str | None] = None

    def __getstate__(self) -> dict[str, Any]:
        # Pickle by slot name. Field order is irrelevant; unpickling sets each slot by name.
        return {name: getattr(self, name) for name in self.__slots__ if hasattr(self, name)}

    def __setstate__(self, state: dict[str, Any] | tuple[Any, dict[str, Any]]) -> None:
        # Older flow plans were pickled with the default slot state (a (None, slots) tuple)
        # and without the `client` slot.
        if isinstance(state, tuple):
            state = state[1]
        state = {"client": None, **state}
        for name, value in state.items():
            setattr(self, name, value)

    @staticmethod
    def from_request(
        request: HttpRequest,
        github_compat=False,
        resolver: OAuthClientResolver | None = None,
    ) -> OAuthAuthorizationParams:
        """
        Get all the params used by the Authorization Code Flow
        (and also for the Implicit and Hybrid).

        See: http://openid.net/specs/openid-connect-core-1_0.html#AuthRequest
        """
        # POST requests are redirected to an equivalent GET by AuthorizationFlowInitView
        query_dict = request.GET
        redirect_uri = query_dict.get("redirect_uri", "")

        response_type = query_dict.get("response_type", "")

        # Validate and check the response_mode against the predefined dict
        # Set to Query or Fragment if not defined in request
        response_mode = query_dict.get("response_mode", False)

        dpop_jkt = query_dict.get("dpop_jkt")
        client_id = query_dict.get("client_id", "")
        resolver = resolver or OAuthClientResolver.legacy()
        params = OAuthAuthorizationParams(
            client_id=client_id,
            client=resolver.resolve(request, client_id),
            redirect_uri=redirect_uri,
            response_type=response_type,
            response_mode=response_mode,
            grant_type="",
            scope=set(query_dict.get("scope", "").split()),
            state=query_dict.get("state"),
            nonce=query_dict.get("nonce"),
            prompt=ALLOWED_PROMPT_PARAMS.intersection(set(query_dict.get("prompt", "").split())),
            request=query_dict.get("request", None),
            code_challenge=query_dict.get("code_challenge"),
            code_challenge_method=query_dict.get("code_challenge_method", "plain"),
            dpop_jkt=dpop_jkt,
            github_compat=github_compat,
            raw_max_age=query_dict.get("max_age"),
        )
        # Checked last, so that malformed requests are refused for their other errors first
        params.check_resources(query_dict.getlist(RESOURCE_PARAM))
        return params

    def __post_init__(self, github_compat=False, raw_max_age=None):
        if not self.client:
            LOGGER.warning("Invalid client identifier", client_id=self.client_id)
            raise ClientIdError(client_id=self.client_id)
        self.provider: OAuth2Provider = self.client.provider
        self.check_redirect_uri()
        if self.request:
            # We don't support request objects, but the error must still be returned to the
            # client using the response mode and type it requested - which, may only be present
            # inside the request object. So we parse just enough to handle this
            self.resolve_routing_from_request_object()
            self.grant_type = self.resolve_grant_type()
            self.set_default_response_mode()
            raise AuthorizeError(
                self.redirect_uri,
                error="request_not_supported",
                grant_type=self.grant_type or "",
                state=self.state,
                response_mode=self.response_mode,
            )
        self.check_grant()
        self.check_scope(github_compat)
        self.check_dpop_jkt()
        self.check_nonce()
        self.check_code_challenge()
        self.check_max_age(raw_max_age)

    def resolve_grant_type(self) -> str | None:
        """Map the response_type to the grant_type/flow it implies, without validation."""
        self.normalize_response_type()
        return {
            ResponseTypes.CODE: GrantType.AUTHORIZATION_CODE,
            ResponseTypes.ID_TOKEN: GrantType.IMPLICIT,
            ResponseTypes.ID_TOKEN_TOKEN: GrantType.IMPLICIT,
            ResponseTypes.CODE_TOKEN: GrantType.HYBRID,
            ResponseTypes.CODE_ID_TOKEN: GrantType.HYBRID,
            ResponseTypes.CODE_ID_TOKEN_TOKEN: GrantType.HYBRID,
        }.get(self.response_type)

    def normalize_response_type(self):
        """The order of space-delimited response_type values does not matter
        (RFC 6749 Section 3.1.1), so replace the given value with the matching
        canonical ResponseTypes value, if any."""
        if not isinstance(self.response_type, str):
            return
        requested = sorted(self.response_type.split(" "))
        for response_type in ResponseTypes.values:
            if sorted(response_type.split(" ")) == requested:
                self.response_type = response_type
                return

    def set_default_response_mode(self):
        """Default the response mode based on the grant type when not explicitly requested."""
        if self.response_mode not in ResponseMode.values:
            self.response_mode = ResponseMode.QUERY
            if self.grant_type in [GrantType.IMPLICIT, GrantType.HYBRID]:
                self.response_mode = ResponseMode.FRAGMENT

    def resolve_routing_from_request_object(self):
        """Best-effort decode of the by-value request object to recover the response routing
        parameters (response_type, response_mode) when they aren't passed as top-level request
        parameters. Only these two values are read - used solely to return errors via the
        response mode the client requested. The object is not verified or otherwise processed."""
        if not self.request:
            return
        try:
            payload = self.request.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            claims = loads(urlsafe_b64decode(payload))
        except IndexError, ValueError, JSONDecodeError:
            return
        if not isinstance(claims, dict):
            return
        if not self.response_type:
            self.response_type = claims.get("response_type", "")
        if not self.response_mode:
            self.response_mode = claims.get("response_mode", False)

    def check_grant(self):
        """Check grant"""
        # Determine which flow to use.
        self.grant_type = self.resolve_grant_type()
        # Grant type validation.
        if not self.grant_type:
            LOGGER.warning("Invalid response type", type=self.response_type)
            raise AuthorizeError(
                redirect_uri=self.redirect_uri,
                error="unsupported_response_type",
                grant_type="",
                state=self.state,
                response_mode=self.response_mode,
            )

        if self.grant_type not in self.client.grant_types:
            LOGGER.warning("Invalid grant_type for provider", grant_type=self.grant_type)
            raise AuthorizeError(
                redirect_uri=self.redirect_uri,
                error="invalid_request",
                grant_type=self.grant_type,
                state=self.state,
                response_mode=self.response_mode,
            )

        self.set_default_response_mode()

    def check_redirect_uri(self):
        """Redirect URI validation."""
        allowed_redirect_urls = list(self.client.redirect_uris)
        if not self.redirect_uri:
            LOGGER.warning("Missing redirect uri.")
            raise RedirectUriError("", allowed_redirect_urls).with_cause("redirect_uri_missing")

        match_found = False
        for allowed in allowed_redirect_urls:
            if allowed.matching_mode == RedirectURIMatchingMode.STRICT:
                if self.redirect_uri == allowed.url:
                    match_found = True
                    break
            if allowed.matching_mode == RedirectURIMatchingMode.REGEX:
                try:
                    if fullmatch(allowed.url, self.redirect_uri):
                        match_found = True
                        break
                except RegexError as exc:
                    LOGGER.warning(
                        "Failed to parse regular expression",
                        exc=exc,
                        url=allowed.url,
                        provider=self.provider,
                    )
        if not match_found:
            raise RedirectUriError(self.redirect_uri, allowed_redirect_urls).with_cause(
                "redirect_uri_no_match"
            )
        # Check against forbidden schemes
        if urlparse(self.redirect_uri).scheme in FORBIDDEN_URI_SCHEMES:
            raise RedirectUriError(self.redirect_uri, allowed_redirect_urls).with_cause(
                "redirect_uri_forbidden_scheme"
            )

    def check_scope(self, github_compat=False):
        """Ensure openid scope is set in Hybrid flows, or when requesting an id_token"""
        default_scope_names = set(
            ScopeMapping.objects.filter(provider__in=[self.provider]).values_list(
                "scope_name", flat=True
            )
        )
        if len(self.scope) == 0:
            self.scope = default_scope_names
            LOGGER.info(
                "No scopes requested, defaulting to all configured scopes", scopes=self.scope
            )
        scopes_to_check = self.scope
        if github_compat:
            scopes_to_check = self.scope - SCOPE_GITHUB
        if not scopes_to_check.issubset(default_scope_names):
            LOGGER.info(
                "Application requested scopes not configured, setting to overlap",
                scope_allowed=default_scope_names,
                scope_given=self.scope,
            )
            self.scope = self.scope.intersection(default_scope_names)
        if SCOPE_OPENID not in self.scope and (
            self.grant_type == GrantType.HYBRID
            or self.response_type in [ResponseTypes.ID_TOKEN, ResponseTypes.ID_TOKEN_TOKEN]
        ):
            LOGGER.warning("Missing 'openid' scope.")
            raise AuthorizeError(
                redirect_uri=self.redirect_uri,
                error="invalid_scope",
                grant_type=self.grant_type,
                state=self.state,
                response_mode=self.response_mode,
            ).with_cause("scope_openid_missing")
        if SCOPE_OFFLINE_ACCESS in self.scope:
            # https://openid.net/specs/openid-connect-core-1_0.html#OfflineAccess
            # Don't explicitly request consent with offline_access, as the spec allows for
            # "other conditions for processing the request permitting offline access to the
            # requested resources are in place"
            # which we interpret as "the admin picks an authorization flow with or without consent"
            if self.response_type not in [
                ResponseTypes.CODE,
                ResponseTypes.CODE_TOKEN,
                ResponseTypes.CODE_ID_TOKEN,
                ResponseTypes.CODE_ID_TOKEN_TOKEN,
            ]:
                # offline_access requires a response type that has some sort of token
                # Spec says to ignore the scope when the response_type wouldn't result
                # in an authorization code being generated
                self.scope.remove(SCOPE_OFFLINE_ACCESS)
        # Key binding requires dpop_jkt at authorization time
        if SCOPE_BOUND_KEY in self.scope and not self.dpop_jkt:
            raise AuthorizeError(
                self.redirect_uri,
                error="invalid_request",
                grant_type=self.grant_type,
                state=self.state,
                response_mode=self.response_mode,
                description="dpop_jkt is required when bound_key scope is requested",
            )
        # dpop_jkt should only be set if requesting the key binding scope
        if SCOPE_BOUND_KEY not in self.scope and self.dpop_jkt:
            raise AuthorizeError(
                self.redirect_uri,
                error="invalid_request",
                grant_type=self.grant_type,
                state=self.state,
                response_mode=self.response_mode,
                description="dpop_jkt is set when bound_key scope is not requested",
            )

    def check_dpop_jkt(self):
        """Validate dpop_jkt format if provided."""
        if self.dpop_jkt and not is_valid_jkt(self.dpop_jkt):
            raise AuthorizeError(
                self.redirect_uri,
                error="invalid_request",
                grant_type=self.grant_type,
                state=self.state,
                response_mode=self.response_mode,
                description="dpop_jkt must be a base64url-encoded SHA-256 JWK thumbprint",
            )

    def check_nonce(self):
        """Nonce parameter validation."""
        # nonce is required for all flows that return an id_token from the authorization endpoint,
        # see https://openid.net/specs/openid-connect-core-1_0.html#ImplicitAuthRequest or
        # https://openid.net/specs/openid-connect-core-1_0.html#HybridIDToken and
        # https://bitbucket.org/openid/connect/issues/972/nonce-requirement-in-hybrid-auth-request
        if self.response_type not in [
            ResponseTypes.ID_TOKEN,
            ResponseTypes.ID_TOKEN_TOKEN,
            ResponseTypes.CODE_ID_TOKEN,
            ResponseTypes.CODE_ID_TOKEN_TOKEN,
        ]:
            return
        if SCOPE_OPENID not in self.scope:
            return
        if not self.nonce:
            LOGGER.warning("Missing nonce for OpenID Request")
            raise AuthorizeError(
                redirect_uri=self.redirect_uri,
                error="invalid_request",
                grant_type=self.grant_type,
                state=self.state,
                response_mode=self.response_mode,
            ).with_cause("nonce_missing")

    def check_code_challenge(self):
        """PKCE validation of the transformation method."""
        if self.code_challenge and self.code_challenge_method not in [
            PKCE_METHOD_PLAIN,
            PKCE_METHOD_S256,
        ]:
            raise AuthorizeError(
                redirect_uri=self.redirect_uri,
                error="invalid_request",
                grant_type=self.grant_type,
                state=self.state,
                response_mode=self.response_mode,
                description=f"Unsupported challenge method {self.code_challenge_method}",
            )

    def check_max_age(self, raw_max_age: str | None):
        """max_age is a number of seconds, so it must be a non-negative integer"""
        if not raw_max_age:
            return
        try:
            self.max_age = int(raw_max_age)
        except ValueError:
            self.max_age = None
        if self.max_age is None or self.max_age < 0:
            raise AuthorizeError(
                redirect_uri=self.redirect_uri,
                error="invalid_request",
                grant_type=self.grant_type,
                state=self.state,
                response_mode=self.response_mode,
            ).with_cause("max_age_invalid")

    def check_resources(self, requested: list[str]):
        """Resource indicators (RFC 8707) the grant is restricted to"""
        try:
            self.resources = resolve_resources(self.bound_client(), requested)
        except ResourceIndicatorError as exc:
            raise AuthorizeError(
                redirect_uri=self.redirect_uri,
                error="invalid_target",
                grant_type=self.grant_type,
                state=self.state,
                response_mode=self.response_mode,
            ).with_cause(exc.cause) from None

    def resource_binding(self) -> str | None:
        """Resources to record on grants. Parameters stored in a flow plan before resources
        were parsed have none."""
        return join_resources(getattr(self, "resources", ()))

    def create_code(self, request: HttpRequest) -> AuthorizationCode:
        """Create an AuthorizationCode object for the request"""
        auth_event = get_login_event(request)

        now = timezone.now()

        code = AuthorizationCode(
            user=request.user,
            provider=self.provider,
            auth_time=auth_event.created if auth_event else now,
            code=uuid4().hex,
            expires=now + timedelta_from_string(self.provider.access_code_validity),
            scope=self.scope,
            nonce=self.nonce,
            session=request.session["authenticatedsession"],
        )

        if self.code_challenge and self.code_challenge_method:
            code.code_challenge = self.code_challenge
            code.code_challenge_method = self.code_challenge_method

        if self.dpop_jkt:
            code.dpop_jkt = self.dpop_jkt

        code.bind_client(
            self.bound_client(), redirect_uri=self.redirect_uri, resource=self.resource_binding()
        )
        return code

    def bound_client(self) -> OAuthClientContext:
        """Client grants for this request are issued to. Parameters stored in a flow plan
        before the client was resolved belong to the provider's registered client."""
        return self.client or OAuthClientContext.for_provider(self.provider)

    def consent_client(self) -> ConsentClient | None:
        """Client consent is given to, see `consent_client_for()`"""
        return consent_client_for(self.bound_client(), self.redirect_uri)


# The authorization request is accepted cross-site as a GET already, so accepting it as a
# form POST adds no CSRF exposure. Steps that change state run in flows, which keep their checks.
@method_decorator(csrf_exempt, name="dispatch")
class AuthorizationFlowInitView(PolicyAccessView):
    """OAuth2 Flow initializer, checks access to application and starts flow"""

    params: OAuthAuthorizationParams
    client: OAuthClientContext
    # Enable GitHub compatibility (only allow for scopes which are handled
    # differently for github compat)
    github_compat = False

    def pre_permission_check(self):
        """Check prompt parameter before checking permission/authentication,
        see https://openid.net/specs/openid-connect-core-1_0.html#rfc.section.3.1.2.6"""
        # Quick sanity check at the beginning to prevent event spamming
        if len(self.request.GET) < 1:
            raise Http404
        try:
            self.params = OAuthAuthorizationParams.from_request(
                self.request,
                github_compat=self.github_compat,
                resolver=self.get_client_resolver(),
            )
        except AuthorizeError as error:
            LOGGER.warning(error.description, redirect_uri=error.redirect_uri, cause=error.cause)
            raise RequestValidationError(error.get_response(self.request)) from None
        except OAuth2Error as error:
            LOGGER.warning(error.description, cause=error.cause)
            raise RequestValidationError(
                bad_request_message(self.request, error.description, title=error.error)
            ) from None
        except OAuth2Provider.DoesNotExist:
            raise Http404 from None
        if PROMPT_NONE in self.params.prompt and not self.request.user.is_authenticated:
            # When "prompt" is set to "none" but the user is not logged in, show an error message
            error = AuthorizeError(
                self.params.redirect_uri,
                "login_required",
                self.params.grant_type,
                self.params.state,
                self.params.response_mode,
            )
            raise RequestValidationError(error.get_response(self.request))

    def get_client_resolver(self) -> OAuthClientResolver:
        """Resolver used to find the client (and its provider) for this request"""
        return OAuthClientResolver.legacy()

    def resolve_provider_application(self):
        # The client was resolved while parsing the request in `pre_permission_check`
        if not self.params.client:
            raise Http404
        self.client = self.params.client
        self.provider = self.client.provider
        self.application = self.provider.application

    def modify_flow_context(self, flow: Flow, context: dict[str, Any]) -> dict[str, Any]:
        if QS_LOGIN_HINT in self.request.GET:
            context[PLAN_CONTEXT_PENDING_USER_IDENTIFIER] = self.request.GET.get(QS_LOGIN_HINT)
        return super().modify_flow_context(flow, context)

    def modify_policy_request(self, request: PolicyRequest) -> PolicyRequest:
        request.context[PLAN_CONTEXT_OAUTH_CLIENT] = self.client
        request.context["oauth_scopes"] = self.params.scope
        request.context["oauth_grant_type"] = self.params.grant_type
        request.context["oauth_code_challenge"] = self.params.code_challenge
        request.context["oauth_code_challenge_method"] = self.params.code_challenge_method
        request.context["oauth_max_age"] = self.params.max_age
        request.context["oauth_redirect_uri"] = self.params.redirect_uri
        request.context["oauth_response_type"] = self.params.response_type
        request.context["oauth_resources"] = list(self.params.resources)
        return request

    def dispatch_with_language(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Activate language from OIDC specific ui_locales parameter, picking the earliest one
        available"""
        selected_language = None
        if UI_LOCALES in self.request.GET:
            languages = str(self.request.GET[UI_LOCALES]).split(" ")
            for language in languages:
                if translation.check_for_language(language):
                    selected_language = translation.get_supported_language_variant(language)
                    LOGGER.debug(
                        "Activating language from oidc ui_locales", locale=selected_language
                    )
                    break
        if selected_language:
            with translation.override(selected_language):
                response = super().dispatch(request, *args, **kwargs)
            response.set_cookie(
                settings.LANGUAGE_COOKIE_NAME,
                selected_language,
                max_age=settings.LANGUAGE_COOKIE_AGE,
                path=settings.LANGUAGE_COOKIE_PATH,
                domain=settings.LANGUAGE_COOKIE_DOMAIN,
                secure=settings.LANGUAGE_COOKIE_SECURE,
                httponly=settings.LANGUAGE_COOKIE_HTTPONLY,
                samesite=settings.LANGUAGE_COOKIE_SAMESITE,
            )
            if isinstance(response, HttpResponseRedirect):
                parsed_url = urlparse(response.url)
                args = parse_qs(parsed_url.query, keep_blank_values=True)
                args["locale"] = selected_language
                response["Location"] = urlunparse(
                    parsed_url._replace(query=urlencode(args, quote_via=quote, doseq=True))
                )
            return response
        return super().dispatch(request, *args, **kwargs)

    def dispatch(self, request: HttpRequest, *args, **kwargs):
        if request.method == "POST":
            return self.redirect_post_to_get(request)
        # Activate language before parsing params (error messages should be localized)
        return self.dispatch_with_language(request, *args, **kwargs)

    def redirect_post_to_get(self, request: HttpRequest) -> HttpResponse:
        """Answer a form POST authorization request (OIDC Core 3.1.2.1) with a redirect to the
        equivalent GET request. The parameters then survive the login step in the `next` URL
        like any other request, and the browser sends SameSite=Lax cookies on the follow-up
        top-level navigation. Parameters in the body take precedence over the query string."""
        params = request.GET.copy()
        for key, values in request.POST.lists():
            params.setlist(key, values)
        response = HttpResponseRedirect(f"{request.path}?{params.urlencode()}")
        response.status_code = HTTPStatus.SEE_OTHER
        return response

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Start FlowPLanner, return to flow executor shell"""
        # Require a login event to be set, otherwise make the user re-login
        login_event = get_login_event(request)
        if not login_event:
            LOGGER.warning("request with no login event")
            return self.handle_no_permission()
        login_uid = str(login_event.pk)
        # After we've checked permissions, and the user has access, check if we need
        # to re-authenticate the user
        if self.params.max_age:
            # Attempt to check via the session's login event if set, otherwise we can't
            # check
            login_time = login_event.created
            current_age: timedelta = timezone.now() - login_time
            if current_age.total_seconds() > self.params.max_age:
                LOGGER.debug(
                    "Triggering authentication as max_age requirement",
                    max_age=self.params.max_age,
                    ago=int(current_age.total_seconds()),
                )
                # Since we already need to re-authenticate the user, set the old login UID
                # in case this request has both max_age and prompt=login
                self.request.session[SESSION_KEY_LAST_LOGIN_UID] = login_uid
                return self.handle_no_permission()
        # If prompt=login, we need to re-authenticate the user regardless. max_age=0 is
        # defined as equivalent to prompt=login, see
        # https://openid.net/specs/openid-connect-core-1_0.html#AuthRequest
        # Check if we're not already doing the re-authentication
        if PROMPT_LOGIN in self.params.prompt or self.params.max_age == 0:
            # No previous login UID saved, so save the current uid and trigger
            # re-login, or previous login UID matches current one, so no re-login happened yet
            if (
                SESSION_KEY_LAST_LOGIN_UID not in self.request.session
                or login_uid == self.request.session[SESSION_KEY_LAST_LOGIN_UID]
            ):
                self.request.session[SESSION_KEY_LAST_LOGIN_UID] = login_uid
                return self.handle_no_permission()
        scope_descriptions = UserInfoView().get_scope_descriptions(
            self.params.scope, self.params.provider
        )
        # Regardless, we start the planner and return to it
        planner = FlowPlanner(self.provider.authorization_flow)
        planner.allow_empty_flows = True
        context: dict[str, Any] = {
            PLAN_CONTEXT_SSO: True,
            PLAN_CONTEXT_APPLICATION: self.application,
            # OAuth2 related params
            PLAN_CONTEXT_PARAMS: self.params,
            PLAN_CONTEXT_OAUTH_CLIENT: self.client,
            # Consent related params
            PLAN_CONTEXT_CONSENT_HEADER: _("You're about to sign into %(application)s.")
            % {"application": self.application.name},
            PLAN_CONTEXT_CONSENT_PERMISSIONS: scope_descriptions,
        }
        consent_client = self.params.consent_client()
        if consent_client:
            context[PLAN_CONTEXT_CONSENT_CLIENT] = consent_client
        try:
            plan = planner.plan(self.request, context)
        except FlowNonApplicableException:
            return self.handle_no_permission_authenticated()
        # OpenID clients can specify a `prompt` parameter, and if its set to consent we
        # need to inject a consent stage
        if PROMPT_CONSENT in self.params.prompt:
            if not any(isinstance(x.stage, ConsentStage) for x in plan.bindings):
                # Plan does not have any consent stage, so we add an in-memory one
                stage = ConsentStage(
                    name="OAuth2 Provider In-memory consent stage",
                    mode=ConsentMode.ALWAYS_REQUIRE,
                )
                plan.append_stage(stage)

        plan.append_stage(in_memory_stage(OAuthFulfillmentStage))

        return plan.to_redirect(
            self.request,
            self.provider.authorization_flow,
            # We can only skip the flow executor and directly go to the final redirect URL if
            #  we can submit the data to the RP via URL
            allowed_silent_types=(
                [OAuthFulfillmentStage]
                if self.params.response_mode in [ResponseMode.QUERY, ResponseMode.FRAGMENT]
                else []
            ),
        )


class OAuthFulfillmentStage(StageView):
    """Final stage, restores params from Flow."""

    params: OAuthAuthorizationParams
    provider: OAuth2Provider
    application: Application

    def redirect(self, uri: str) -> HttpResponse:
        """Redirect using HttpResponseRedirectScheme, compatible with non-http schemes"""
        parsed = urlparse(uri)

        if self.params.response_mode == ResponseMode.FORM_POST:
            # parse_qs returns a dictionary with values wrapped in lists, however
            # we need a flat dictionary for the autosubmit challenge

            # this picks the first item in the list if the value is a list,
            # otherwise just the value as-is
            query_params = dict(
                (k, v[0] if isinstance(v, list) else v)
                for k, v in parse_qs(parsed.query, keep_blank_values=True).items()
            )

            challenge = AutosubmitChallenge(
                data={
                    "component": "ak-stage-autosubmit",
                    "title": self.executor.plan.context.get(
                        PLAN_CONTEXT_TITLE,
                        _("Redirecting to {app}...").format(app=self.application.name),
                    ),
                    "url": self.params.redirect_uri,
                    "attrs": query_params,
                }
            )

            challenge.is_valid()
            self.executor.stage_ok()
            return HttpChallengeResponse(
                challenge=challenge,
            )
        self.executor.stage_ok()
        return HttpResponseRedirectScheme(uri, allowed_schemes=[parsed.scheme])

    def post(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Wrapper when this stage gets hit with a post request"""
        return self.get(request, *args, **kwargs)

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """final Stage of an OAuth2 Flow"""
        if PLAN_CONTEXT_PARAMS not in self.executor.plan.context:
            LOGGER.warning("Got to fulfillment stage with no pending context")
            return HttpResponseBadRequest()
        self.params: OAuthAuthorizationParams = self.executor.plan.context.pop(PLAN_CONTEXT_PARAMS)
        self.application: Application = self.executor.plan.context.pop(PLAN_CONTEXT_APPLICATION)
        self.provider = get_object_or_404(OAuth2Provider, pk=self.application.provider_id)
        if self.params.bound_client().provider.pk != self.provider.pk:
            LOGGER.warning("Authorization client does not belong to the flow's application")
            return HttpResponseBadRequest()
        try:
            # At this point we don't need to check permissions anymore
            if {PROMPT_NONE, PROMPT_CONSENT}.issubset(self.params.prompt):
                raise AuthorizeError(
                    self.params.redirect_uri,
                    "consent_required",
                    self.params.grant_type,
                    self.params.state,
                    self.params.response_mode,
                )
            Event.new(
                EventAction.AUTHORIZE_APPLICATION,
                authorized_application=self.application,
                flow=self.executor.plan.flow_pk,
                scopes=" ".join(self.params.scope),
            ).from_http(self.request)
            return self.redirect(self.create_response_uri())
        except (ClientIdError, RedirectUriError) as error:
            error.to_event(application=self.application).from_http(request)
            self.executor.stage_invalid()

            return bad_request_message(request, error.description, title=error.error)
        except AuthorizeError as error:
            error.to_event(application=self.application).from_http(request)
            self.executor.stage_invalid()
            return error.get_response(self.request)

    def create_response_uri(self) -> str:
        """Create a final Response URI the user is redirected to."""
        uri = urlsplit(self.params.redirect_uri)

        try:
            code = None

            if self.params.grant_type in [
                GrantType.AUTHORIZATION_CODE,
                GrantType.HYBRID,
            ]:
                code = self.params.create_code(self.request)
                code.save()

            if self.params.response_mode == ResponseMode.QUERY:
                query_params = parse_qs(uri.query)
                query_params["code"] = code.code
                if self.params.state is not None:
                    query_params["state"] = self.params.state

                uri = uri._replace(query=urlencode(query_params, doseq=True))
                return urlunsplit(uri)

            if self.params.response_mode == ResponseMode.FRAGMENT:
                query_fragment = {}
                if self.params.grant_type in [GrantType.AUTHORIZATION_CODE]:
                    query_fragment["code"] = code.code
                    if self.params.state is not None:
                        query_fragment["state"] = self.params.state
                else:
                    query_fragment = self.create_implicit_response(code)

                uri = uri._replace(
                    fragment=uri.fragment + urlencode(query_fragment, doseq=True),
                )

                return urlunsplit(uri)

            if self.params.response_mode == ResponseMode.FORM_POST:
                post_params = {}
                if self.params.grant_type in [GrantType.AUTHORIZATION_CODE]:
                    post_params["code"] = code.code
                    if self.params.state is not None:
                        post_params["state"] = self.params.state
                else:
                    post_params = self.create_implicit_response(code)

                uri = uri._replace(query=urlencode(post_params, doseq=True))

                return urlunsplit(uri)

            raise OAuth2Error()
        except OAuth2Error as error:
            LOGGER.warning("Error when trying to create response uri", error=error)
            raise AuthorizeError(
                self.params.redirect_uri,
                "server_error",
                self.params.grant_type,
                self.params.state,
                self.params.response_mode,
            ) from None

    def create_implicit_response(self, code: AuthorizationCode | None) -> dict:
        """Create implicit response's URL Fragment dictionary"""
        query_fragment = {}
        auth_event = get_login_event(self.request)

        now = timezone.now()
        access_token_expiry = now + timedelta_from_string(self.provider.access_token_validity)
        token = AccessToken(
            user=self.request.user,
            scope=self.params.scope,
            expires=access_token_expiry,
            provider=self.provider,
            auth_time=auth_event.created if auth_event else now,
            session=self.request.session["authenticatedsession"],
        )
        token.bind_client(self.params.bound_client(), resource=self.params.resource_binding())

        id_token = IDToken.new(self.provider, token, self.request)
        id_token.nonce = self.params.nonce

        if self.params.response_type in [
            ResponseTypes.CODE_ID_TOKEN,
            ResponseTypes.CODE_ID_TOKEN_TOKEN,
        ]:
            id_token.c_hash = code.c_hash
        token.id_token = id_token

        # Check if response_type must include access_token in the response.
        if self.params.response_type in [
            ResponseTypes.ID_TOKEN_TOKEN,
            ResponseTypes.CODE_ID_TOKEN_TOKEN,
            ResponseTypes.CODE_TOKEN,
        ]:
            query_fragment["access_token"] = token.token
            # Get at_hash of the current token and update the id_token
            id_token.at_hash = token.at_hash

        # Check if response_type must include id_token in the response.
        if self.params.response_type in [
            ResponseTypes.ID_TOKEN,
            ResponseTypes.ID_TOKEN_TOKEN,
            ResponseTypes.CODE_ID_TOKEN,
            ResponseTypes.CODE_ID_TOKEN_TOKEN,
        ]:
            query_fragment["id_token"] = self.provider.encode(id_token.to_dict())
            token._id_token = dumps(id_token.to_dict())

        token.save()
        OAuth2SessionLogin.record(token, id_token)

        # Code parameter must be present if it's Hybrid Flow.
        if self.params.grant_type == GrantType.HYBRID:
            query_fragment["code"] = code.code

        query_fragment["token_type"] = TOKEN_TYPE
        query_fragment["expires_in"] = int(
            timedelta_from_string(self.provider.access_token_validity).total_seconds()
        )
        if self.params.state is not None:
            query_fragment["state"] = self.params.state
        return query_fragment
