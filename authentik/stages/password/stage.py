"""authentik password stage"""

from typing import Any, cast

from django.contrib.auth import _clean_credentials  # ty: ignore[missing-module-member]
from django.contrib.auth.backends import BaseBackend
from django.contrib.auth.hashers import make_password
from django.core.exceptions import PermissionDenied
from django.db.models import Sum
from django.http import HttpRequest, HttpResponse
from django.urls import reverse
from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError
from rest_framework.fields import BooleanField, CharField
from structlog.stdlib import get_logger

from authentik.core.models import SERVICE_ACCOUNT_TYPES, User
from authentik.core.signals import login_failed
from authentik.flows.challenge import (
    Challenge,
    ChallengeResponse,
    WithUserInfoChallenge,
)
from authentik.flows.exceptions import StageInvalidException
from authentik.flows.models import Flow, Stage
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlan
from authentik.flows.stage import ChallengeStageView
from authentik.lib.tracing import active_tracer
from authentik.lib.utils.reflection import path_to_class
from authentik.policies.reputation.models import Reputation
from authentik.stages.password.lockout import (
    PasswordLockout,
    PasswordLockoutResult,
)
from authentik.stages.password.models import PasswordDevice, PasswordStage

LOGGER = get_logger()
PLAN_CONTEXT_AUTHENTICATION_BACKEND = "user_backend"
PLAN_CONTEXT_METHOD = "auth_method"
PLAN_CONTEXT_METHOD_ARGS = "auth_method_args"
PLAN_CONTEXT_INITIAL_SCORE = "goauthentik.io/stages/password/initial_score"


def authenticate(
    request: HttpRequest, backends: list[str], stage: Stage | None = None, **credentials: Any
) -> User | None:
    """If the given credentials are valid, return a User object.

    Customized version of django's authenticate, which accepts a list of backends"""
    if (
        PasswordDevice.objects.filter(
            user__username=credentials.get("username"), locked_at__isnull=False
        )
        .exclude(user__type__in=SERVICE_ACCOUNT_TYPES)
        .exists()
    ):
        # Refuse before a backend can sync passwords or change authentication state.
        # Match the inbuilt backend's hashing work without checking the real password.
        make_password(credentials.get("password"))
        backends = []
    for backend_path in backends:
        try:
            backend: BaseBackend = path_to_class(backend_path)()
        except ImportError:
            LOGGER.warning("Failed to import backend", path=backend_path)
            continue
        LOGGER.debug("Attempting authentication...", backend=backend_path)
        with active_tracer().start_span(
            op="authentik.stages.password.authenticate",
            name=backend_path,
        ):
            # authentik's configured backends return authentik `User`s
            user = cast(User | None, backend.authenticate(request, **credentials))
        if user is None:
            LOGGER.debug("Backend returned nothing, continuing", backend=backend_path)
            continue
        # Annotate the user object with the path of the backend (ad-hoc attribute, as Django does)
        user.backend = backend_path  # ty: ignore[missing-attribute]
        LOGGER.info("Successful authentication", user=user.username, backend=backend_path)
        return user

    # The credentials supplied are invalid to all backends, fire signal
    login_failed.send(
        sender=__name__,
        credentials=_clean_credentials(credentials),
        request=request,
        stage=stage,
    )


class PasswordChallenge(WithUserInfoChallenge):
    """Password challenge UI fields"""

    recovery_url = CharField(required=False)

    component = CharField(default="ak-stage-password")

    allow_show_password = BooleanField(default=False)


