from django.urls import reverse

from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.enterprise.stages.authenticator_endpoint_gdtc.models import (
    AuthenticatorEndpointGDTCStage,
    EndpointDevice,
)
from authentik.enterprise.stages.authenticator_endpoint_gdtc.views.dtc import (
    PLAN_CONTEXT_METHOD_ARGS_ENDPOINTS,
)
from authentik.flows.models import FlowDesignation, FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlan
from authentik.flows.tests import APIFlowTestCase
from authentik.lib.generators import generate_id
from authentik.stages.authenticator.oath import TOTP
from authentik.stages.authenticator_totp.models import TOTPDevice
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage, DeviceClasses
from authentik.stages.password.stage import PLAN_CONTEXT_METHOD_ARGS


class TestAuthenticatorEndpointGDTCStage(APIFlowTestCase):
    def setUp(self):
        self.flow = create_test_flow()
        self.stage = AuthenticatorEndpointGDTCStage.objects.create(
            name=generate_id(),
            credentials={},
        )
        FlowStageBinding.objects.create(target=self.flow, stage=self.stage, order=0)
        self.url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})

    def test_bypass_blocked(self):
        """A POST that skips the Verified-Access iframe must not advance the flow."""
        res = self.client.get(self.url)
        self.assertStageResponse(res, flow=self.flow, component="xak-flow-frame")

        # No verification recorded in the plan context -> the stage re-renders the
        # frame challenge instead of continuing.
        res = self.client.post(self.url, data={})
        self.assertStageResponse(res, flow=self.flow, component="xak-flow-frame")

    def test_verified_continues(self):
        """Once the iframe records a verified endpoint, the flow continues."""
        res = self.client.get(self.url)
        self.assertStageResponse(res, flow=self.flow, component="xak-flow-frame")

        # Simulate the iframe (views/dtc.py) having recorded the verified endpoint.
        plan = self.get_flow_plan()
        plan.context[PLAN_CONTEXT_METHOD_ARGS] = {
            PLAN_CONTEXT_METHOD_ARGS_ENDPOINTS: [{"deviceSignals": {"serialNumber": generate_id()}}]
        }
        self.set_flow_plan(plan)

        with self.assertFlowFinishes():
            res = self.client.post(self.url, data={})
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))


class TestEndpointDeviceAuthenticatorValidate(APIFlowTestCase):
    def test_validate_ignores_endpoint_device(self):
        """A user's endpoint device doesn't stop them validating another device"""
        user = create_test_admin_user()
        EndpointDevice.objects.create(user=user, host_identifier=generate_id(), data={})
        totp = TOTPDevice.objects.create(user=user, confirmed=True)
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            device_classes=[DeviceClasses.TOTP],
        )
        FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        plan = FlowPlan(flow_pk=flow.pk.hex, bindings=[], markers=[])
        plan.append_stage(stage)
        plan.context[PLAN_CONTEXT_PENDING_USER] = user
        self.set_flow_plan(plan)
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})

        res = self.client.get(url)
        self.assertStageResponse(res, flow=flow, component="ak-stage-authenticator-validate")
        with self.assertFlowFinishes():
            res = self.client.post(url, data={"code": TOTP(totp.bin_key).token()})
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
