"""flow planner tests"""

from pickle import dumps, loads  # nosec
from unittest.mock import MagicMock, Mock, PropertyMock, patch

from django.core.cache import cache
from django.http import HttpRequest, HttpResponseBadRequest, QueryDict
from django.shortcuts import redirect
from django.test import TestCase
from django.urls import reverse

from authentik.blueprints.tests import reconcile_app
from authentik.core.models import User
from authentik.core.tests.utils import (
    RequestFactory,
    create_test_admin_user,
    create_test_flow,
    dummy_get_response,
)
from authentik.flows.exceptions import EmptyFlowException, FlowNonApplicableException
from authentik.flows.markers import ReevaluateMarker, StageMarker
from authentik.flows.models import (
    FlowAuthenticationRequirement,
    FlowDesignation,
    FlowStageBinding,
    in_memory_stage,
)
from authentik.flows.planner import (
    PLAN_CONTEXT_IS_REAUTHENTICATION,
    PLAN_CONTEXT_IS_REDIRECTED,
    PLAN_CONTEXT_IS_RESTORED,
    PLAN_CONTEXT_OUTPOST,
    PLAN_CONTEXT_PENDING_USER,
    FlowPlan,
    FlowPlanner,
    cache_key,
)
from authentik.flows.stage import StageView
from authentik.flows.views.executor import SESSION_KEY_GET, SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.outposts.apps import MANAGED_OUTPOST
from authentik.outposts.models import Outpost
from authentik.policies.dummy.models import DummyPolicy
from authentik.policies.models import PolicyBinding
from authentik.policies.types import PolicyResult
from authentik.root.middleware import ClientIPMiddleware
from authentik.stages.dummy.models import DummyStage

POLICY_RETURN_FALSE = PropertyMock(return_value=PolicyResult(False))
CACHE_MOCK = Mock(wraps=cache)

POLICY_RETURN_TRUE = MagicMock(return_value=PolicyResult(True))