class PasswordChallengeResponse(ChallengeResponse):
    """Password challenge response"""

    component = CharField(default="ak-stage-password")

    password = CharField(trim_whitespace=False)

    lockout: PasswordLockoutResult | None = None

    def validate_password(self, password: str) -> str | None:
        """Validate password and authenticate user"""
        # Set by get_response_instance(), the plan exists while a stage is executing
        stage_view = cast(PasswordStageView, self.stage)
        executor = stage_view.executor
        plan = cast(FlowPlan, executor.plan)
        current_stage = cast(PasswordStage, executor.current_stage)
        if PLAN_CONTEXT_PENDING_USER not in plan.context:
            raise StageInvalidException("No pending user")
        # Get the pending user's username, which is used as
        # an Identifier by most authentication backends
        pending_user: User = plan.context[PLAN_CONTEXT_PENDING_USER]
        auth_kwargs = {
            "password": password,
            "username": pending_user.username,
        }
        try:
            with active_tracer().start_span(
                op="authentik.stages.password.authenticate",
                name="User authenticate call",
            ):
                user = authenticate(
                    stage_view.request,
                    current_stage.backends,
                    current_stage,
                    **auth_kwargs,
                )
        except PermissionDenied as exc:
            del auth_kwargs["password"]
            # User was found, but permission was denied (i.e. user is not active)
            stage_view.logger.debug("Denied access", **auth_kwargs)
            raise StageInvalidException("Denied access") from exc
        except ValidationError as exc:
            del auth_kwargs["password"]
            # User was found, authentication succeeded, but another signal raised an error
            # (most likely LDAP)
            stage_view.logger.debug("Validation error from signal", exc=exc, **auth_kwargs)
            raise StageInvalidException("Validation error") from exc
        result = PasswordLockout(current_stage, stage_view.request).apply(
            pending_user, user, plan.context
        )
        self.lockout = result
        if not result.user:
            # No user was found -> invalid credentials
            stage_view.logger.info("Invalid credentials")
            error = _("Invalid password")
            if result.last_attempt:
                error = current_stage.last_attempt_warning_message or error
            raise ValidationError(error, "invalid")
        # User instance returned from authenticate() has .backend property set
        plan.context[PLAN_CONTEXT_PENDING_USER] = result.user
        plan.context[PLAN_CONTEXT_AUTHENTICATION_BACKEND] = result.user.backend
        return password


class PasswordStageView(ChallengeStageView):
    """Authentication stage which authenticates against django's AuthBackend"""

    response_class = PasswordChallengeResponse

    def get_challenge(self) -> Challenge:
        current_stage = cast(PasswordStage, self.executor.current_stage)
        challenge = PasswordChallenge(
            data={
                "allow_show_password": current_stage.allow_show_password,
            }
        )
        brand = self.request.brand  # ty: ignore[missing-attribute]  # set by BrandMiddleware
        recovery_flow: Flow | None = brand.flow_recovery
        if recovery_flow:
            recover_url = reverse(
                "authentik_core:if-flow",
                kwargs={"flow_slug": recovery_flow.slug},
            )
            challenge.initial_data["recovery_url"] = self.request.build_absolute_uri(recover_url)
        plan = cast(FlowPlan, self.executor.plan)
        if PLAN_CONTEXT_INITIAL_SCORE not in plan.context:
            plan.context[PLAN_CONTEXT_INITIAL_SCORE] = self.get_reputation_score()
        return challenge

    def get_reputation_score(self) -> int:
        return (
            Reputation.objects.filter(identifier=self.get_pending_user().username).aggregate(
                total_score=Sum("score")
            )["total_score"]
            or 0
        )

    # response_class guarantees the narrower response type
    def challenge_invalid(  # ty: ignore[incompatible-method-override]
        self, response: PasswordChallengeResponse
    ) -> HttpResponse:
        current_stage = cast(PasswordStage, self.executor.current_stage)
        plan = cast(FlowPlan, self.executor.plan)
        error = _("Invalid password")
        if response.lockout:
            if response.lockout.lockout_reached:
                return self.executor.stage_invalid(current_stage.lockout_message or error)
            if response.lockout.last_attempt:
                error = current_stage.last_attempt_warning_message or error
        initial_score = plan.context.get(PLAN_CONTEXT_INITIAL_SCORE)
        if initial_score is None:
            initial_score = self.get_reputation_score()
            plan.context[PLAN_CONTEXT_INITIAL_SCORE] = initial_score
        new_score = self.get_reputation_score()
        if (initial_score - new_score) >= current_stage.failed_attempts_before_cancel:
            self.logger.debug("User has exceeded maximum tries")
            return self.executor.stage_invalid(error)
        return super().challenge_invalid(response)

    def challenge_valid(  # ty: ignore[incompatible-method-override]
        self, response: PasswordChallengeResponse
    ) -> HttpResponse:
        """Authenticate against django's authentication backend"""
        if PLAN_CONTEXT_PENDING_USER not in cast(FlowPlan, self.executor.plan).context:
            return self.executor.stage_invalid()
        return self.executor.stage_ok()
