"""authentik multi-stage authentication engine"""

from copy import deepcopy
from hashlib import sha256
from urllib.parse import urlencode, urlsplit, urlunsplit

import pglock
from django.conf import settings
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.cache import cache
from django.db import DatabaseError
from django.http import Http404, HttpRequest, HttpResponse, HttpResponseRedirect
from django.http.request import QueryDict
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils.decorators import method_decorator
from django.utils.translation import gettext as _
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.generic import View
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, PolymorphicProxySerializer, extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView
from structlog.stdlib import BoundLogger, get_logger

from authentik.brands.models import Brand
from authentik.common.oauth.constants import QS_LOGIN_HINT
from authentik.events.models import Event, EventAction, cleanse_dict
from authentik.flows.apps import HIST_FLOW_EXECUTION_STAGE_TIME
from authentik.flows.challenge import (
    Challenge,
    ChallengeResponse,
    FlowErrorChallenge,
    HttpChallengeResponse,
    RedirectChallenge,
    ShellChallenge,
    WithUserInfoChallenge,
)
from authentik.flows.exceptions import EmptyFlowException, FlowNonApplicableException
from authentik.flows.models import (
    ConfigurableStage,
    Flow,
    FlowDeniedAction,
    FlowDesignation,
    FlowStageBinding,
    FlowToken,
    InvalidResponseAction,
    Stage,
)
from authentik.flows.planner import (
    CACHE_PREFIX,
    PLAN_CONTEXT_CONTINUOUS_LOGIN_HOLD,
    PLAN_CONTEXT_IS_RESTORED,
    PLAN_CONTEXT_PENDING_USER,
    PLAN_CONTEXT_REDIRECT,
    FlowPlan,
    FlowPlanner,
)
from authentik.flows.stage import AccessDeniedStage, StageView
from authentik.lib.config import advisory_lock_db_alias
from authentik.lib.tracing import (
    active_tracer,
    record_exception,
)
from authentik.lib.tracing.exceptions import TracingIgnoredException, should_ignore_exception
from authentik.lib.utils.reflection import all_subclasses, class_to_path
from authentik.lib.utils.urls import is_url_absolute, redirect_with_qs
from authentik.policies.engine import PolicyEngine
from authentik.root.middleware import SessionMiddleware

LOGGER = get_logger()
# Argument used to redirect user after login
NEXT_ARG_NAME = "next"

SESSION_KEY_PLAN = "authentik/flows/plan"
SESSION_KEY_GET = "authentik/flows/get"
SESSION_KEY_POST = "authentik/flows/post"
SESSION_KEY_HISTORY = "authentik/flows/history"
QS_KEY_TOKEN = "flow_token"  # nosec
QS_QUERY = "query"

CACHE_DEDUP_PREFIX = "goauthentik.io/flows/dedup"
# Seconds a duplicate waits for the first submission to finish
DEDUP_LOCK_TIMEOUT = 30
# Seconds a stored redirect stays replayable; must exceed DEDUP_LOCK_TIMEOUT
DEDUP_CACHE_TIMEOUT = 60


def challenge_types():
    """This function returns a mapping which contains all subclasses of challenges
    subclasses of Challenge, and Challenge itself."""
    mapping = {}
    for cls in all_subclasses(Challenge):
        if cls == WithUserInfoChallenge:
            continue
        mapping[cls().fields["component"].default] = cls
    return mapping


def challenge_response_types():
    """This function returns a mapping which contains all subclasses of challenges
    subclasses of Challenge, and Challenge itself."""
    mapping = {}
    for cls in all_subclasses(ChallengeResponse):
        mapping[cls(stage=None).fields["component"].default] = cls
    return mapping


class InvalidStageError(TracingIgnoredException):
    """Error raised when a challenge from a stage is not valid"""


