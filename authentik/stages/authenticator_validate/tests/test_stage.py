"""Test validator stage"""

from unittest.mock import MagicMock, patch

from django.test.client import RequestFactory
from django.urls.base import reverse
from django.utils.timezone import now
from rest_framework.serializers import ValidationError

from authentik.core.tests.utils import create_test_admin_user, create_test_flow, create_test_user
from authentik.flows.models import (
    FlowDesignation,
    FlowStageBinding,
    InvalidResponseAction,
    NotConfiguredAction,
)
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlan
from authentik.flows.tests import APIFlowTestCase
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_id, generate_key
from authentik.policies.reputation.models import Reputation
from authentik.stages.authenticator_duo.models import AuthenticatorDuoStage, DuoDevice
from authentik.stages.authenticator_sms.models import AuthenticatorSMSStage, SMSDevice, SMSProviders
from authentik.stages.authenticator_static.models import AuthenticatorStaticStage
from authentik.stages.authenticator_totp.models import (
    AuthenticatorTOTPStage,
    TOTPDevice,
    TOTPDigits,
)
from authentik.stages.authenticator_validate.api import AuthenticatorValidateStageSerializer
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage, DeviceClasses
from authentik.stages.authenticator_validate.stage import (
    PLAN_CONTEXT_DEVICE_CHALLENGES,
    PLAN_CONTEXT_STAGES,
)
from authentik.stages.identification.models import IdentificationStage, UserFields


