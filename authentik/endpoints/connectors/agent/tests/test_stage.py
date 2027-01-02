from hashlib import sha256
from json import loads
from time import time
from unittest.mock import PropertyMock, patch

from django.urls import reverse
from jwt import encode

from authentik.core.tests.utils import create_test_cert, create_test_flow
from authentik.endpoints.connectors.agent.models import (
    AgentConnector,
    AgentDeviceConnection,
    DeviceAuthenticationToken,
    DeviceToken,
    EnrollmentToken,
)
from authentik.endpoints.connectors.agent.stage import (
    COOKIE_ENDPOINT_TOKEN,
    PLAN_CONTEXT_AGENT_ENDPOINT_CHALLENGE,
    PLAN_CONTEXT_DEVICE_AUTH_TOKEN,
)
from authentik.endpoints.models import Device, EndpointStage, StageMode
from authentik.flows.models import FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_DEVICE
from authentik.flows.tests import APIFlowTestCase
from authentik.lib.generators import generate_id


class TestEndpointStage(APIFlowTestCase):

    def setUp(self):
        cert = create_test_cert()
        self.connector = AgentConnector.objects.create(name=generate_id(), challenge_key=cert)
        self.token = EnrollmentToken.objects.create(name=generate_id(), connector=self.connector)
        self.device = Device.objects.create(
            identifier=generate_id(),
        )
        self.connection = AgentDeviceConnection.objects.create(
            device=self.device,
            connector=self.connector,
        )
        self.device_token = DeviceToken.objects.create(
            device=self.connection,
            key=generate_id(),
        )
        self.device_auth_token = DeviceAuthenticationToken.objects.create(
            device=self.device,
            device_token=self.device_token,
            connector=self.connector,
        )

    def test_endpoint_stage(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

        challenge = loads(res.content.decode())["challenge"]

        DeviceToken.objects.create(
            device=self.connection,
            key=generate_id(),
        )

        response = encode(
            {
                "iss": self.device.identifier,
                "atc": challenge,
                "aud": "goauthentik.io/platform/endpoint",
            },
            key=self.device_token.key,
            algorithm="HS512",
        )

        with self.assertFlowFinishes() as plan:
            res = self.client.post(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                data={"component": "ak-stage-endpoint-agent", "response": response},
            )
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
        plan = plan()
        self.assertNotIn(PLAN_CONTEXT_AGENT_ENDPOINT_CHALLENGE, plan.context)
        self.assertEqual(plan.context[PLAN_CONTEXT_DEVICE], self.device)

    def test_endpoint_stage_optional(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.OPTIONAL)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

        challenge = loads(res.content.decode())["challenge"]

        response = encode(
            {
                "iss": self.device.identifier,
                "atc": challenge,
                "aud": "goauthentik.io/platform/endpoint",
            },
            key=self.device_token.key,
            algorithm="HS512",
        )

        with self.assertFlowFinishes() as plan:
            res = self.client.post(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                data={"component": "ak-stage-endpoint-agent", "response": response},
            )
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
        plan = plan()
        self.assertNotIn(PLAN_CONTEXT_AGENT_ENDPOINT_CHALLENGE, plan.context)
        self.assertEqual(plan.context[PLAN_CONTEXT_DEVICE], self.device)

    def test_endpoint_stage_optional_none(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.OPTIONAL)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

        with self.assertFlowFinishes() as plan:
            res = self.client.post(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                data={"component": "ak-stage-endpoint-agent", "response": None},
            )
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
        plan = plan()
        self.assertNotIn(PLAN_CONTEXT_AGENT_ENDPOINT_CHALLENGE, plan.context)
        self.assertNotIn(PLAN_CONTEXT_DEVICE, plan.context)

    def test_endpoint_stage_optional_invalid(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.OPTIONAL)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

        with self.assertFlowFinishes() as plan:
            res = self.client.post(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                data={"component": "ak-stage-endpoint-agent", "response": generate_id()},
            )
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
        plan = plan()
        self.assertNotIn(PLAN_CONTEXT_AGENT_ENDPOINT_CHALLENGE, plan.context)
        self.assertNotIn(PLAN_CONTEXT_DEVICE, plan.context)

    def test_endpoint_stage_required_none(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

        res = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={"component": "ak-stage-endpoint-agent", "response": None},
        )
        self.assertStageResponse(
            res,
            flow=flow,
            component="ak-stage-access-denied",
            error_message="Invalid challenge response",
        )

    def test_endpoint_stage_required_invalid(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

        res = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={"component": "ak-stage-endpoint-agent", "response": generate_id()},
        )
        self.assertStageResponse(
            res,
            flow=flow,
            component="ak-stage-endpoint-agent",
            response_errors={
                "response": [{"string": "Invalid challenge response", "code": "invalid"}]
            },
        )

    def test_endpoint_stage_required_no_iss(self):
        """Challenge response without iss is rejected, not a server error"""
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        challenge = loads(res.content.decode())["challenge"]
        response = encode(
            {"atc": challenge, "aud": "goauthentik.io/platform/endpoint"},
            key=self.device_token.key,
            algorithm="HS512",
        )

        res = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={"component": "ak-stage-endpoint-agent", "response": response},
        )
        self.assertStageResponse(
            res,
            flow=flow,
            component="ak-stage-endpoint-agent",
            response_errors={
                "response": [{"string": "Invalid challenge response", "code": "invalid"}]
            },
        )

    def test_endpoint_stage_required_no_challenge(self):
        """Challenge response without an issued challenge is rejected, not a server error"""
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        challenge = loads(res.content.decode())["challenge"]
        plan = self.get_flow_plan()
        plan.context.pop(PLAN_CONTEXT_AGENT_ENDPOINT_CHALLENGE)
        self.set_flow_plan(plan)
        response = encode(
            {
                "iss": self.device.identifier,
                "atc": challenge,
                "aud": "goauthentik.io/platform/endpoint",
            },
            key=self.device_token.key,
            algorithm="HS512",
        )

        res = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={"component": "ak-stage-endpoint-agent", "response": response},
        )
        self.assertStageResponse(
            res,
            flow=flow,
            component="ak-stage-endpoint-agent",
            response_errors={
                "response": [{"string": "Invalid challenge response", "code": "invalid"}]
            },
        )

    def test_endpoint_stage_ia_dth(self):
        """Test with DTH"""
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        # Send an "invalid" request first, to populate the flow plan
        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        plan = self.get_flow_plan()
        plan.context[PLAN_CONTEXT_DEVICE_AUTH_TOKEN] = DeviceAuthenticationToken.objects.get(
            pk=self.device_auth_token.pk
        )
        self.set_flow_plan(plan)

        with self.assertFlowFinishes() as plan:
            res = self.client.get(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH=sha256(
                    self.device_token.key.encode()
                ).hexdigest(),
            )
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
        plan = plan()
        self.assertNotIn(PLAN_CONTEXT_AGENT_ENDPOINT_CHALLENGE, plan.context)
        self.assertEqual(plan.context[PLAN_CONTEXT_DEVICE], self.device)

    def test_endpoint_stage_ia_dth_v2(self):
        """Test with DTHv2 only"""
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        self.client.get(reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}))
        plan = self.get_flow_plan()
        plan.context[PLAN_CONTEXT_DEVICE_AUTH_TOKEN] = DeviceAuthenticationToken.objects.get(
            pk=self.device_auth_token.pk
        )
        self.set_flow_plan(plan)
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        with self.assertFlowFinishes() as plan:
            res = self.client.get(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token,
            )
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
        self.assertEqual(plan().context[PLAN_CONTEXT_DEVICE], self.device)

    def test_endpoint_stage_ia_dth_both(self):
        """Clients send both headers"""
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        self.client.get(reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}))
        plan = self.get_flow_plan()
        plan.context[PLAN_CONTEXT_DEVICE_AUTH_TOKEN] = DeviceAuthenticationToken.objects.get(
            pk=self.device_auth_token.pk
        )
        self.set_flow_plan(plan)
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        with self.assertFlowFinishes() as plan:
            res = self.client.get(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH=sha256(
                    self.device_token.key.encode()
                ).hexdigest(),
                HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token,
            )
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
        self.assertEqual(plan().context[PLAN_CONTEXT_DEVICE], self.device)

    def test_endpoint_stage_ia_dth_v2_invalid_v1_valid(self):
        """An invalid DTHv2 must not be rescued by a valid DTH"""
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        self.client.get(reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}))
        plan = self.get_flow_plan()
        plan.context[PLAN_CONTEXT_DEVICE_AUTH_TOKEN] = DeviceAuthenticationToken.objects.get(
            pk=self.device_auth_token.pk
        )
        self.set_flow_plan(plan)
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=generate_id(),
            algorithm="HS512",
        )
        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH=sha256(self.device_token.key.encode()).hexdigest(),
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token,
        )
        self.assertStageResponse(res, flow, component="ak-stage-access-denied")

    def test_endpoint_stage_ia_dth_v2_wrong_iss(self):
        """DTHv2 issued for another device"""
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        self.client.get(reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}))
        plan = self.get_flow_plan()
        plan.context[PLAN_CONTEXT_DEVICE_AUTH_TOKEN] = DeviceAuthenticationToken.objects.get(
            pk=self.device_auth_token.pk
        )
        self.set_flow_plan(plan)
        iat = int(time())
        token = encode(
            {
                "iss": generate_id(),
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token,
        )
        self.assertStageResponse(res, flow, component="ak-stage-access-denied")

    def test_endpoint_stage_ia_dth_v2_expired(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        self.client.get(reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}))
        plan = self.get_flow_plan()
        plan.context[PLAN_CONTEXT_DEVICE_AUTH_TOKEN] = DeviceAuthenticationToken.objects.get(
            pk=self.device_auth_token.pk
        )
        self.set_flow_plan(plan)
        iat = int(time()) - 600
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token,
        )
        self.assertStageResponse(res, flow, component="ak-stage-access-denied")

    def test_endpoint_stage_ia_no_dth(self):
        """No DTH header at all must not set the device from the auth token"""
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        self.client.get(reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}))
        plan = self.get_flow_plan()
        plan.context[PLAN_CONTEXT_DEVICE_AUTH_TOKEN] = DeviceAuthenticationToken.objects.get(
            pk=self.device_auth_token.pk
        )
        self.set_flow_plan(plan)
        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        )
        self.assertStageResponse(res, flow, component="ak-stage-endpoint-agent")
        self.assertNotIn(PLAN_CONTEXT_DEVICE, self.get_flow_plan().context)

    def test_endpoint_token_cookie(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        self.client.cookies[COOKIE_ENDPOINT_TOKEN] = token

        with self.assertFlowFinishes() as plan:
            res = self.client.get(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            )
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
        self.assertEqual(plan().context[PLAN_CONTEXT_DEVICE], self.device)

    def test_endpoint_token_wrong_key(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=generate_id(),
            algorithm="HS512",
        )
        self.client.cookies[COOKIE_ENDPOINT_TOKEN] = token

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

    def test_endpoint_token_other_connector(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        other_device = Device.objects.create(identifier=generate_id(), name=generate_id())
        other_token = DeviceToken.objects.create(
            device=AgentDeviceConnection.objects.create(
                device=other_device,
                connector=AgentConnector.objects.create(name=generate_id()),
            ),
            key=generate_id(),
        )
        iat = int(time())
        token = encode(
            {
                "iss": other_device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=other_token.key,
            algorithm="HS512",
        )
        self.client.cookies[COOKIE_ENDPOINT_TOKEN] = token

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

    def test_endpoint_token_lifetime_too_long(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 301,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        self.client.cookies[COOKIE_ENDPOINT_TOKEN] = token

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

    def test_endpoint_token_string_claims(self):
        """String exp/iat are handled, not a server error"""
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": str(iat),
                "exp": str(iat + 301),
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        self.client.cookies[COOKIE_ENDPOINT_TOKEN] = token

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

    def test_endpoint_token_future_iat(self):
        """iat after server time is rejected, so exp can't be pushed into the future"""
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        iat = int(time()) + 3600
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        self.client.cookies[COOKIE_ENDPOINT_TOKEN] = token

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

    def test_endpoint_token_expired(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        iat = int(time())
        iat -= 400
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        self.client.cookies[COOKIE_ENDPOINT_TOKEN] = token

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

    def test_endpoint_token_no_jti(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        self.client.cookies[COOKIE_ENDPOINT_TOKEN] = token

        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

    def test_endpoint_token_replay(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        self.client.cookies[COOKIE_ENDPOINT_TOKEN] = token

        with self.assertFlowFinishes() as plan:
            res = self.client.get(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            )
            self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
        self.assertEqual(plan().context[PLAN_CONTEXT_DEVICE], self.device)

        self.client.logout()
        self.client.cookies[COOKIE_ENDPOINT_TOKEN] = token
        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(res.status_code, 200)
        self.assertStageResponse(res, flow=flow, component="ak-stage-endpoint-agent")

    def test_endpoint_stage_connector_no_stage_optional(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.OPTIONAL)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        with patch(
            "authentik.endpoints.connectors.agent.models.AgentConnector.stage",
            PropertyMock(return_value=None),
        ):
            with self.assertFlowFinishes() as plan:
                res = self.client.get(
                    reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                )
                self.assertStageRedirects(res, reverse("authentik_core:root-redirect"))
            plan = plan()
            self.assertNotIn(PLAN_CONTEXT_AGENT_ENDPOINT_CHALLENGE, plan.context)
            self.assertNotIn(PLAN_CONTEXT_DEVICE, plan.context)

    def test_endpoint_stage_connector_no_stage_required(self):
        flow = create_test_flow()
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(stage=stage, target=flow, order=0)

        with patch(
            "authentik.endpoints.connectors.agent.models.AgentConnector.stage",
            PropertyMock(return_value=None),
        ):
            with self.assertFlowFinishes() as plan:
                res = self.client.get(
                    reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                )
                self.assertStageResponse(
                    res,
                    component="ak-stage-access-denied",
                    error_message="Invalid stage configuration",
                )
            plan = plan()
            self.assertNotIn(PLAN_CONTEXT_AGENT_ENDPOINT_CHALLENGE, plan.context)
            self.assertNotIn(PLAN_CONTEXT_DEVICE, plan.context)
