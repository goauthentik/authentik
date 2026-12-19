"""delete tests"""

from unittest.mock import patch

from django.urls import reverse

from authentik.core.models import User
from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.flows.markers import StageMarker
from authentik.flows.models import FlowDesignation, FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlan
from authentik.flows.tests import APIFlowTestCase
from authentik.flows.tests.test_executor import TO_STAGE_RESPONSE_MOCK
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.stages.user_delete.models import UserDeleteStage
from authentik.stages.user_delete.stage import PLAN_CONTEXT_USER_DELETE_SKIP_CONFIRMATION


class TestUserDeleteStage(APIFlowTestCase):
    """Delete tests"""

    def setUp(self):
        super().setUp()
        self.user = create_test_admin_user()

        self.flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        self.stage = UserDeleteStage.objects.create(name="delete")
        self.binding = FlowStageBinding.objects.create(target=self.flow, stage=self.stage, order=2)

    @patch(
        "authentik.flows.views.executor.to_stage_response",
        TO_STAGE_RESPONSE_MOCK,
    )
    def test_no_user(self):
        """Test without user set"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertStageResponse(response, self.flow, component="ak-stage-access-denied")

    def test_user_delete_get(self):
        """Test that loading the flow shows the prompt and leaves the user in place"""
        self.client.force_login(self.user)
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertTrue(User.objects.filter(username=self.user.username).exists())
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-consent",
            header_text=f"The account {self.user.username} will be deleted. This can't be undone.",
        )

    def test_user_delete_post(self):
        """Test deleting the pending user after confirming"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        challenge = self.assertStageResponse(self.client.get(url), component="ak-stage-consent")
        response = self.client.post(
            url, {"component": "ak-stage-consent", "token": challenge["token"]}
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

        self.assertFalse(User.objects.filter(username=self.user.username).exists())

    def test_user_delete_post_logged_in(self):
        """Test deleting the logged-in user"""
        self.client.force_login(self.user)
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        challenge = self.assertStageResponse(self.client.get(url), component="ak-stage-consent")
        response = self.client.post(url, {"token": challenge["token"]})
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

        self.assertFalse(User.objects.filter(username=self.user.username).exists())

    def test_user_delete_skip_confirmation(self):
        """Test that the user is deleted right away when the flow skips the confirmation"""
        self.client.force_login(self.user)
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_USER_DELETE_SKIP_CONFIRMATION] = True
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertFalse(User.objects.filter(username=self.user.username).exists())
