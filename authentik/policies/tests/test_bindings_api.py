"""Test bindings API"""

from uuid import uuid4

from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.flows.models import FlowStageBinding
from authentik.lib.generators import generate_id
from authentik.policies.models import PolicyBinding, PolicyBindingModel
from authentik.stages.dummy.models import DummyStage


class TestBindingsAPI(APITestCase):
    """Test bindings API"""

    def setUp(self) -> None:
        super().setUp()
        self.pbm = PolicyBindingModel.objects.create()
        self.user = create_test_admin_user()
        self.group = self.user.groups.first()
        self.client.force_login(self.user)

    def test_valid_binding(self):
        """Test valid binding"""
        response = self.client.post(
            reverse("authentik_api:policybinding-list"),
            data={
                "target": self.pbm.pk,
                "user": self.user.pk,
                "order": 0,
                "dry_run": True,
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["dry_run"])
        self.assertTrue(PolicyBinding.objects.get(pk=response.json()["pk"]).dry_run)

    def test_invalid_too_much(self):
        """Test invalid binding (too much)"""
        response = self.client.post(
            reverse("authentik_api:policybinding-list"),
            data={
                "target": self.pbm.pk,
                "user": self.user.pk,
                "group": self.group.pk,
                "order": 0,
            },
        )
        self.assertJSONEqual(
            response.content.decode(),
            {"non_field_errors": ["Only one of 'group', 'policy', 'user' can be set."]},
        )

    def test_invalid_too_little(self):
        """Test invalid binding (too little)"""
        response = self.client.post(
            reverse("authentik_api:policybinding-list"),
            data={"target": self.pbm.pk, "order": 0},
        )
        self.assertJSONEqual(
            response.content.decode(),
            {"non_field_errors": ["One of 'group', 'policy', 'user' must be set."]},
        )

    def test_target_flow_by_own_pk(self):
        """Test binding to a Flow addressed by its own primary key"""
        flow = create_test_flow()
        response = self.client.post(
            reverse("authentik_api:policybinding-list"),
            data={"target": flow.pk, "user": self.user.pk, "order": 0},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["target"], str(flow.pk))
        binding = PolicyBinding.objects.get(pk=response.json()["pk"])
        self.assertEqual(binding.target_id, flow.pbm_uuid)

    def test_target_flow_stage_binding_by_own_pk(self):
        """Test binding to a FlowStageBinding addressed by its own primary key"""
        flow = create_test_flow()
        stage = DummyStage.objects.create(name=generate_id())
        fsb = FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        response = self.client.post(
            reverse("authentik_api:policybinding-list"),
            data={"target": fsb.pk, "user": self.user.pk, "order": 0},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["target"], str(fsb.pk))
        binding = PolicyBinding.objects.get(pk=response.json()["pk"])
        self.assertEqual(binding.target_id, fsb.pbm_uuid)

    def test_target_flow_by_pbm_uuid(self):
        """Test binding to a Flow addressed by its PolicyBindingModel primary key"""
        flow = create_test_flow()
        response = self.client.post(
            reverse("authentik_api:policybinding-list"),
            data={"target": flow.pbm_uuid, "user": self.user.pk, "order": 0},
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["target"], str(flow.pk))

    def test_target_unknown(self):
        """Test binding to a primary key that matches nothing"""
        target = uuid4()
        response = self.client.post(
            reverse("authentik_api:policybinding-list"),
            data={"target": target, "user": self.user.pk, "order": 0},
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.json()["target"], [f'Invalid pk "{target}" - object does not exist.']
        )
