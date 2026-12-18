"""authentik access helper classes"""

from hashlib import sha256
from typing import Any

from django.contrib import messages
from django.contrib.auth.mixins import AccessMixin
from django.http import Http404, HttpRequest, HttpResponse
from django.utils.translation import gettext as _
from django.views.generic.base import View
from structlog.stdlib import get_logger

from authentik.core.apps import AppAccessWithoutBindings
from authentik.core.models import Application, Provider, User
from authentik.events.signals import get_login_event
from authentik.flows.exceptions import EmptyFlowException, FlowNonApplicableException
from authentik.flows.models import Flow, FlowDesignation
from authentik.flows.planner import (
    PLAN_CONTEXT_APPLICATION,
    PLAN_CONTEXT_CONTINUOUS_LOGIN_HOLD,
    PLAN_CONTEXT_POST,
    FlowPlanner,
)
from authentik.flows.views.executor import (
    SESSION_KEY_POST,
    ToDefaultFlow,
)
from authentik.lib.tracing.exceptions import TracingIgnoredException
from authentik.policies.denied import AccessDeniedResponse
from authentik.policies.engine import PolicyEngine
from authentik.policies.models import PolicyBindingModel
from authentik.policies.types import PolicyRequest, PolicyResult

LOGGER = get_logger()

SESSION_KEY_FORCED_LOGIN = "authentik/policies/forced_login"
# A browser rarely has more than a couple of pending logins at once; cap the number
# of records so that abandoned requests cannot grow the session without bound.
MAX_PENDING_FORCED_LOGINS = 5


class RequestValidationError(TracingIgnoredException):
    """Error raised in pre_permission_check, when a request is invalid."""

    response: HttpResponse | None

    def __init__(self, response: HttpResponse | None = None):
        super().__init__()
        if response:
            self.response = response


class PolicyAccessView(AccessMixin, View):
    """Mixin class for usage in Authorization views.
    Provider functions to check application access, etc"""

    provider: Provider | None = None
    application: Application | None = None

    def pre_permission_check(self):
        """Optionally hook in before permission check to check if a request is valid.
        Can raise `RequestValidationError` to return a response."""

    def resolve_provider_application(self):
        """Resolve self.provider and self.application. *.DoesNotExist Exceptions cause a normal
        AccessDenied view to be shown. An Http404 exception
        is not caught, and will return directly"""
        raise NotImplementedError

    def continuous_login_hold_required(self) -> bool:
        """Keep other tabs paused until this provider's authorization flow finishes."""
        return True

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        try:
            self.pre_permission_check()
        except RequestValidationError as exc:
            if exc.response:
                return exc.response
            return self.handle_no_permission()
        try:
            self.resolve_provider_application()
        except (Application.DoesNotExist, Provider.DoesNotExist) as exc:
            LOGGER.warning("failed to resolve application", exc=exc)
            return self.handle_no_permission_authenticated(
                PolicyResult(False, _("Failed to resolve application"))
            )
        # Check if user is unauthenticated, so we pass the application
        # for the identification stage
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        # Check permissions
        result = self.user_has_access()
        if not result.passing:
            return self.handle_no_permission_authenticated(result)
        return super().dispatch(request, *args, **kwargs)

    def handle_no_permission(self) -> HttpResponse:
        """User has no access and is not authenticated, so we remember the application
        they try to access and redirect to the login URL. The application is saved to show
        a hint on the Identification Stage what the user should login for."""
        flow_context = {}
        authn_flow = None
        if self.application:
            flow_context[PLAN_CONTEXT_APPLICATION] = self.application
            if not self.continuous_login_hold_required():
                flow_context[PLAN_CONTEXT_CONTINUOUS_LOGIN_HOLD] = False
            if self.provider and self.provider.authentication_flow:
                authn_flow = self.provider.authentication_flow
        # Because this view might get hit with a POST request, we need to preserve that data
        # since later views might need it (mostly SAML)
        if self.request.method.lower() == "post":
            self.request.session[SESSION_KEY_POST] = self.request.POST
            flow_context[PLAN_CONTEXT_POST] = self.request.POST

        if not authn_flow:
            authn_flow = ToDefaultFlow.get_flow(self.request, FlowDesignation.AUTHENTICATION)
            if not authn_flow:
                raise Http404
        planner = FlowPlanner(authn_flow)
        try:
            plan = planner.plan(self.request, self.modify_flow_context(authn_flow, flow_context))
        except (FlowNonApplicableException, EmptyFlowException) as exc:
            LOGGER.warning("Non-applicable authentication flow", exc=exc)
            raise Http404 from None
        return plan.to_redirect(self.request, authn_flow, next=self.request.get_full_path())

    def handle_no_permission_authenticated(
        self, result: PolicyResult | None = None
    ) -> HttpResponse:
        """Function called when user has no permissions but is authenticated"""
        response = AccessDeniedResponse(self.request)
        if result:
            response.policy_result = result
        return response

    def modify_policy_request(self, request: PolicyRequest) -> PolicyRequest:
        """optionally modify the policy request"""
        return request

    def modify_flow_context(self, flow: Flow, context: dict[str, Any]) -> dict[str, Any]:
        """optionally modify the flow context which is used for the authentication flow"""
        return context

    def user_has_access(
        self, user: User | None = None, pbm: PolicyBindingModel | None = None
    ) -> PolicyResult:
        """Check if user has access to application."""
        user = user or self.request.user
        policy_engine = PolicyEngine(
            pbm or self.application, user or self.request.user, self.request
        )
        policy_engine.empty_result = AppAccessWithoutBindings.get()
        policy_engine.use_cache = False
        policy_engine.request = self.modify_policy_request(policy_engine.request)
        policy_engine.build()
        result = policy_engine.result
        log_kwargs = {}
        if pbm:
            log_kwargs["pbm"] = pbm.pk
        else:
            log_kwargs["app"] = self.application.slug
        LOGGER.debug(
            "PolicyAccessView user_has_access", user=user.username, result=result, **log_kwargs
        )
        if not result.passing:
            for message in result.messages:
                messages.error(self.request, message)
        return result