class TestFlowPlanner(TestCase):
    """Test planner logic"""

    def setUp(self):
        self.request_factory = RequestFactory()

    def test_empty_plan(self):
        """Test that empty plan raises exception"""
        flow = create_test_flow()
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )

        with self.assertRaises(EmptyFlowException):
            planner = FlowPlanner(flow)
            planner.plan(request)

    def test_authentication(self):
        """Test flow authentication"""
        flow = create_test_flow()
        flow.authentication = FlowAuthenticationRequirement.NONE
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True
        planner.plan(request)

        with self.assertRaises(FlowNonApplicableException):
            flow.authentication = FlowAuthenticationRequirement.REQUIRE_AUTHENTICATED
            FlowPlanner(flow).plan(request)
        with self.assertRaises(FlowNonApplicableException):
            flow.authentication = FlowAuthenticationRequirement.REQUIRE_SUPERUSER
            FlowPlanner(flow).plan(request)

        request.user = create_test_admin_user()
        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True
        planner.plan(request)

    def test_authentication_reauthentication(self):
        """Test flow authentication (require_unauthenticated, when logging in again)"""
        flow = create_test_flow()
        flow.authentication = FlowAuthenticationRequirement.REQUIRE_UNAUTHENTICATED
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        request.user = create_test_admin_user()
        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True

        with self.assertRaises(FlowNonApplicableException):
            planner.plan(request)

        planner.plan(request, {PLAN_CONTEXT_IS_REAUTHENTICATION: True})

    def test_authentication_redirect_required(self):
        """Test flow authentication (redirect required)"""
        flow = create_test_flow()
        flow.authentication = FlowAuthenticationRequirement.REQUIRE_REDIRECT
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True

        with self.assertRaises(FlowNonApplicableException):
            planner.plan(request)

        context = {}
        context[PLAN_CONTEXT_IS_REDIRECTED] = create_test_flow()
        planner.plan(request, context)

    @reconcile_app("authentik_outposts")
    def test_authentication_outpost(self):
        """Test flow authentication (outpost)"""
        flow = create_test_flow()
        flow.authentication = FlowAuthenticationRequirement.REQUIRE_OUTPOST
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        with self.assertRaises(FlowNonApplicableException):
            planner = FlowPlanner(flow)
            planner.allow_empty_flows = True
            planner.plan(request)

        outpost = Outpost.objects.filter(managed=MANAGED_OUTPOST).first()
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            HTTP_X_AUTHENTIK_OUTPOST_TOKEN=outpost.token.key,
            HTTP_X_AUTHENTIK_REMOTE_IP="1.2.3.4",
        )
        middleware = ClientIPMiddleware(dummy_get_response)
        middleware(request)

        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True
        planner.plan(request)

    @reconcile_app("authentik_outposts")
    def test_authentication_outpost_params(self):
        """Test outpost query parameters are added to the outpost context"""
        flow = create_test_flow()
        outpost = Outpost.objects.filter(managed=MANAGED_OUTPOST).first()
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {
                "goauthentik.io/outpost/radius": "true",
                "goauthentik.io/outpost/radius/rfc2865/calling_station_id": "192.0.2.7",
                # Kept under its full key, must not override the outpost instance
                "goauthentik.io/outpost/instance": "foo",
                # Parameters without the outpost prefix are ignored
                "foo": "bar",
                "radius/rfc2865/nas_identifier": "baz",
            },
            HTTP_X_AUTHENTIK_OUTPOST_TOKEN=outpost.token.key,
            HTTP_X_AUTHENTIK_REMOTE_IP="1.2.3.4",
        )
        ClientIPMiddleware(dummy_get_response)(request)

        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True
        plan = planner.plan(request)
        self.assertEqual(
            plan.context[PLAN_CONTEXT_OUTPOST],
            {
                "instance": outpost,
                "goauthentik.io/outpost/instance": "foo",
                "goauthentik.io/outpost/radius": "true",
                "goauthentik.io/outpost/radius/rfc2865/calling_station_id": "192.0.2.7",
            },
        )

    def test_authentication_outpost_params_no_outpost(self):
        """Test outpost query parameters are ignored without outpost authentication"""
        flow = create_test_flow()
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {"goauthentik.io/outpost/radius/rfc2865/calling_station_id": "192.0.2.7"},
            HTTP_X_AUTHENTIK_REMOTE_IP="1.2.3.4",
        )
        ClientIPMiddleware(dummy_get_response)(request)

        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True
        plan = planner.plan(request)
        self.assertNotIn(PLAN_CONTEXT_OUTPOST, plan.context)

    def test_authentication_require_token(self):
        """Test flow authentication (require_token)"""
        flow = create_test_flow()
        flow.authentication = FlowAuthenticationRequirement.REQUIRE_TOKEN
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True

        with self.assertRaises(FlowNonApplicableException):
            planner.plan(request)

        context = {PLAN_CONTEXT_IS_RESTORED: True}
        planner.plan(request, context)

    @patch(
        "authentik.policies.engine.PolicyEngine.result",
        POLICY_RETURN_FALSE,
    )
    def test_non_applicable_plan(self):
        """Test that empty plan raises exception"""
        flow = create_test_flow()
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )

        with self.assertRaises(FlowNonApplicableException):
            planner = FlowPlanner(flow)
            planner.plan(request)

    @patch("authentik.flows.planner.cache", CACHE_MOCK)
    def test_planner_cache(self):
        """Test planner cache"""
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        FlowStageBinding.objects.create(
            target=flow, stage=DummyStage.objects.create(name=generate_id()), order=0
        )
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )

        planner = FlowPlanner(flow)
        planner.plan(request)
        self.assertEqual(CACHE_MOCK.set.call_count, 1)  # Ensure plan is written to cache
        planner = FlowPlanner(flow)
        planner.plan(request)
        self.assertEqual(CACHE_MOCK.set.call_count, 1)  # Ensure nothing is written to cache
        self.assertEqual(CACHE_MOCK.get.call_count, 2)  # Get is called twice

    def test_planner_stage_configuration_not_cached(self):
        """Test that stage configuration plans, which are never read from the cache,
        aren't written to it"""
        flow = create_test_flow(FlowDesignation.STAGE_CONFIGURATION)
        FlowStageBinding.objects.create(
            target=flow, stage=DummyStage.objects.create(name=generate_id()), order=0
        )
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        FlowPlanner(flow).plan(request)
        self.assertEqual(cache.keys(f"{cache_key(flow)}*"), [])

    def test_planner_stage_cached_on_binding(self):
        """Test that the plan carries subclassed stages, so the executor doesn't re-query them"""
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = DummyStage.objects.create(name=generate_id())
        FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        plan = loads(dumps(FlowPlanner(flow).plan(request)))  # nosec
        with self.assertNumQueries(0):
            self.assertIsInstance(plan.bindings[0].stage, DummyStage)

    def test_planner_same_order_deterministic(self):
        """Test that bindings with the same order are planned in a stable order"""
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        bindings = [
            FlowStageBinding.objects.create(
                target=flow, stage=DummyStage.objects.create(name=generate_id()), order=0
            )
            for _ in range(5)
        ]
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        plan = FlowPlanner(flow).plan(request)
        self.assertEqual(
            [binding.pk for binding in plan.bindings],
            sorted(binding.pk for binding in bindings),
        )

    def test_planner_default_context(self):
        """Test planner with default_context"""
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        FlowStageBinding.objects.create(
            target=flow, stage=DummyStage.objects.create(name=generate_id()), order=0
        )

        user = User.objects.create(username="test-user")
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        request.user = user
        planner = FlowPlanner(flow)
        planner.plan(request, default_context={PLAN_CONTEXT_PENDING_USER: user})
        key = cache_key(flow, user)
        self.assertTrue(cache.get(key) is not None)

    def test_dry_run_policy_does_not_block_plan(self):
        """A failing dry-run policy does not block flow planning."""
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage_binding = FlowStageBinding.objects.create(
            target=flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
        )
        policy = DummyPolicy.objects.create(
            name=generate_id(), result=False, wait_min=0, wait_max=1
        )
        PolicyBinding.objects.create(target=flow, policy=policy, order=0, dry_run=True)
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )

        plan = FlowPlanner(flow).plan(request)

        self.assertEqual(plan.bindings, [stage_binding])

    def test_planner_marker_reevaluate(self):
        """Test that the planner creates the proper marker"""
        flow = create_test_flow()

        FlowStageBinding.objects.create(
            target=flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
            re_evaluate_policies=True,
        )

        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )

        planner = FlowPlanner(flow)
        plan = planner.plan(request)

        self.assertEqual(plan.markers[0].__class__, ReevaluateMarker)

    def test_planner_reevaluate_actual(self):
        """Test planner with re-evaluate"""
        flow = create_test_flow()
        false_policy = DummyPolicy.objects.create(result=False, wait_min=1, wait_max=2)

        binding = FlowStageBinding.objects.create(
            target=flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
            re_evaluate_policies=False,
        )
        binding2 = FlowStageBinding.objects.create(
            target=flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=1,
            re_evaluate_policies=True,
        )

        PolicyBinding.objects.create(policy=false_policy, target=binding2, order=0)

        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )

        # Here we patch the dummy policy to evaluate to true so the stage is included
        with patch("authentik.policies.dummy.models.DummyPolicy.passes", POLICY_RETURN_TRUE):
            planner = FlowPlanner(flow)
            plan = planner.plan(request)

            self.assertEqual(plan.bindings[0], binding)
            self.assertEqual(plan.bindings[1], binding2)

            self.assertEqual(plan.markers[0].__class__, StageMarker)
            self.assertEqual(plan.markers[1].__class__, ReevaluateMarker)
            self.assertIsInstance(plan.markers[0], StageMarker)
            self.assertIsInstance(plan.markers[1], ReevaluateMarker)

    def test_to_redirect(self):
        """Test to_redirect and skipping the flow executor"""
        flow = create_test_flow()
        flow.authentication = FlowAuthenticationRequirement.NONE
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )

        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True
        plan = planner.plan(request)
        self.assertTrue(plan.requires_flow_executor())
        self.assertEqual(
            plan.to_redirect(request, flow).url,
            reverse("authentik_core:if-flow", kwargs={"flow_slug": flow.slug}),
        )

    def test_to_redirect_skip_simple(self):
        """Test to_redirect and skipping the flow executor"""
        flow = create_test_flow()
        flow.authentication = FlowAuthenticationRequirement.NONE
        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True
        plan = planner.plan(request)

        class TStageView(StageView):
            def dispatch(self, request: HttpRequest, *args, **kwargs):
                return redirect("https://authentik.company")

        plan.append_stage(in_memory_stage(TStageView))
        self.assertFalse(plan.requires_flow_executor(allowed_silent_types=[TStageView]))
        self.assertEqual(
            plan.to_redirect(request, flow, allowed_silent_types=[TStageView]).url,
            "https://authentik.company",
        )

    def test_to_redirect_skip_keeps_session_plan(self):
        """Direct execution leaves the session's flow state to the flow that owns it, even when
        the direct stage completes or cancels its plan."""
        flow = create_test_flow()
        flow.authentication = FlowAuthenticationRequirement.NONE
        other_plan = FlowPlan(flow_pk=create_test_flow().pk.hex)
        other_get = QueryDict("next=%2Fother%2F")

        for completion in ["stage_ok", "cancel"]:
            with self.subTest(completion=completion):
                request = self.request_factory.get(
                    reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                )
                request.session[SESSION_KEY_PLAN] = other_plan
                request.session[SESSION_KEY_GET] = other_get
                planner = FlowPlanner(flow)
                planner.allow_empty_flows = True
                plan = planner.plan(request)

                class TStageView(StageView):
                    completion_method = completion

                    def dispatch(self, request: HttpRequest, *args, **kwargs):
                        getattr(self.executor, self.completion_method)()
                        return HttpResponseBadRequest()

                plan.append_stage(in_memory_stage(TStageView))

                response = plan.to_redirect(request, flow, allowed_silent_types=[TStageView])

                self.assertEqual(response.status_code, 400)
                self.assertIs(request.session[SESSION_KEY_PLAN], other_plan)
                self.assertEqual(request.session[SESSION_KEY_GET], other_get)

    def test_to_redirect_skip_stage(self):
        """Test to_redirect and skipping the flow executor
        (with a stage bound that cannot be skipped)"""
        flow = create_test_flow()
        flow.authentication = FlowAuthenticationRequirement.NONE

        FlowStageBinding.objects.create(
            target=flow, stage=DummyStage.objects.create(name="dummy"), order=0
        )

        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True
        plan = planner.plan(request)

        class TStageView(StageView):
            def dispatch(self, request: HttpRequest, *args, **kwargs):
                return redirect("https://authentik.company")

        plan.append_stage(in_memory_stage(TStageView))
        self.assertTrue(plan.requires_flow_executor(allowed_silent_types=[TStageView]))

    def test_to_redirect_skip_policies(self):
        """Test to_redirect and skipping the flow executor
        (with a marker on the stage view type that can be skipped)

        Note that this is not actually used anywhere in the code, all stages that are dynamically
        added are statically added"""
        flow = create_test_flow()
        flow.authentication = FlowAuthenticationRequirement.NONE

        request = self.request_factory.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        planner = FlowPlanner(flow)
        planner.allow_empty_flows = True
        plan = planner.plan(request)

        class TStageView(StageView):
            def dispatch(self, request: HttpRequest, *args, **kwargs):
                return redirect("https://authentik.company")

        plan.append_stage(in_memory_stage(TStageView), ReevaluateMarker(None))
        self.assertTrue(plan.requires_flow_executor(allowed_silent_types=[TStageView]))
