"""Device flow finish stage"""

from typing import Any, cast

from django.http import HttpResponse
from rest_framework.fields import CharField

from authentik.core.models import User
from authentik.events.models import Event, EventAction
from authentik.flows.challenge import Challenge, ChallengeResponse
from authentik.flows.planner import PLAN_CONTEXT_APPLICATION, FlowPlan
from authentik.flows.stage import ChallengeStageView
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.providers.oauth2.models import DeviceToken

PLAN_CONTEXT_DEVICE = "goauthentik.io/providers/oauth2/device"


class OAuthDeviceCodeFinishChallenge(Challenge):
    """Final challenge after user enters their code"""

    component = CharField(default="ak-provider-oauth2-device-code-finish")


class OAuthDeviceCodeFinishChallengeResponse(ChallengeResponse):
    """Response that device has been authenticated and tab can be closed"""

    component = CharField(default="ak-provider-oauth2-device-code-finish")


class OAuthDeviceCodeFinishStage(ChallengeStageView):
    """Stage to finish the OAuth device code flow"""

    response_class = OAuthDeviceCodeFinishChallengeResponse

    def get_challenge(self, *args: Any, **kwargs: Any) -> Challenge:
        plan: FlowPlan = self.request.session[SESSION_KEY_PLAN]
        token: DeviceToken = plan.context[PLAN_CONTEXT_DEVICE]
        # As we're required to be authenticated by now, we can rely on
        # request.user
        token.user = cast(User, self.request.user)
        token.session = self.request.session.get("authenticatedsession")
        token.save()
        # Log Application Authorization
        Event.new(
            EventAction.AUTHORIZE_APPLICATION,
            authorized_application=plan.context[PLAN_CONTEXT_APPLICATION],
            flow=plan.flow_pk,
            scopes=" ".join(token.scope),
        ).from_http(self.request)
        return OAuthDeviceCodeFinishChallenge(
            data={
                "component": "ak-provider-oauth2-device-code-finish",
            }
        )

    def challenge_valid(self, response: ChallengeResponse) -> HttpResponse:
        return self.executor.stage_ok()
