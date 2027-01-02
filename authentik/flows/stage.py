"""authentik stage Base view"""

from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.contrib.messages import get_messages
from django.http import HttpRequest
from django.http.request import QueryDict
from django.http.response import HttpResponse
from django.urls import reverse
from django.views.generic.base import View
from prometheus_client import Histogram
from rest_framework.request import Request
from structlog.stdlib import BoundLogger, get_logger

from authentik.common.oauth.constants import PLAN_CONTEXT_POST_LOGOUT_REDIRECT_URI
from authentik.core.models import Application, User, UserTypes
from authentik.flows.challenge import (
    AccessDeniedChallenge,
    Challenge,
    ChallengeResponse,
    ContextualFlowInfo,
    FlowMessageSerializer,
    HttpChallengeResponse,
    RedirectChallenge,
    SessionEndChallenge,
    WithUserInfoChallenge,
)
from authentik.flows.exceptions import StageInvalidException
from authentik.flows.models import Flow, InvalidResponseAction
from authentik.flows.planner import (
    PLAN_CONTEXT_APPLICATION,
    PLAN_CONTEXT_CONTINUOUS_LOGIN_HOLD,
    PLAN_CONTEXT_PENDING_USER,
    FlowPlan,
)
from authentik.lib.avatars import DEFAULT_AVATAR, get_avatar
from authentik.lib.tracing import active_tracer
from authentik.lib.utils.reflection import class_to_path
lazy from authentik.flows.storage import FlowExecution
lazy from authentik.flows.views.executor import NEXT_ARG_NAME, FlowExecutorView

PLAN_CONTEXT_PENDING_USER_IDENTIFIER = "pending_user_identifier"
HIST_FLOWS_STAGE_TIME = Histogram(
    "authentik_flows_stage_time",
    "Duration taken by different parts of stages",
    ["stage_type", "method"],
)
LOGGER = get_logger()


def _get_pending_user(plan: FlowPlan | None, request: HttpRequest, for_display=False) -> User:
    """Either show the matched User object or show what the user entered,
    based on what the earlier stage (mostly IdentificationStage) set.
    _USER_IDENTIFIER overrides the first User, as PENDING_USER is used for
    other things besides the form display.

    If no user is pending, returns request.user"""
    if not plan:
        return request.user
    if PLAN_CONTEXT_PENDING_USER_IDENTIFIER in plan.context and for_display:
        return User(
            username=plan.context.get(PLAN_CONTEXT_PENDING_USER_IDENTIFIER),
            email="",
        )
    if PLAN_CONTEXT_PENDING_USER in plan.context:
        return plan.context[PLAN_CONTEXT_PENDING_USER]
    return request.user


def format_flow_title(plan: FlowPlan | None, flow: Flow, request: HttpRequest) -> str:
    """Allow usage of placeholder in flow title."""
    data = {
        "app": "",
        "user": "",
    }
    if plan:
        data["app"] = plan.context.get(PLAN_CONTEXT_APPLICATION, "")
        user = _get_pending_user(plan, request, for_display=True)
        # Before the user is identified this is the AnonymousUser, which has no name to show
        if not user.is_anonymous:
            data["user"] = user
    try:
        return flow.title % data

    except Exception as exc:  # noqa
        LOGGER.warning("failed to template title", exc=exc)
        return flow.title


class StageView(View):
    """Abstract Stage"""

    executor: FlowExecutorView

    request: HttpRequest = None

    logger: BoundLogger

    def __init__(self, executor: FlowExecutorView, **kwargs):
        self.executor = executor
        current_stage = getattr(self.executor, "current_stage", None)
        self.logger = get_logger().bind(
            stage=getattr(current_stage, "name", None),
            stage_view=class_to_path(type(self)),
        )
        super().__init__(**kwargs)

    def get_pending_user(self, for_display=False) -> User:
        return _get_pending_user(self.executor.plan, self.request, for_display=for_display)

    def cleanup(self):
        """Cleanup session"""