@method_decorator(xframe_options_sameorigin, name="dispatch")
class FlowExecutorView(APIView):
    """Flow executor, passing requests to Stage Views"""

    permission_classes = [AllowAny]

    flow: Flow = None

    plan: FlowPlan | None = None
    current_binding: FlowStageBinding | None = None
    current_stage: Stage
    current_stage_view: View
    direct_execution = False

    _logger: BoundLogger

    def setup(self, request: HttpRequest, flow_slug: str):
        super().setup(request, flow_slug=flow_slug)
        if not self.flow:
            self.flow = get_object_or_404(Flow.objects.select_related(), slug=flow_slug)
        self._logger = get_logger().bind(flow_slug=flow_slug)
        active_tracer().set_tag("authentik.flow", self.flow.slug)

    def handle_invalid_flow(self, exc: FlowNonApplicableException) -> HttpResponse:
        """When a flow is non-applicable check if user is on the correct domain"""
        if self.flow.denied_action in [
            FlowDeniedAction.CONTINUE,
            FlowDeniedAction.MESSAGE_CONTINUE,
        ]:
            # The web UI sends `next` inside `query`, which dispatch() stores in the session.
            # For a logged-out user, `next` usually leads back to this login flow, so following
            # it would loop.
            next_url = self.request.session.get(SESSION_KEY_GET, {}).get(NEXT_ARG_NAME)
            if next_url and not is_url_absolute(next_url) and self.request.user.is_authenticated:
                self._logger.debug("f(exec): Redirecting to next on fail")
                return to_stage_response(self.request, redirect(next_url))
        if self.flow.denied_action == FlowDeniedAction.CONTINUE:
            return to_stage_response(
                self.request, redirect(reverse("authentik_core:root-redirect"))
            )
        return to_stage_response(self.request, self.stage_invalid(error_message=exc.messages))

    def _check_flow_token(self, key: str) -> FlowPlan | None:
        """Check if the user is using a flow token to restore a plan"""
        token: FlowToken | None = FlowToken.objects.filter(key=key).first()
        if not token:
            return None
        plan = None
        try:
            plan = token.plan
        except (AttributeError, EOFError, ImportError, IndexError) as exc:
            LOGGER.warning("f(exec): Failed to restore token plan", exc=exc)
        finally:
            if token.revoke_on_execution:
                token.delete()
        if not isinstance(plan, FlowPlan):
            return None
        if existing_plan := self.request.session.get(SESSION_KEY_PLAN):
            plan.context.update(existing_plan.context)
        plan.context[PLAN_CONTEXT_IS_RESTORED] = token
        self._logger.debug("f(exec): restored flow plan from token", plan=plan)
        return plan

    def initialize_request(self, request, *args, **kwargs):
        # Stubbed out `initialize_request` since we call the correct method early on
        # in `dispatch`, and super().dispatch would call it again
        return self.request or request

    def dispatch(self, request: HttpRequest, flow_slug: str) -> HttpResponse:
        self.request = super().initialize_request(request)
        self.initial(self.request)

        with active_tracer().start_span(
            op="authentik.flow.executor.dispatch", name=self.flow.slug
        ) as span:
            span.set_data("authentik Flow", self.flow.slug)
            get_params = QueryDict(request.GET.get(QS_QUERY, ""))
            if QS_KEY_TOKEN in get_params:
                plan = self._check_flow_token(get_params[QS_KEY_TOKEN])
                if plan:
                    self.request.session[SESSION_KEY_PLAN] = plan
            # Early check if there's an active Plan for the current session
            if SESSION_KEY_PLAN in self.request.session:
                self.plan: FlowPlan = self.request.session[SESSION_KEY_PLAN]
                if self.plan.flow_pk != self.flow.pk.hex:
                    self._logger.warning(
                        "f(exec): Found existing plan for other flow, deleting plan",
                        other_flow=self.plan.flow_pk,
                    )
                    # Existing plan is deleted from session and instance
                    self.plan = None
                    self.cancel()
                else:
                    self._logger.debug("f(exec): Continuing existing plan")

            # Initial flow request, check if we have an upstream query string passed in
            request.session[SESSION_KEY_GET] = get_params
            # Don't check session again as we've either already loaded the plan or we need to plan
            if not self.plan:
                request.session[SESSION_KEY_HISTORY] = []
                self._logger.debug("f(exec): No active Plan found, initiating planner")
                try:
                    self.plan = self._initiate_plan()
                except FlowNonApplicableException as exc:
                    # If we're this flow is for authentication and the user is already authenticated
                    # continue to the next URL
                    if (
                        self.flow.designation == FlowDesignation.AUTHENTICATION
                        and self.request.user.is_authenticated
                    ):
                        return self._flow_done()
                    self._logger.warning("f(exec): Flow not applicable to current user", exc=exc)
                    return self.handle_invalid_flow(exc)
                except EmptyFlowException as exc:
                    self._logger.warning("f(exec): Flow is empty", exc=exc)
                    # To match behavior with loading an empty flow plan from cache,
                    # we don't show an error message here, but rather call _flow_done()
                    return self._flow_done()
            # We don't save the Plan after getting the next stage
            # as it hasn't been successfully passed yet
            try:
                # This is the first time we actually access any attribute on the selected plan
                # if the cached plan is from an older version, it might have different attributes
                # in which case we just delete the plan and invalidate everything
                next_binding = self.plan.next(self.request)
            except Exception as exc:  # noqa
                self._logger.warning(
                    "f(exec): found incompatible flow plan, invalidating run", exc=exc
                )
                keys = cache.keys(f"{CACHE_PREFIX}*")
                cache.delete_many(keys)
                return self.stage_invalid()
            if not next_binding:
                self._logger.debug("f(exec): no more stages, flow is done.")
                return self._flow_done()
            self.current_binding = next_binding
            self.current_stage = next_binding.stage
            self._logger.debug(
                "f(exec): Current stage",
                current_stage=self.current_stage,
                flow_slug=self.flow.slug,
            )
            try:
                stage_cls = self.current_stage.view
            except NotImplementedError as exc:
                self._logger.debug("Error getting stage type", exc=exc)
                return self.stage_invalid()
            self.current_stage_view = stage_cls(self)
            self.current_stage_view.args = self.args
            self.current_stage_view.kwargs = self.kwargs
            self.current_stage_view.request = request
            try:
                return super().dispatch(request)
            except InvalidStageError as exc:
                return self.stage_invalid(str(exc))

    def handle_exception(self, exc: Exception) -> HttpResponse:
        """Handle exception in stage execution"""
        if settings.DEBUG or settings.TEST:
            raise exc
        self._logger.warning(exc)
        if not should_ignore_exception(exc):
            record_exception(exc)
            Event.new(
                action=EventAction.SYSTEM_EXCEPTION,
                message="System exception during flow execution.",
            ).with_exception(exc).from_http(self.request)
        challenge = FlowErrorChallenge(self.request, exc)
        challenge.is_valid(raise_exception=True)
        return to_stage_response(self.request, HttpChallengeResponse(challenge))

    @extend_schema(
        responses={
            200: PolymorphicProxySerializer(
                component_name="ChallengeTypes",
                serializers=challenge_types,
                resource_type_field_name="component",
            ),
        },
        request=OpenApiTypes.NONE,
        parameters=[
            OpenApiParameter(
                name="query",
                location=OpenApiParameter.QUERY,
                required=True,
                description="Querystring as received",
                type=OpenApiTypes.STR,
            )
        ],
        operation_id="flows_executor_get",
    )
    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Get the next pending challenge from the currently active flow."""
        class_path = class_to_path(self.current_stage_view.__class__)
        self._logger.debug(
            "f(exec): Passing GET",
            view_class=class_path,
            stage=self.current_stage,
        )
        try:
            with (
                active_tracer().start_span(
                    op="authentik.flow.executor.stage",
                    name=class_path,
                ) as span,
                HIST_FLOW_EXECUTION_STAGE_TIME.labels(
                    method=request.method.upper(),
                    stage_type=class_path,
                ).time(),
            ):
                span.set_data("Method", request.method.upper())
                span.set_data("authentik Stage", self.current_stage_view)
                span.set_data("authentik Flow", self.flow.slug)
                stage_response = self.current_stage_view.dispatch(request)
                return to_stage_response(request, stage_response)
        except Exception as exc:  # noqa
            return self.handle_exception(exc)

    @extend_schema(
        responses={
            200: PolymorphicProxySerializer(
                component_name="ChallengeTypes",
                serializers=challenge_types,
                resource_type_field_name="component",
            ),
        },
        request=PolymorphicProxySerializer(
            component_name="FlowChallengeResponse",
            serializers=challenge_response_types,
            resource_type_field_name="component",
        ),
        parameters=[
            OpenApiParameter(
                name="query",
                location=OpenApiParameter.QUERY,
                required=True,
                description="Querystring as received",
                type=OpenApiTypes.STR,
            )
        ],
        operation_id="flows_executor_solve",
    )
    def post(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Solve the previously retrieved challenge and advanced to the next stage."""
        # Some clients (Apple CFNetwork: iOS Safari, PWAs, ASWebAuthenticationSession)
        # send the same request twice, concurrently. Processing both submissions
        # consumes one-time credentials (e.g. TOTP) twice: the duplicate fails as a
        # replay, emits a spurious login_failed event and can lock the user out of
        # the current TOTP step. Identical (session, stage binding, path, body)
        # submissions are serialized on an advisory lock; a duplicate replays the
        # first submission's redirect instead of being processed again.
        # Every deduplication path fails open to processing the request normally.
        dedup_key = self._dedup_key(request)
        if not dedup_key:
            return self._solve_challenge(request, *args, **kwargs)
        try:
            with pglock.advisory(
                lock_id=dedup_key,
                timeout=DEDUP_LOCK_TIMEOUT,
                side_effect=pglock.Return,
                using=advisory_lock_db_alias(),
            ) as lock_acquired:
                if not lock_acquired:
                    self._logger.warning("f(exec): duplicate lock timed out, processing")
                    return self._solve_challenge(request, *args, **kwargs)
                stored = cache.get(dedup_key)
                if stored is not None:
                    self._logger.info("f(exec): replaying response to duplicate")
                    # The first submission's session state is authoritative; discard
                    # this request's session writes so they cannot overwrite it
                    request.session.modified = False
                    return self._dedup_restore_response(stored)
                response = self._solve_challenge(request, *args, **kwargs)
                self._dedup_store_response(request, dedup_key, response)
                return response
        except DatabaseError as exc:
            self._logger.warning("f(exec): dedup lock failed, processing normally", exc=exc)
            return self._solve_challenge(request, *args, **kwargs)

    def _dedup_key(self, request: HttpRequest) -> str | None:
        """Key identifying an exact duplicate of this submission (same session, stage
        binding, path and body), or None when the request cannot be deduplicated.
        Scoping to the stage binding keeps identical bodies submitted to consecutive
        stages distinct."""
        session_key = request.session.session_key
        if not session_key or not self.current_binding:
            return None
        digest = sha256()
        for part in (
            session_key.encode(),
            str(self.current_binding.pk).encode(),
            request.get_full_path().encode(),
            request.body,
        ):
            digest.update(part)
            digest.update(b"\x00")
        return f"{CACHE_DEDUP_PREFIX}/{digest.hexdigest()}"

    def _dedup_store_response(
        self, request: HttpRequest, dedup_key: str, response: HttpResponse
    ) -> None:
        """Store a redirect for replay to duplicates of this submission. Only redirects
        are stored, so challenge bodies never land in the cache. The session cookie is
        set here instead of by the session middleware, so a rotated session key (e.g.
        after login) also reaches a client that receives the replay."""
        if not isinstance(response, HttpResponseRedirect):
            return
        if request.session.modified:
            # Persist now; a replayed redirect can be followed before the session
            # middleware saves this request's session
            request.session.save()
        session_cookie = HttpResponse()
        max_age = (
            None
            if request.session.get_expire_at_browser_close()
            else request.session.get_expiry_age()
        )
        secure = SessionMiddleware.is_secure(request)
        session_cookie.set_cookie(
            settings.SESSION_COOKIE_NAME,
            SessionMiddleware.encode_session(request.session.session_key, request.user),
            max_age=max_age,
            domain=settings.SESSION_COOKIE_DOMAIN,
            path=settings.SESSION_COOKIE_PATH,
            secure=secure,
            httponly=settings.SESSION_COOKIE_HTTPONLY or None,
            samesite="None" if secure else "Lax",
        )
        cookies = session_cookie.cookies
        cookies.update(response.cookies)
        cache.set(
            dedup_key,
            {"status": response.status_code, "location": response["Location"], "cookies": cookies},
            timeout=DEDUP_CACHE_TIMEOUT,
        )

    @staticmethod
    def _dedup_restore_response(stored: dict) -> HttpResponse:
        """Rebuild a redirect stored by _dedup_store_response"""
        response = HttpResponse(status=stored["status"])
        response["Location"] = stored["location"]
        response.cookies.update(stored["cookies"])
        return response

    def _solve_challenge(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Pass the submission to the current stage view"""
        class_path = class_to_path(self.current_stage_view.__class__)
        self._logger.debug(
            "f(exec): Passing POST",
            view_class=class_path,
            stage=self.current_stage,
        )
        try:
            with (
                active_tracer().start_span(
                    op="authentik.flow.executor.stage",
                    name=class_path,
                ) as span,
                HIST_FLOW_EXECUTION_STAGE_TIME.labels(
                    method=request.method.upper(),
                    stage_type=class_path,
                ).time(),
            ):
                span.set_data("Method", request.method.upper())
                span.set_data("authentik Stage", self.current_stage_view)
                span.set_data("authentik Flow", self.flow.slug)
                stage_response = self.current_stage_view.dispatch(request)
                return to_stage_response(request, stage_response)
        except Exception as exc:  # noqa
            return self.handle_exception(exc)

    def _initiate_plan(self) -> FlowPlan:
        planner = FlowPlanner(self.flow)
        plan = planner.plan(self.request)
        self.request.session[SESSION_KEY_PLAN] = plan
        try:
            # Call the has_stages getter to check that
            # there are no issues with the class we might've gotten
            # from the cache. If there are errors, just delete all cached flows
            _ = plan.has_stages
        except Exception:  # noqa
            keys = cache.keys(f"{CACHE_PREFIX}*")
            cache.delete_many(keys)
            return self._initiate_plan()
        return plan

    def restart_flow(self, keep_context=False) -> HttpResponse:
        """Restart the currently active flow, optionally keeping the current context"""
        planner = FlowPlanner(self.flow)
        planner.use_cache = False
        default_context = None
        if keep_context:
            default_context = self.plan.context
        try:
            plan = planner.plan(self.request, default_context)
        except FlowNonApplicableException as exc:
            self._logger.warning("f(exec): Flow restart not applicable to current user", exc=exc)
            return self.handle_invalid_flow(exc)
        self.request.session[SESSION_KEY_PLAN] = plan
        kwargs = self.kwargs
        kwargs.update({"flow_slug": self.flow.slug})
        return redirect_with_qs("authentik_api:flow-executor", self.request.GET, **kwargs)

    def _flow_done(self) -> HttpResponse:
        """User Successfully passed all stages"""
        # Since this is wrapped by the ExecutorShell, the next argument is saved in the session
        # extract the next param before cancel as that cleans it
        continuous_login_hold = None
        if self.plan:
            continuous_login_hold = self.plan.context.get(PLAN_CONTEXT_CONTINUOUS_LOGIN_HOLD)
        if self.plan and PLAN_CONTEXT_REDIRECT in self.plan.context:
            # The context `redirect` variable can only be set by
            # an expression policy or authentik itself, so we don't
            # check if its an absolute URL or a relative one
            self.cancel()
            return to_stage_response(
                self.request,
                redirect(self.plan.context.get(PLAN_CONTEXT_REDIRECT)),
                final_redirect=True,
                continuous_login_hold=continuous_login_hold,
            )
        next_param = self.request.session.get(SESSION_KEY_GET, {}).get(
            NEXT_ARG_NAME, "authentik_core:root-redirect"
        )
        self.cancel()
        if next_param and not is_url_absolute(next_param):
            return to_stage_response(
                self.request,
                redirect_with_qs(next_param),
                final_redirect=True,
                continuous_login_hold=continuous_login_hold,
            )
        return to_stage_response(
            self.request, self.stage_invalid(error_message=_("Invalid next URL"))
        )

    def stage_ok(self) -> HttpResponse:
        """Callback called by stages upon successful completion.
        Persists updated plan and context to session."""
        self._logger.debug(
            "f(exec): Stage ok",
            stage_class=class_to_path(self.current_stage_view.__class__),
        )
        if isinstance(self.current_stage_view, StageView):
            self.current_stage_view.cleanup()
        if self.direct_execution:
            # The stage's own response is returned directly. The plan was never stored in the
            # session, and the session may hold the plan of a flow running in another tab.
            self.plan.pop()
            return HttpResponse()
        if self.flow.inspector_accessible(self.request):
            self.request.session.get(SESSION_KEY_HISTORY, []).append(deepcopy(self.plan))
        self.plan.pop()
        self.request.session[SESSION_KEY_PLAN] = self.plan
        if self.plan.bindings:
            self._logger.debug(
                "f(exec): Continuing with next stage",
                remaining=len(self.plan.bindings),
            )
            kwargs = self.kwargs
            kwargs.update({"flow_slug": self.flow.slug})
            return redirect_with_qs("authentik_api:flow-executor", self.request.GET, **kwargs)
        # User passed all stages
        self._logger.debug(
            "f(exec): User passed all stages",
            context=cleanse_dict(self.plan.context),
        )
        return self._flow_done()

    def stage_invalid(self, error_message: str | None = None) -> HttpResponse:
        """Callback used stage when data is correct but a policy denies access
        or the user account is disabled.

        Optionally, an exception can be passed, which will be shown if the current user
        is a superuser."""
        self._logger.debug("f(exec): Stage invalid")
        if self.current_binding and self.current_binding.invalid_response_action in [
            InvalidResponseAction.RESTART,
            InvalidResponseAction.RESTART_WITH_CONTEXT,
        ]:
            keep_context = (
                self.current_binding.invalid_response_action
                == InvalidResponseAction.RESTART_WITH_CONTEXT
            )
            self._logger.debug(
                "f(exec): Invalid response, restarting flow",
                keep_context=keep_context,
            )
            return self.restart_flow(keep_context)
        challenge_view = AccessDeniedStage(self, error_message)
        challenge_view.request = self.request
        # Render the challenge first, because cancel() clears the stored query that its
        # cancel URL reads `next` from
        response = challenge_view.get(self.request)
        self.cancel()
        return to_stage_response(self.request, response)

    def cancel(self):
        """Cancel current flow execution"""
        if self.direct_execution:
            # Direct execution keeps its plan local to the request, so there is no session
            # state to clean up, and the session may belong to a flow running in another tab.
            return
        keys_to_delete = [
            SESSION_KEY_PLAN,
            SESSION_KEY_GET,
            # We might need the initial POST payloads for later requests
            # SESSION_KEY_POST,
            # We don't delete the history on purpose, as a user might
            # still be inspecting it.
            # It's only deleted on a fresh executions
            # SESSION_KEY_HISTORY,
        ]
        self._logger.debug("f(exec): cleaning up")
        for key in keys_to_delete:
            if key in self.request.session:
                del self.request.session[key]


class CancelView(View):
    """View which cancels the currently active plan"""

    def clean_next_url(self, url: str) -> str:
        """Remove any user identifiers from the URL to prevent loops"""
        qs_to_remove = [QS_LOGIN_HINT]
        parts = urlsplit(url)
        if not any(x in parts.query for x in qs_to_remove):
            return url
        query = QueryDict(parts.query, mutable=True)
        for qs in qs_to_remove:
            query.pop(qs, None)
        return urlunsplit(parts._replace(query=urlencode(sorted(query.items()), doseq=True)))

    def get(self, request: HttpRequest) -> HttpResponse:
        """View which canels the currently active plan"""
        if SESSION_KEY_PLAN in request.session:
            del request.session[SESSION_KEY_PLAN]
            LOGGER.debug("Canceled current plan")
        next_url = self.request.GET.get(NEXT_ARG_NAME)
        if next_url and not is_url_absolute(next_url):
            # Ensure that we get rid of any user identifiers from the URL
            return redirect(self.clean_next_url(next_url))
        return redirect("authentik_flows:default-invalidation")


class ToDefaultFlow(View):
    """Redirect to default flow matching by designation"""

    designation: FlowDesignation | None = None

    @staticmethod
    def flow_by_policy(request: HttpRequest, **flow_filter) -> Flow | None:
        """Get a Flow by `**flow_filter` and check if the request from `request` can access it."""
        flows = Flow.objects.filter(**flow_filter).order_by("slug")
        for flow in flows:
            engine = PolicyEngine(flow, request.user, request)
            engine.build()
            result = engine.result
            if result.passing:
                LOGGER.debug("flow_by_policy: flow passing", flow=flow)
                return flow
            LOGGER.warning("flow_by_policy: flow not passing", flow=flow, messages=result.messages)
        LOGGER.debug("flow_by_policy: no flow found", filters=flow_filter)
        return None

    @staticmethod
    def get_flow(request: HttpRequest, designation: FlowDesignation) -> Flow:
        """Get a flow for the selected designation"""
        brand: Brand = request.brand
        flow = None
        # First, attempt to get default flow from brand
        if designation == FlowDesignation.AUTHENTICATION:
            flow = brand.flow_authentication
        elif designation == FlowDesignation.INVALIDATION:
            flow = brand.flow_invalidation
        if flow:
            return flow
        # If no flow was set, get the first based on slug and policy
        flow = ToDefaultFlow.flow_by_policy(request, designation=designation)
        if flow:
            return flow
        # If we still don't have a flow, 404
        raise Http404

    def dispatch(self, request: HttpRequest) -> HttpResponse:
        flow = ToDefaultFlow.get_flow(request, self.designation)
        # If user already has a pending plan, clear it so we don't have to later.
        if SESSION_KEY_PLAN in self.request.session:
            plan: FlowPlan = self.request.session[SESSION_KEY_PLAN]
            if plan.flow_pk != flow.pk.hex:
                LOGGER.warning(
                    "f(def): Found existing plan for other flow, deleting plan",
                    flow_slug=flow.slug,
                )
                del self.request.session[SESSION_KEY_PLAN]
        return redirect_with_qs("authentik_core:if-flow", request.GET, flow_slug=flow.slug)


def to_stage_response(
    request: HttpRequest,
    source: HttpResponse,
    final_redirect: bool = False,
    continuous_login_hold: bool | None = None,
) -> HttpResponse:
    """Convert normal HttpResponse into JSON Response"""
    if (
        isinstance(source, HttpResponseRedirect)
        or source.status_code == HttpResponseRedirect.status_code
    ):
        redirect_url = source["Location"]
        # Redirects to the same URL usually indicate an Error within a form
        if request.get_full_path() == redirect_url:
            return source
        LOGGER.debug(
            "converting to redirect challenge",
            to=str(redirect_url),
            current=request.path,
        )
        challenge_data = {
            "to": str(redirect_url),
            "final_redirect": final_redirect,
        }
        if continuous_login_hold is not None:
            challenge_data["continuous_login_hold"] = continuous_login_hold
        return HttpChallengeResponse(RedirectChallenge(challenge_data))
    if isinstance(source, TemplateResponse):
        return HttpChallengeResponse(
            ShellChallenge(
                {
                    "body": source.render().content.decode("utf-8"),
                }
            )
        )
    # Check for actual HttpResponse (without isinstance as we don't want to check inheritance)
    if source.__class__ == HttpResponse:
        return HttpChallengeResponse(
            ShellChallenge(
                {
                    "body": source.content.decode("utf-8"),
                }
            )
        )
    return source


class ConfigureFlowInitView(LoginRequiredMixin, View):
    """Initiate planner for selected change flow and redirect to flow executor,
    or raise Http404 if no configure_flow has been set."""

    def get(self, request: HttpRequest, stage_uuid: str) -> HttpResponse:
        """Initiate planner for selected change flow and redirect to flow executor,
        or raise Http404 if no configure_flow has been set."""
        try:
            stage: Stage = Stage.objects.get_subclass(pk=stage_uuid)
        except Stage.DoesNotExist as exc:
            raise Http404 from exc
        if not isinstance(stage, ConfigurableStage):
            LOGGER.debug("Stage does not inherit ConfigurableStage", stage=stage)
            raise Http404
        if not stage.configure_flow:
            LOGGER.debug("Stage has no configure_flow set", stage=stage)
            raise Http404

        try:
            plan = FlowPlanner(stage.configure_flow).plan(
                request, {PLAN_CONTEXT_PENDING_USER: request.user}
            )
        except FlowNonApplicableException:
            LOGGER.warning("Flow not applicable to user")
            raise Http404 from None
        return plan.to_redirect(request, stage.configure_flow)
