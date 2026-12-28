"""logout tests"""

from urllib.parse import urlencode

from django.http import QueryDict
from django.urls import reverse

from authentik.core.models import AuthenticatedSession, Session
from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.flows.markers import StageMarker
from authentik.flows.models import FlowDesignation, FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlan
from authentik.flows.tests import APIFlowTestCase
from authentik.stages.password import BACKEND_INBUILT
from authentik.stages.password.stage import PLAN_CONTEXT_AUTHENTICATION_BACKEND
from authentik.stages.user_logout.models import UserLogoutStage


class TestUserLogoutStage(APIFlowTestCase):
    """Logout tests"""

    def setUp(self):
        super().setUp()
        self.user = create_test_admin_user()

        self.flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        self.stage = UserLogoutStage.objects.create(name="logout")
        self.binding = FlowStageBinding.objects.create(target=self.flow, stage=self.stage, order=2)

    def test_valid_get(self):
        """Test with a valid pending user and backend"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_AUTHENTICATION_BACKEND] = BACKEND_INBUILT
        self.set_flow_plan(plan)

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_valid_post(self):
        """Test with a valid pending user and backend"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_AUTHENTICATION_BACKEND] = BACKEND_INBUILT
        self.set_flow_plan(plan)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_logout_destroys_server_side_session(self):
        """Security regression (CWE-613): logout must delete the server-side
        AuthenticatedSession/Session rows, not just clear the cookie, so a
        captured cookie cannot be replayed."""
        # Establish a real authenticated session bound to the client's cookie.
        self.client.force_login(self.user)
        session_key = self.client.session.session_key
        self.assertIsNotNone(session_key)
        self.assertTrue(
            AuthenticatedSession.objects.filter(
                session__session_key=session_key, user=self.user
            ).exists()
        )
        self.assertTrue(Session.objects.filter(session_key=session_key).exists())

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_AUTHENTICATION_BACKEND] = BACKEND_INBUILT
        self.set_flow_plan(plan)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

        # Server-side rows gone -> a captured cookie can't be replayed.
        self.assertFalse(
            AuthenticatedSession.objects.filter(session__session_key=session_key).exists()
        )
        self.assertFalse(Session.objects.filter(session_key=session_key).exists())

    def test_logout_drops_flow_state(self):
        """Logging out must not carry the saved POST body and query parameters over
        to the new session, otherwise a later SAML request uses the old POST body"""
        self.client.force_login(self.user)
        execution = self.get_flow_execution()
        execution.post = QueryDict("SAMLRequest=foo")
        execution.replace(
            FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        )
        execution.request.session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={"query": urlencode({"next": "/foo"})},
        )

        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        execution = self.get_flow_execution()
        self.assertIsNone(execution.plan)
        self.assertIsNone(execution.post)
        self.assertEqual(execution.query, QueryDict())