class ChallengeStageView(StageView):
    """Stage view which response with a challenge"""

    response_class = ChallengeResponse

    def get_response_instance(self, data: QueryDict) -> ChallengeResponse:
        """Return the response class type"""
        return self.response_class(None, data=data, stage=self)

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Return a challenge for the frontend to solve"""
        try:
            challenge = self._get_challenge(*args, **kwargs)
        except StageInvalidException as exc:
            self.logger.debug("Got StageInvalidException", exc=exc)
            return self.executor.stage_invalid()
        if not challenge.is_valid():
            self.logger.error(
                "f(ch): Invalid challenge",
                errors=challenge.errors,
                challenge=challenge.data,
            )
        return HttpChallengeResponse(challenge)

    def post(self, request: Request, *args, **kwargs) -> HttpResponse:
        """Handle challenge response"""
        valid = False
        try:
            challenge: ChallengeResponse = self.get_response_instance(data=request.data)
            valid = challenge.is_valid()
        except StageInvalidException as exc:
            self.logger.debug("Got StageInvalidException", exc=exc)
            return self.executor.stage_invalid()
        if not valid:
            if self.executor.current_binding.invalid_response_action in [
                InvalidResponseAction.RESTART,
                InvalidResponseAction.RESTART_WITH_CONTEXT,
            ]:
                keep_context = (
                    self.executor.current_binding.invalid_response_action
                    == InvalidResponseAction.RESTART_WITH_CONTEXT
                )
                self.logger.debug(
                    "f(ch): Invalid response, restarting flow",
                    keep_context=keep_context,
                )
                return self.executor.restart_flow(keep_context)
            with (
                active_tracer().start_span(
                    op="authentik.flow.stage.challenge_invalid",
                    name=self.__class__.__name__,
                ),
                HIST_FLOWS_STAGE_TIME.labels(
                    stage_type=self.__class__.__name__, method="challenge_invalid"
                ).time(),
            ):
                return self.challenge_invalid(challenge)
        with (
            active_tracer().start_span(
                op="authentik.flow.stage.challenge_valid",
                name=self.__class__.__name__,
            ),
            HIST_FLOWS_STAGE_TIME.labels(
                stage_type=self.__class__.__name__, method="challenge_valid"
            ).time(),
        ):
            return self.challenge_valid(challenge)

    @property
    def cancel_url(self) -> str:
        next_param = FlowExecution(self.request).query.get(NEXT_ARG_NAME)
        url = reverse("authentik_flows:cancel")
        if next_param:
            return f"{url}?{urlencode({NEXT_ARG_NAME: next_param})}"
        return url

    def _get_challenge(self, *args, **kwargs) -> Challenge:
        with (
            active_tracer().start_span(
                op="authentik.flow.stage.get_challenge",
                name=self.__class__.__name__,
            ),
            HIST_FLOWS_STAGE_TIME.labels(
                stage_type=self.__class__.__name__, method="get_challenge"
            ).time(),
        ):
            challenge = self.get_challenge(*args, **kwargs)
        with active_tracer().start_span(
            op="authentik.flow.stage._get_challenge",
            name=self.__class__.__name__,
        ):
            if not hasattr(challenge, "initial_data"):
                challenge.initial_data = {}
            if "flow_info" not in challenge.initial_data:
                messages = []
                if self.request is not None and not isinstance(challenge, RedirectChallenge):
                    messages = get_messages(self.request)
                # Flow payloads can outlive the previous signed media JWT, so
                # refreshes must mint fresh URLs instead of reusing cached ones.
                # Keep URLs app-relative (no request) while still falling back to
                # the brand's default flow background when the flow has none.
                flow = self.executor.flow
                brand = getattr(self.request, "brand", None)
                if flow.background or brand is None:
                    background = flow.background_url(use_cache=False)
                    background_themed_urls = flow.background_themed_urls(use_cache=False)
                else:
                    background = brand.branding_default_flow_background_url(use_cache=False)
                    background_themed_urls = brand.branding_default_flow_background_themed_urls(
                        use_cache=False,
                    )
                flow_info_data = {
                    "title": format_flow_title(
                        self.executor.plan, self.executor.flow, self.request
                    ),
                    "background": background,
                    "background_themed_urls": background_themed_urls,
                    "cancel_url": self.cancel_url,
                    "layout": self.executor.flow.layout,
                    "messages": FlowMessageSerializer(messages, many=True).data,
                }
                plan_context = getattr(self.executor.plan, "context", {})
                if PLAN_CONTEXT_CONTINUOUS_LOGIN_HOLD in plan_context:
                    flow_info_data["continuous_login_hold"] = plan_context[
                        PLAN_CONTEXT_CONTINUOUS_LOGIN_HOLD
                    ]
                flow_info = ContextualFlowInfo(data=flow_info_data)
                flow_info.is_valid()
                challenge.initial_data["flow_info"] = flow_info.data
            if isinstance(challenge, WithUserInfoChallenge):
                # If there's a pending user, update the `username` field
                # this field is only used by password managers.
                # If there's no user set, an error is raised later.
                if user := self.get_pending_user(for_display=True):
                    challenge.initial_data["pending_user"] = user.username
                challenge.initial_data["pending_user_avatar"] = DEFAULT_AVATAR
                if not isinstance(user, AnonymousUser):
                    challenge.initial_data["pending_user_avatar"] = get_avatar(user, self.request)
        return challenge

    def get_challenge(self, *args, **kwargs) -> Challenge:
        """Return the challenge that the client should solve"""
        raise NotImplementedError

    def challenge_valid(self, response: ChallengeResponse) -> HttpResponse:
        """Callback when the challenge has the correct format"""
        raise NotImplementedError

    def challenge_invalid(self, response: ChallengeResponse) -> HttpResponse:
        """Callback when the challenge has the incorrect format"""
        challenge_response = self._get_challenge()
        full_errors = {}
        for field, errors in response.errors.items():
            for error in errors:
                full_errors.setdefault(field, [])
                field_error = {
                    "string": str(error),
                }
                if hasattr(error, "code"):
                    field_error["code"] = error.code
                full_errors[field].append(field_error)
        challenge_response.initial_data["response_errors"] = full_errors
        if not challenge_response.is_valid():
            if settings.TEST:
                raise StageInvalidException(
                    (
                        f"Invalid challenge response: \n\t{challenge_response.errors}"
                        f"\n\nValidated data:\n\t {challenge_response.data}"
                        f"\n\nInitial data:\n\t {challenge_response.initial_data}"
                    ),
                )
            self.logger.error(
                "f(ch): invalid challenge response",
                errors=challenge_response.errors,
            )
        return HttpChallengeResponse(challenge_response)


class AccessDeniedStage(ChallengeStageView):
    """Used internally by FlowExecutor's stage_invalid()"""

    error_message: str | None

    def __init__(self, executor: FlowExecutorView, error_message: str | None = None, **kwargs):
        super().__init__(executor, **kwargs)
        self.error_message = error_message

    def get_challenge(self, *args, **kwargs) -> Challenge:
        return AccessDeniedChallenge(
            data={
                "error_message": str(self.error_message or "Unknown error"),
                "component": "ak-stage-access-denied",
            }
        )

    # This can never be reached since this challenge is created on demand and only the
    # .get() method is called
    def challenge_valid(self, response: ChallengeResponse) -> HttpResponse:  # pragma: no cover
        return self.executor.cancel()


