"""stage view tests"""

from collections.abc import Callable
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.urls import reverse

from authentik.brands.models import Brand
from authentik.core.tests.utils import RequestFactory as AuthentikRequestFactory
from authentik.core.tests.utils import create_test_flow
from authentik.flows.models import Flow, FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_CONTINUOUS_LOGIN_HOLD, FlowPlan
from authentik.flows.stage import StageView
from authentik.flows.views.executor import FlowExecutorView
from authentik.lib.utils.reflection import all_subclasses
from authentik.stages.dummy.models import DummyStage
from authentik.stages.dummy.stage import DummyStageView


class TestViews(TestCase):
    """Generic model properties tests"""

    def setUp(self) -> None:
        self.factory = RequestFactory()
        self.exec = FlowExecutorView(request=self.factory.get("/"))
        self.authentik_factory = AuthentikRequestFactory()

    def test_challenge_stage_flow_info_uses_relative_background(self):
        """Test challenge flow info keeps background URLs app-relative."""
        flow = create_test_flow()
        stage = DummyStage.objects.create(name="dummy")
        FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        request = self.authentik_factory.get("/")

        executor = FlowExecutorView(flow=flow, request=request)
        executor.current_stage = stage

        view = DummyStageView(executor)
        view.request = request

        challenge = view._get_challenge()

        self.assertEqual(
            challenge.initial_data["flow_info"]["background"],
            "/static/dist/assets/images/flow_background.jpg",
        )

    def test_challenge_stage_flow_info_uses_brand_background(self):
        """Test challenge flow info falls back to the brand's default flow background."""
        flow = create_test_flow()
        stage = DummyStage.objects.create(name="dummy")
        FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        request = self.authentik_factory.get("/")
        request.brand = Brand(branding_default_flow_background="brand-background.png")

        executor = FlowExecutorView(flow=flow, request=request)
        executor.current_stage = stage

        view = DummyStageView(executor)
        view.request = request

        flow_info = view._get_challenge().initial_data["flow_info"]
        self.assertTrue(flow_info["background"].startswith("/files/media/"))
        self.assertIn("brand-background.png?token=", flow_info["background"])

        request.brand = Brand(
            branding_default_flow_background="https://example.com/background-%(theme)s.png"
        )
        flow_info = view._get_challenge().initial_data["flow_info"]
        self.assertEqual(flow_info["background"], "https://example.com/background-light.png")
        self.assertEqual(
            flow_info["background_themed_urls"],
            {
                "light": "https://example.com/background-light.png",
                "dark": "https://example.com/background-dark.png",
            },
        )

        # Flow's own background takes precedence over the brand's default
        flow.background = "https://example.com/flow-override.png"
        flow_info = view._get_challenge().initial_data["flow_info"]
        self.assertEqual(flow_info["background"], "https://example.com/flow-override.png")
        self.assertIsNone(flow_info["background_themed_urls"])

    def test_challenge_stage_exposes_continuous_login_hold(self):
        """Challenge flow info exposes whether authorization must retain the tab lock."""
        flow = create_test_flow()
        stage = DummyStage.objects.create(name="dummy")
        request = self.authentik_factory.get("/")
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.context[PLAN_CONTEXT_CONTINUOUS_LOGIN_HOLD] = False
        executor = FlowExecutorView(flow=flow, request=request, plan=plan)
        executor.current_stage = stage
        view = DummyStageView(executor)
        view.request = request

        challenge = view._get_challenge()

        self.assertFalse(challenge.initial_data["flow_info"]["continuous_login_hold"])

    def test_flow_interface_css_background_preserves_presigned_url_query(self):
        """Test flow CSS keeps signed URL query separators intact."""
        flow = create_test_flow()
        background_url = (
            "https://s3.ca-central-1.amazonaws.com/example/media/public/background.png"
            "?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=credential"
            "&X-Amz-Signature=signature"
        )

        with patch.object(Flow, "background_url", return_value=background_url):
            response = self.client.get(
                reverse("authentik_core:if-flow", kwargs={"flow_slug": flow.slug})
            )

        self.assertContains(
            response,
            f'--ak-global--background-image: url("{background_url}");',
            html=False,
        )

    def test_flow_sfe_css_background_preserves_presigned_url_query(self):
        """Test SFE flow CSS keeps signed URL query separators intact."""
        flow = create_test_flow()
        background_url = (
            "https://s3.ca-central-1.amazonaws.com/example/media/public/background.png"
            "?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Credential=credential"
            "&X-Amz-Signature=signature"
        )

        with patch.object(Flow, "background_url", return_value=background_url):
            response = self.client.get(
                reverse("authentik_core:if-flow", kwargs={"flow_slug": flow.slug}) + "?sfe"
            )

        self.assertContains(
            response,
            f'background-image: url("{background_url}");',
            html=False,
        )


def view_tester_factory(view_class: type[StageView]) -> Callable:
    """Test a form"""

    def tester(self: TestViews):
        model_class = view_class(self.exec)
        if not hasattr(model_class, "dispatch"):
            self.assertIsNotNone(model_class.post)
            self.assertIsNotNone(model_class.get)

    return tester


for view in all_subclasses(StageView):
    setattr(TestViews, f"test_view_{view.__name__}", view_tester_factory(view))
