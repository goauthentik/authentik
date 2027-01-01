"""API flow tests"""

from json import loads

from django.core.cache import cache
from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.models import Group
from authentik.core.tests.utils import create_test_admin_user, create_test_flow, create_test_user
from authentik.flows.api.bindings import FlowStageBindingSerializer, FlowStageBindingViewSet
from authentik.flows.api.stages import StageSerializer, StageViewSet
from authentik.flows.models import (
    Flow,
    FlowAuthenticationRequirement,
    FlowDesignation,
    FlowStageBinding,
    Stage,
)
from authentik.flows.planner import cache_key
from authentik.lib.generators import generate_id
from authentik.policies.dummy.models import DummyPolicy
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.stages.authenticator_totp.models import AuthenticatorTOTPStage, TOTPDigits
from authentik.stages.dummy.models import DummyStage
from authentik.stages.password.models import PasswordStage


def nodes_by_identifier(graph: dict) -> dict[str, dict]:
    """Index a diagram graph's nodes by their identifier."""
    return {node["identifier"]: node for node in graph["nodes"]}


def edge_set(graph: dict) -> set[tuple[str, str, str]]:
    return {(edge["origin"], edge["target"], edge["type"]) for edge in graph["edges"]}


class TestFlowsAPI(APITestCase):
    """API tests"""

    def test_cache_count(self) -> None:
        """Count flow entries in the current cache version, including expired entries."""
        self.client.force_login(create_test_admin_user())
        flow = create_test_flow()
        other_flow = create_test_flow()
        detail_url = reverse("authentik_api:flow-detail", kwargs={"slug": flow.slug})
        cache_info_url = reverse("authentik_api:flow-cache-info")
        self.assertEqual(self.client.get(detail_url).data["cache_count"], 0)
        self.assertEqual(self.client.get(cache_info_url).data["count"], 0)

        cache.set(f"{cache_key(flow)}#first", "cached-plan")
        cache.set(f"{cache_key(flow)}#expired", "cached-plan", timeout=0)
        cache.set(f"{cache_key(flow)}#other-version", "cached-plan", version=cache.version + 1)
        cache.set(f"{cache_key(other_flow)}#first", "cached-plan")
        cache.set("unrelated", "value")

        self.assertEqual(self.client.get(detail_url).data["cache_count"], 2)
        self.assertEqual(self.client.get(cache_info_url).data["count"], 3)

    def test_models(self):
        self.assertIsNone(Stage().ui_user_settings())

    def test_api_serializer(self):
        obj = DummyStage()
        self.assertEqual(StageSerializer().get_component(obj), "ak-stage-dummy-form")
        self.assertEqual(StageSerializer().get_verbose_name(obj), "Dummy Stage")

    def test_api_viewset(self):
        dummy = DummyStage.objects.create()
        self.assertIn(dummy, StageViewSet().get_queryset())

    def test_binding_stage_details(self):
        """Bindings retain the concrete stage type and every flow using the stage."""
        stage = DummyStage.objects.create(name=generate_id())
        flows = [create_test_flow(), create_test_flow()]
        for flow in flows:
            FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        bindings = FlowStageBindingViewSet().get_queryset().filter(stage=stage)
        data = FlowStageBindingSerializer(bindings, many=True).data
        self.assertEqual(len(data), 2)
        for binding in data:
            self.assertEqual(binding["stage_obj"]["component"], stage.component)
            self.assertCountEqual(
                [flow["pk"] for flow in binding["stage_obj"]["flow_set"]],
                [str(flow.pk) for flow in flows],
            )

    def test_binding_list_same_order_deterministic(self):
        """Bindings with the same order are listed in planner order"""
        self.client.force_login(create_test_admin_user())
        flow = create_test_flow()
        bindings = [
            FlowStageBinding.objects.create(
                target=flow, stage=DummyStage.objects.create(name=generate_id()), order=0
            )
            for _ in range(5)
        ]
        response = self.client.get(
            reverse("authentik_api:flowstagebinding-list"),
            data={"target": str(flow.pk), "ordering": "order"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [binding["pk"] for binding in loads(response.content)["results"]],
            [str(pk) for pk in sorted(binding.pk for binding in bindings)],
        )

    def test_api_diagram_same_order_deterministic(self):
        """Diagram lists bindings with the same order in planner order"""
        flow = self.diagram_flow()
        bindings = [
            FlowStageBinding.objects.create(
                target=flow, stage=DummyStage.objects.create(name=generate_id()), order=0
            )
            for _ in range(5)
        ]
        nodes = nodes_by_identifier(self.diagram(flow))
        self.assertEqual(
            [nodes[f"stage_{idx}"]["binding_pk"] for idx in range(5)],
            [str(pk) for pk in sorted(binding.pk for binding in bindings)],
        )

    def diagram_flow(self, **kwargs) -> Flow:
        self.client.force_login(create_test_admin_user())
        return Flow.objects.create(
            name="test-default-context",
            slug="test-default-context",
            designation=FlowDesignation.AUTHENTICATION,
            **kwargs,
        )

    def diagram(self, flow: Flow) -> dict:
        """Test flow diagram."""
        response = self.client.get(
            reverse("authentik_api:flow-diagram", kwargs={"slug": flow.slug})
        )
        self.assertEqual(response.status_code, 200)
        return loads(response.content)

    def policy(self, target, name: str, order: int = 0) -> PolicyBinding:
        return PolicyBinding.objects.create(
            policy=DummyPolicy.objects.create(name=name, result=False, wait_min=1, wait_max=2),
            target=target,
            order=order,
        )

    def test_api_diagram_stage_carries_stage_and_binding_identity(self):
        flow = self.diagram_flow()
        stage = DummyStage.objects.create(name="dummy1")
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=0)

        node = nodes_by_identifier(self.diagram(flow))["stage_0"]

        self.assertEqual(node["type"], "stage")
        self.assertEqual(node["name"], "dummy1")
        self.assertEqual(node["verbose_name"], "Dummy Stage")
        self.assertEqual(node["model"], "authentik_stages_dummy.dummystage")
        self.assertEqual(node["pk"], str(stage.pk))
        self.assertEqual(node["component"], "ak-stage-dummy-form")
        self.assertEqual(node["binding_model"], "authentik_flows.flowstagebinding")
        self.assertEqual(node["binding_pk"], str(binding.pk))
        self.assertEqual(node["binding_order"], 0)

    def test_api_diagram_policy_carries_policy_and_binding_identity(self):
        flow = self.diagram_flow()
        binding = FlowStageBinding.objects.create(
            target=flow, stage=DummyStage.objects.create(name="dummy1"), order=0
        )
        policy_binding = self.policy(binding, "dummy1-policy", order=3)

        node = nodes_by_identifier(self.diagram(flow))["stage_0_policy_0"]

        self.assertEqual(node["type"], "policy")
        self.assertEqual(node["name"], "dummy1-policy")
        self.assertEqual(node["verbose_name"], "Dummy Policy")
        self.assertEqual(node["model"], "authentik_policies_dummy.dummypolicy")
        self.assertEqual(node["pk"], str(policy_binding.policy.pk))
        self.assertEqual(node["component"], "ak-policy-dummy-form")
        self.assertEqual(node["binding_model"], "authentik_policies.policybinding")
        self.assertEqual(node["binding_pk"], str(policy_binding.pk))
        self.assertEqual(node["binding_order"], 3)

    def test_api_diagram_stage_with_bound_policies_works(self):
        flow = self.diagram_flow()
        for order, name in enumerate(("dummy1", "dummy2", "dummy3")):
            binding = FlowStageBinding.objects.create(
                target=flow,
                stage=DummyStage.objects.create(name=name),
                order=order,
            )
            if order == 1:
                self.policy(binding, "dummy2-policy")

        self.assertEqual(
            edge_set(self.diagram(flow)),
            {
                ("flow_start", "stage_0", "proceed"),
                ("stage_0", "stage_1_policy_0", "proceed"),
                ("stage_1_policy_0", "stage_1", "policy-passed"),
                ("stage_1", "stage_2", "proceed"),
                ("stage_1_policy_0", "stage_2", "policy-denied"),
                ("stage_2", "done", "proceed"),
            },
        )

    def test_api_diagram_declares_each_node_once(self):
        flow = self.diagram_flow()
        for order, name in enumerate(("dummy1", "dummy2")):
            binding = FlowStageBinding.objects.create(
                target=flow,
                stage=DummyStage.objects.create(name=name),
                order=order,
            )
            if order == 0:
                self.policy(binding, "dummy1-policy")

        identifiers = [node["identifier"] for node in self.diagram(flow)["nodes"]]

        self.assertCountEqual(identifiers, set(identifiers))

    def test_api_diagram_flow_policies_control_entry(self):
        flow = self.diagram_flow()
        FlowStageBinding.objects.create(
            target=flow, stage=DummyStage.objects.create(name="dummy1"), order=0
        )
        policy_binding = self.policy(flow, "flow-policy", order=2)

        graph = self.diagram(flow)
        nodes = nodes_by_identifier(graph)

        self.assertEqual(nodes["flow_pre"]["type"], "pre-flow-policies")
        self.assertEqual(nodes["flow_policy_0"]["binding_pk"], str(policy_binding.pk))
        self.assertEqual(nodes["flow_policy_0"]["binding_order"], 2)
        self.assertEqual(
            edge_set(graph),
            {
                ("flow_pre", "flow_policy_0", "binding"),
                ("flow_policy_0", "done", "policy-denied"),
                ("flow_policy_0", "flow_start", "proceed"),
                ("flow_start", "stage_0", "proceed"),
                ("stage_0", "done", "proceed"),
            },
        )

    def test_api_diagram_auth_requirement_controls_entry(self):
        flow = self.diagram_flow(authentication=FlowAuthenticationRequirement.REQUIRE_AUTHENTICATED)
        FlowStageBinding.objects.create(
            target=flow, stage=DummyStage.objects.create(name="dummy1"), order=0
        )

        graph = self.diagram(flow)
        node = nodes_by_identifier(graph)["flow_auth_requirement"]

        self.assertEqual(node["type"], "authentication-requirement")
        self.assertEqual(node["name"], "require_authenticated")

        # The old emitter declared `flow_start` a second time, labelled
        # "placeholder", purely to draw the fulfilled edge.
        self.assertNotIn("placeholder", [n["name"] for n in graph["nodes"]])
        self.assertEqual(
            edge_set(graph),
            {
                ("flow_auth_requirement", "done", "requirement-unfulfilled"),
                (
                    "flow_auth_requirement",
                    "flow_start",
                    "requirement-fulfilled",
                ),
                ("flow_start", "stage_0", "proceed"),
                ("stage_0", "done", "proceed"),
            },
        )

    def test_api_background(self):
        user = create_test_admin_user()
        self.client.force_login(user)

        flow = create_test_flow()
        cache.set(f"{cache_key(flow)}#test-user", "cached-plan")
        response = self.client.get(reverse("authentik_api:flow-detail", kwargs={"slug": flow.slug}))
        body = loads(response.content.decode())
        self.assertEqual(body["cache_count"], 1)
        self.assertEqual(self.client.get(reverse("authentik_api:flow-cache-info")).data["count"], 1)
        self.assertEqual(
            body["background_url"],
            "/static/dist/assets/images/flow_background.jpg",
        )

        flow.background = "https://goauthentik.io/img/icon.png"
        flow.save()
        response = self.client.get(reverse("authentik_api:flow-detail", kwargs={"slug": flow.slug}))
        body = loads(response.content.decode())
        self.assertEqual(body["background"], "https://goauthentik.io/img/icon.png")

    def test_api_diagram_no_stages(self):
        """Test flow diagram with no stages."""
        flow = self.diagram_flow()

        graph = self.diagram(flow)

        self.assertEqual(
            [node["identifier"] for node in graph["nodes"]],
            ["flow_start", "done"],
        )
        self.assertEqual(
            nodes_by_identifier(graph)["flow_start"]["name"],
            "test-default-context",
        )
        self.assertEqual(edge_set(graph), {("flow_start", "done", "proceed")})

    def test_types(self):
        """Test Stage's types endpoint"""
        user = create_test_admin_user()
        self.client.force_login(user)

        response = self.client.get(
            reverse("authentik_api:stage-types"),
        )
        self.assertEqual(response.status_code, 200)

    def test_execute(self):
        """Test execute endpoint"""
        user = create_test_admin_user()
        self.client.force_login(user)

        flow = Flow.objects.create(
            name=generate_id(),
            slug=generate_id(),
            designation=FlowDesignation.AUTHENTICATION,
        )
        FlowStageBinding.objects.create(
            target=flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
        )
        response = self.client.get(
            reverse("authentik_api:flow-execute", kwargs={"slug": flow.slug})
        )
        self.assertEqual(response.status_code, 200)

    def test_stage_user_settings_policy_and_auth_filtering(self):
        """user_settings hides stages whose configure_flow denies the user via policy or auth."""
        user = create_test_user()
        admin = create_test_admin_user()
        group = Group.objects.create(name=generate_id())
        user.groups.add(group)

        allowed_flow = create_test_flow(designation=FlowDesignation.STAGE_CONFIGURATION)
        denied_group_flow = create_test_flow(designation=FlowDesignation.STAGE_CONFIGURATION)
        superuser_flow = create_test_flow(
            designation=FlowDesignation.STAGE_CONFIGURATION,
            authentication=FlowAuthenticationRequirement.REQUIRE_SUPERUSER,
        )
        expr_flow = create_test_flow(designation=FlowDesignation.STAGE_CONFIGURATION)

        PolicyBinding.objects.create(target=denied_group_flow, group=group, negate=True, order=0)
        expr_policy = ExpressionPolicy.objects.create(
            name=generate_id(),
            expression=f'return context.get("pending_user").username == "{admin.username}"',
        )
        PolicyBinding.objects.create(target=expr_flow, policy=expr_policy, order=0)

        allowed_stage = AuthenticatorTOTPStage.objects.create(
            name=generate_id(), digits=TOTPDigits.SIX, configure_flow=allowed_flow
        )
        denied_stage = AuthenticatorTOTPStage.objects.create(
            name=generate_id(), digits=TOTPDigits.SIX, configure_flow=denied_group_flow
        )
        denied_pw_stage = PasswordStage.objects.create(
            name=generate_id(), backends=[], configure_flow=denied_group_flow
        )
        superuser_stage = AuthenticatorTOTPStage.objects.create(
            name=generate_id(), digits=TOTPDigits.SIX, configure_flow=superuser_flow
        )
        expr_stage = AuthenticatorTOTPStage.objects.create(
            name=generate_id(), digits=TOTPDigits.SIX, configure_flow=expr_flow
        )
        unconfigured_stage = AuthenticatorTOTPStage.objects.create(
            name=generate_id(), digits=TOTPDigits.SIX, configure_flow=None
        )

        self.client.force_login(user)
        response = self.client.get(reverse("authentik_api:stage-user-settings"))
        self.assertEqual(response.status_code, 200)
        uids = {entry["object_uid"] for entry in loads(response.content.decode())}
        self.assertIn(str(allowed_stage.pk), uids)
        self.assertIn(str(unconfigured_stage.pk), uids)
        self.assertNotIn(str(denied_stage.pk), uids)
        self.assertNotIn(str(denied_pw_stage.pk), uids)
        self.assertNotIn(str(superuser_stage.pk), uids)
        self.assertNotIn(str(expr_stage.pk), uids)

        self.client.force_login(admin)
        admin_response = self.client.get(reverse("authentik_api:stage-user-settings"))
        self.assertEqual(admin_response.status_code, 200)
        admin_uids = {entry["object_uid"] for entry in loads(admin_response.content.decode())}
        self.assertIn(str(allowed_stage.pk), admin_uids)
        self.assertIn(str(denied_stage.pk), admin_uids)
        self.assertIn(str(denied_pw_stage.pk), admin_uids)
        self.assertIn(str(superuser_stage.pk), admin_uids)
        self.assertIn(str(expr_stage.pk), admin_uids)