class RedirectStage(ChallengeStageView):
    """Redirect to any URL"""

    def get_challenge(self, *args, **kwargs) -> RedirectChallenge:
        destination = getattr(
            self.executor.current_stage, "destination", reverse("authentik_core:root-redirect")
        )
        return RedirectChallenge(
            data={
                "to": destination,
            }
        )

    def challenge_valid(self, response: ChallengeResponse) -> HttpResponse:
        return HttpChallengeResponse(self.get_challenge())


class SessionEndStage(ChallengeStageView):
    """Stage inserted when a flow is used as invalidation flow. By default shows actions
    that the user is likely to take after signing out of a provider."""

    def get_challenge(self, *args, **kwargs) -> Challenge:
        # Check for OIDC post_logout_redirect_uri in context
        post_logout_redirect_uri = self.executor.plan.context.get(
            PLAN_CONTEXT_POST_LOGOUT_REDIRECT_URI
        )

        if post_logout_redirect_uri:
            self.logger.debug(
                "SessionEndStage redirecting to post_logout_redirect_uri",
                redirect_url=post_logout_redirect_uri,
            )
            return RedirectChallenge(
                data={
                    "to": post_logout_redirect_uri,
                },
            )

        if not self.request.user.is_authenticated:
            # User is logged out with no redirect URI - go to default
            return RedirectChallenge(
                data={
                    "to": reverse("authentik_core:root-redirect"),
                },
            )
        application: Application | None = self.executor.plan.context.get(PLAN_CONTEXT_APPLICATION)
        data = {
            "component": "ak-stage-session-end",
            "brand_name": self.request.brand.branding_title,
        }
        if self.get_pending_user().type == UserTypes.INTERNAL:
            data["overview_url"] = self.request.build_absolute_uri(
                reverse("authentik_core:root-redirect")
            )
        if application:
            data["application_name"] = application.name
            if launch_url := application.get_launch_url(self.get_pending_user()):
                data["application_launch_url"] = launch_url
        if self.request.brand.flow_invalidation:
            data["invalidation_flow_url"] = reverse(
                "authentik_core:if-flow",
                kwargs={
                    "flow_slug": self.request.brand.flow_invalidation.slug,
                },
            )

        return SessionEndChallenge(data=data)

    # This can never be reached since this challenge is created on demand and only the
    # .get() method is called
    def challenge_valid(self, response: ChallengeResponse) -> HttpResponse:  # pragma: no cover
        return self.executor.cancel()