class ForcedLoginAccessView(PolicyAccessView):
    """Access view for requests that can require a new login regardless of an existing
    session, such as OAuth2 `prompt=login` and SAML `ForceAuthn`. Each request records
    its own pending login, so a login for one request cannot complete another, and
    concurrent requests cannot overwrite each other's record."""

    def get_forced_login_key(self) -> str:
        """Identify this request, so that a login for one request cannot complete another."""
        return self.request.get_full_path()

    def _forced_login_key_digest(self) -> str:
        return sha256(self.get_forced_login_key().encode()).hexdigest()

    def handle_no_permission(self) -> HttpResponse:
        # Record the current login before every authentication redirect, including the
        # initial redirect for an anonymous user in dispatch().
        login_event = get_login_event(self.request)
        response = super().handle_no_permission()
        pending = self.request.session.get(SESSION_KEY_FORCED_LOGIN, {})
        pending[self._forced_login_key_digest()] = str(login_event.pk) if login_event else None
        while len(pending) > MAX_PENDING_FORCED_LOGINS:
            pending.pop(next(iter(pending)))
        self.request.session[SESSION_KEY_FORCED_LOGIN] = pending
        return response

    def check_forced_login(self, required: bool) -> HttpResponse | None:
        """Redirect to authentication if `required` and the user hasn't logged in again for
        this request yet, otherwise return None to let the request proceed."""
        pending = self.request.session.get(SESSION_KEY_FORCED_LOGIN, {})
        digest = self._forced_login_key_digest()
        if digest not in pending:
            if required:
                # No login started for this request.
                return self.handle_no_permission()
            return None
        # This request was recorded before it was redirected to log in. The login for
        # it happened when the current login event differs from the recorded one.
        # Consume the record either way: a completed login must not satisfy later
        # requests, and a request that does not need a login should not leave a stale
        # record behind.
        recorded_login_uid = pending[digest]
        del pending[digest]
        self.request.session[SESSION_KEY_FORCED_LOGIN] = pending
        if required:
            login_event = get_login_event(self.request)
            login_uid = str(login_event.pk) if login_event else None
            if login_uid == recorded_login_uid:
                # No new login happened since the redirect.
                return self.handle_no_permission()
        return None
