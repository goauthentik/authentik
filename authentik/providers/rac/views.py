"""RAC Views"""

from typing import Any

from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils.timezone import now
from django.utils.translation import gettext as _

from authentik.core.models import Application
from authentik.core.views.interface import InterfaceView
from authentik.endpoints.models import Device
from authentik.events.models import Event, EventAction
from authentik.flows.challenge import RedirectChallenge
from authentik.flows.exceptions import FlowNonApplicableException
from authentik.flows.models import in_memory_stage
from authentik.flows.planner import PLAN_CONTEXT_APPLICATION, FlowPlanner
from authentik.flows.stage import RedirectStage
from authentik.lib.utils.time import timedelta_from_string
from authentik.lib.views import bad_request_message
from authentik.policies.engine import PolicyEngine
from authentik.policies.views import PolicyAccessView
from authentik.providers.rac.models import ConnectionToken, RACProvider, available_protocols
from authentik.stages.prompt.stage import PLAN_CONTEXT_PROMPT

PLAN_CONNECTION_SETTINGS = "connection_settings"
# The connection this flow authorized, so that re-requesting the challenge doesn't
# authorize a second one
PLAN_CONTEXT_CONNECTION_TOKEN = "connection_token"  # nosec
# The device that is being connected to. Distinct from `PLAN_CONTEXT_DEVICE`, which
# holds the device a user is authenticating from.
PLAN_CONTEXT_RAC_DEVICE = "rac_device"


class RACStartView(PolicyAccessView):
    """Start a RAC connection by checking access and creating a connection token"""

    device: Device
    protocol: str

    def resolve_provider_application(self):
        self.application = get_object_or_404(Application, slug=self.kwargs["app"])
        self.provider = RACProvider.objects.get(application=self.application)
        # The device must be accessible through this application's provider; the
        # policies bound to the device itself are validated in the RACFinalStage below
        self.device = get_object_or_404(self.provider.devices(), pk=self.kwargs["device"])
        # ...and it must be reachable with the requested protocol
        self.protocol = self.kwargs["protocol"]
        if self.protocol not in available_protocols(self.device):
            raise Http404

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:
        """Start flow planner for RAC provider"""
        authorization_flow = self.provider.authorization_flow
        if not authorization_flow:
            return bad_request_message(
                request, _("This provider has no authorization flow configured.")
            )
        planner = FlowPlanner(authorization_flow)
        planner.allow_empty_flows = True
        try:
            plan = planner.plan(
                self.request,
                {
                    PLAN_CONTEXT_APPLICATION: self.application,
                    # so that policies and stages in the authorization flow can
                    # check the device that is being connected to
                    PLAN_CONTEXT_RAC_DEVICE: self.device,
                },
            )
        except FlowNonApplicableException:
            raise Http404 from None
        plan.append_stage(
            in_memory_stage(
                RACFinalStage,
                application=self.application,
                device=self.device,
                protocol=self.protocol,
                provider=self.provider,
            )
        )
        return plan.to_redirect(request, authorization_flow)


class RACInterface(InterfaceView):
    """Start RAC connection"""

    template_name = "if/rac.html"
    token: ConnectionToken

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        # Early sanity check to ensure token still exists
        token = ConnectionToken.objects.filter(
            token=self.kwargs["token"],
            session__session__session_key=request.session.session_key,
        ).first()
        if not token:
            return redirect("authentik_core:if-user")
        self.token = token
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs: Any) -> dict[str, Any]:
        kwargs["token"] = self.token
        return super().get_context_data(**kwargs)


class RACFinalStage(RedirectStage):
    """RAC Connection final stage, set the connection token in the stage"""

    device: Device
    protocol: str
    provider: RACProvider
    application: Application

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        self.device = self.executor.current_stage.device
        self.protocol = self.executor.current_stage.protocol
        self.provider = self.executor.current_stage.provider
        self.application = self.executor.current_stage.application
        # Check policies bound to the device directly, which includes both device
        # compliance policies and the bindings of users and groups to the device
        engine = PolicyEngine(self.device, self.request.user, self.request)
        engine.use_cache = False
        engine.build()
        passing = engine.result
        if not passing.passing:
            return self.executor.stage_invalid(", ".join(passing.messages))
        # Check if we're already at the maximum connection limit
        all_tokens = ConnectionToken.objects.filter(
            device=self.device,
            provider=self.provider,
        )
        if self.provider.maximum_connections > -1:
            if all_tokens.count() >= self.provider.maximum_connections:
                msg = [_("Maximum connection limit reached.")]
                # Check if any other tokens exist for the current user, and inform them
                # they are already connected
                if all_tokens.filter(session__user=self.request.user).exists():
                    msg.append(_("(You are already connected in another tab/window)"))
                return self.executor.stage_invalid(" ".join(msg))
        return super().dispatch(request, *args, **kwargs)

    def get_challenge(self, *args, **kwargs) -> RedirectChallenge:
        token = self.executor.plan.context.get(PLAN_CONTEXT_CONNECTION_TOKEN)
        if not token:
            token = self.authorize_connection()
            self.executor.plan.context[PLAN_CONTEXT_CONNECTION_TOKEN] = token
        self.executor.current_stage.destination = self.request.build_absolute_uri(
            reverse("authentik_providers_rac:if-rac", kwargs={"token": str(token.token)})
        )
        return super().get_challenge(*args, **kwargs)

    def authorize_connection(self) -> ConnectionToken:
        """Authorize a single connection to the device"""
        settings = self.executor.plan.context.get(PLAN_CONNECTION_SETTINGS)
        if not settings:
            settings = self.executor.plan.context.get(PLAN_CONTEXT_PROMPT, {}).get(
                PLAN_CONNECTION_SETTINGS
            )
        token = ConnectionToken.objects.create(
            provider=self.provider,
            device=self.device,
            protocol=self.protocol,
            settings=settings or {},
            session=self.request.session["authenticatedsession"],
            expires=now() + timedelta_from_string(self.provider.connection_expiry),
            expiring=True,
        )
        Event.new(
            EventAction.AUTHORIZE_APPLICATION,
            authorized_application=self.application,
            flow=self.executor.plan.flow_pk,
            device=self.device.name,
            protocol=self.protocol,
        ).from_http(self.request)
        return token