class AuthenticatorValidateStageTests(APIFlowTestCase):
    """Test validator stage"""

    def setUp(self) -> None:
        self.user = create_test_admin_user()
        self.request_factory = RequestFactory()

    def test_not_configured_action(self):
        """Test not_configured_action"""
        ident_stage = IdentificationStage.objects.create(
            name=generate_id(),
            user_fields=[
                UserFields.USERNAME,
            ],
        )
        conf_stage = AuthenticatorStaticStage.objects.create(
            name=generate_id(),
        )
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
        )
        stage.configuration_stages.set([conf_stage])
        flow = create_test_flow()
        FlowStageBinding.objects.create(target=flow, stage=ident_stage, order=0)
        FlowStageBinding.objects.create(target=flow, stage=stage, order=1)

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {"uid_field": self.user.username},
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            follow=True,
        )
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-authenticator-static",
        )

    def test_not_configured_action_multiple(self):
        """Test not_configured_action"""
        ident_stage = IdentificationStage.objects.create(
            name=generate_id(),
            user_fields=[
                UserFields.USERNAME,
            ],
        )
        conf_stage = AuthenticatorStaticStage.objects.create(
            name=generate_id(),
        )
        conf_stage2 = AuthenticatorTOTPStage.objects.create(
            name=generate_id(), digits=TOTPDigits.SIX
        )
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
        )
        stage.configuration_stages.set([conf_stage, conf_stage2])
        flow = create_test_flow()
        FlowStageBinding.objects.create(target=flow, stage=ident_stage, order=0)
        FlowStageBinding.objects.create(target=flow, stage=stage, order=1)

        # Get initial identification stage
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        # Answer initial identification stage
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {"uid_field": self.user.username},
        )
        self.assertEqual(response.status_code, 302)
        # Get list of all configuration stages
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        # Select stage
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {"selected_stage": conf_stage.pk},
        )
        self.assertEqual(response.status_code, 302)
        # get actual identification stage response
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-authenticator-static",
        )

    def test_stage_validation(self):
        """Test serializer validation"""
        self.client.force_login(self.user)
        serializer = AuthenticatorValidateStageSerializer(
            data={
                "name": generate_id(),
                "not_configured_action": NotConfiguredAction.CONFIGURE,
            }
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn("not_configured_action", serializer.errors)
        serializer = AuthenticatorValidateStageSerializer(
            data={"name": generate_id(), "not_configured_action": NotConfiguredAction.DENY}
        )
        self.assertTrue(serializer.is_valid())

    def test_validate_selected_challenge(self):
        """Test validate_selected_challenge"""
        flow = create_test_flow()
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.STATIC, DeviceClasses.TOTP],
        )

        session = self.client.session
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append_stage(stage)
        plan.context[PLAN_CONTEXT_DEVICE_CHALLENGES] = [
            {
                "device_class": DeviceClasses.STATIC,
                "device_uid": "1",
                "challenge": {},
                "last_used": now(),
            },
            {
                "device_class": DeviceClasses.TOTP,
                "device_uid": "2",
                "challenge": {},
                "last_used": now(),
            },
        ]
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={
                "selected_challenge": {
                    "device_class": DeviceClasses.WEBAUTHN,
                    "device_uid": "quox",
                    "challenge": {},
                    "last_used": None,
                }
            },
        )
        self.assertStageResponse(
            response,
            flow,
            response_errors={
                "selected_challenge": [{"string": "invalid challenge selected", "code": "invalid"}]
            },
            component="ak-stage-authenticator-validate",
        )

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={
                "selected_challenge": {
                    "device_class": "static",
                    "device_uid": "1",
                    "challenge": {},
                    "last_used": None,
                },
            },
        )
        data = self.assertStageResponse(
            response,
            flow,
            component="ak-stage-authenticator-validate",
        )
        self.assertNotIn("response_errors", data)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={},
        )
        self.assertStageResponse(
            response,
            flow,
            response_errors={"non_field_errors": [{"string": "Empty response", "code": "invalid"}]},
            component="ak-stage-authenticator-validate",
        )

    def test_select_challenge_does_not_penalize_or_restart(self):
        """Selecting a delivery challenge is a valid transition, not an invalid response."""
        sms_stage = AuthenticatorSMSStage.objects.create(
            name=generate_id(), provider=SMSProviders.GENERIC, from_number="1234"
        )
        device = SMSDevice.objects.create(user=self.user, confirmed=True, stage=sms_stage)
        ident_stage = IdentificationStage.objects.create(
            name=generate_id(), user_fields=[UserFields.USERNAME]
        )
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(), device_classes=[DeviceClasses.SMS]
        )
        flow = create_test_flow()
        FlowStageBinding.objects.create(target=flow, stage=ident_stage, order=0)
        FlowStageBinding.objects.create(
            target=flow,
            stage=stage,
            order=1,
            invalid_response_action=InvalidResponseAction.RESTART,
        )
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        self.client.post(url, {"uid_field": self.user.username}, follow=True)
        Reputation.objects.all().delete()

        with patch(
            "authentik.stages.authenticator_sms.models.AuthenticatorSMSStage.send"
        ) as send_mock:
            response = self.client.post(
                url,
                {
                    "selected_challenge": {
                        "device_class": DeviceClasses.SMS,
                        "device_uid": str(device.pk),
                        "challenge": {},
                        "last_used": None,
                    }
                },
            )
        send_mock.assert_called_once()
        data = self.assertStageResponse(response, flow, component="ak-stage-authenticator-validate")
        self.assertNotIn("response_errors", data)
        self.assertFalse(Reputation.objects.filter(identifier=self.user.username).exists())

        with patch(
            "authentik.stages.authenticator_sms.models.AuthenticatorSMSStage.send",
            side_effect=ValidationError("sms provider error"),
        ):
            response = self.client.post(
                url,
                {
                    "selected_challenge": {
                        "device_class": DeviceClasses.SMS,
                        "device_uid": str(device.pk),
                        "challenge": {},
                        "last_used": None,
                    }
                },
            )
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-authenticator-validate",
            response_errors={
                "selected_challenge": [{"string": "sms provider error", "code": "invalid"}]
            },
        )
        self.assertFalse(Reputation.objects.filter(identifier=self.user.username).exists())

    def test_select_stage_does_not_penalize_or_restart_and_cleans_context(self):
        """Selecting a configuration stage neither penalizes reputation nor restarts the flow,
        and cleans stage-local context before the next stage."""
        ident_stage = IdentificationStage.objects.create(
            name=generate_id(), user_fields=[UserFields.USERNAME]
        )
        conf_stage = AuthenticatorStaticStage.objects.create(name=generate_id())
        conf_stage2 = AuthenticatorTOTPStage.objects.create(
            name=generate_id(), digits=TOTPDigits.SIX
        )
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.TOTP],
        )
        stage.configuration_stages.set([conf_stage, conf_stage2])
        flow = create_test_flow()
        FlowStageBinding.objects.create(target=flow, stage=ident_stage, order=0)
        FlowStageBinding.objects.create(
            target=flow,
            stage=stage,
            order=1,
            invalid_response_action=InvalidResponseAction.RESTART,
        )
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        self.client.post(url, {"uid_field": self.user.username}, follow=True)
        Reputation.objects.all().delete()

        response = self.client.post(url, {"selected_stage": str(conf_stage.pk)}, follow=True)
        self.assertStageResponse(response, flow, component="ak-stage-authenticator-static")
        self.assertFalse(Reputation.objects.filter(identifier=self.user.username).exists())
        plan = self.get_flow_plan()
        self.assertNotIn(PLAN_CONTEXT_STAGES, plan.context)
        self.assertNotIn(PLAN_CONTEXT_DEVICE_CHALLENGES, plan.context)

    def test_single_configure_does_not_leak_to_later_validate_stage(self):
        """Auto-selecting a single configuration stage does not leave stale state for a
        subsequent validate stage in the same flow."""
        conf_stage = AuthenticatorStaticStage.objects.create(name=generate_id())
        first = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.STATIC],
        )
        first.configuration_stages.set([conf_stage])
        second = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.STATIC],
        )
        second.configuration_stages.set([conf_stage])
        flow = create_test_flow()
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append_stage(first)
        plan.append_stage(second)
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        self.set_flow_plan(plan)

        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        response = self.client.get(url, follow=True)
        self.assertStageResponse(response, flow, component="ak-stage-authenticator-static")
        # Complete the injected static setup stage (creates a StaticDevice), then enter `second`.
        response = self.client.post(url, {}, follow=True)
        self.assertStageResponse(response, flow, component="ak-stage-authenticator-validate")
        # Submitting an invalid code to `second` must return an error, not re-trigger `first`'s
        # configuration stage selection.
        response = self.client.post(url, {"code": "invalid"})
        data = self.assertStageResponse(response, flow, component="ak-stage-authenticator-validate")
        self.assertIn("code", data["response_errors"])

    def test_restart_with_context_cannot_bypass_mfa_via_selected_stage(self):
        """RESTART_WITH_CONTEXT cleans stage-local state and never lets a user with an
        enrolled device bypass MFA by submitting selected_stage without a fresh GET."""
        victim = create_test_user()
        TOTPDevice.objects.create(user=victim, confirmed=True)
        ident_stage = IdentificationStage.objects.create(
            name=generate_id(), user_fields=[UserFields.USERNAME]
        )
        conf_stage = AuthenticatorStaticStage.objects.create(name=generate_id())
        conf_stage2 = AuthenticatorTOTPStage.objects.create(
            name=generate_id(), digits=TOTPDigits.SIX
        )
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.TOTP],
        )
        stage.configuration_stages.set([conf_stage, conf_stage2])
        flow = create_test_flow()
        FlowStageBinding.objects.create(target=flow, stage=ident_stage, order=0)
        FlowStageBinding.objects.create(
            target=flow,
            stage=stage,
            order=1,
            invalid_response_action=InvalidResponseAction.RESTART_WITH_CONTEXT,
        )
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        # User without MFA enters CONFIGURE stage (populates PLAN_CONTEXT_STAGES)
        self.client.post(url, {"uid_field": self.user.username}, follow=True)
        # Invalid POST triggers RESTART_WITH_CONTEXT
        response = self.client.post(url, {}, follow=True)
        self.assertStageResponse(response, flow, component="ak-stage-identification")
        self.assertNotIn(PLAN_CONTEXT_STAGES, self.get_flow_plan().context)
        # Switch to victim who has MFA and POST selected_stage without GETting validate stage
        self.client.post(url, {"uid_field": victim.username})
        response = self.client.post(url, {"selected_stage": str(conf_stage.pk)}, follow=True)
        self.assertStageResponse(response, flow, component="ak-stage-identification")

    @patch(
        "authentik.stages.authenticator_duo.models.AuthenticatorDuoStage.auth_client",
        MagicMock(
            return_value=MagicMock(
                auth=MagicMock(
                    return_value={
                        "result": "allow",
                        "status": "allow",
                        "status_msg": "Success. Logging you in...",
                    }
                )
            )
        ),
    )
    def test_non_authentication_flow(self):
        """Test full in an authorization flow (no pending user)"""
        self.client.force_login(self.user)
        duo_stage = AuthenticatorDuoStage.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            client_secret=generate_key(),
            api_hostname="",
        )
        duo_device = DuoDevice.objects.create(
            user=self.user,
            stage=duo_stage,
        )

        flow = create_test_flow(FlowDesignation.AUTHORIZATION)
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            device_classes=[DeviceClasses.DUO],
        )

        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append(FlowStageBinding.objects.create(target=flow, stage=stage, order=2))
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {"duo": duo_device.pk},
            follow=True,
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
