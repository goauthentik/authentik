"""Test validator stage"""

from time import sleep
from unittest.mock import patch

from django.urls.base import reverse
from rest_framework.serializers import ValidationError
from webauthn.helpers.base64url_to_bytes import base64url_to_bytes
from webauthn.helpers.bytes_to_base64url import bytes_to_base64url
from webauthn.helpers.cose import COSEAlgorithmIdentifier

from authentik.core.tests.utils import (
    RequestFactory,
    create_test_admin_user,
    create_test_flow,
    create_test_user,
)
from authentik.events.models import Event, EventAction
from authentik.flows.models import Flow, FlowDesignation, FlowStageBinding, NotConfiguredAction
from authentik.flows.planner import (
    PLAN_CONTEXT_PENDING_USER,
    PLAN_CONTEXT_USER_SWITCH_ADD_USER,
    FlowPlan,
)
from authentik.flows.stage import StageView
from authentik.flows.tests import APIFlowTestCase
from authentik.flows.views.executor import FlowExecutorView
from authentik.lib.generators import generate_id
from authentik.stages.authenticator_validate.challenge import (
    get_challenge_for_device,
    get_webauthn_challenge_without_user,
    validate_challenge_webauthn,
)
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage, DeviceClasses
from authentik.stages.authenticator_validate.stage import (
    PLAN_CONTEXT_DEVICE_CHALLENGES,
    AuthenticatorValidateStageView,
)
from authentik.stages.authenticator_webauthn.models import (
    UserVerification,
    WebAuthnDevice,
    WebAuthnDeviceType,
    WebAuthnHint,
)
from authentik.stages.authenticator_webauthn.stage import PLAN_CONTEXT_WEBAUTHN_CHALLENGE
from authentik.stages.authenticator_webauthn.tasks import webauthn_mds_import
from authentik.stages.authenticator_webauthn.tests.credentials import SoftwareCredential
from authentik.stages.identification.models import IdentificationStage, UserFields
from authentik.stages.user_login.models import UserLoginStage


class AuthenticatorValidateStageWebAuthnTests(APIFlowTestCase):
    """Test validator stage"""

    def setUp(self) -> None:
        self.user = create_test_admin_user()
        self.request_factory = RequestFactory()

    def test_last_auth_threshold(self):
        """Test last_auth_threshold"""
        ident_stage = IdentificationStage.objects.create(
            name=generate_id(),
            user_fields=[
                UserFields.USERNAME,
            ],
        )
        device: WebAuthnDevice = WebAuthnDevice.objects.create(
            user=self.user,
            confirmed=True,
        )
        device.set_sign_count(device.sign_count + 1)
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            last_auth_threshold="milliseconds=0",
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        sleep(1)
        stage.configuration_stages.set([ident_stage])
        flow = create_test_flow()
        FlowStageBinding.objects.create(target=flow, stage=ident_stage, order=0)
        FlowStageBinding.objects.create(target=flow, stage=stage, order=1)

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
            component="ak-stage-authenticator-validate",
        )

    def test_device_challenge_webauthn(self):
        """Test webauthn"""
        request = self.request_factory.get("/")
        request.user = self.user

        webauthn_device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=bytes_to_base64url(b"qwerqwerqre"),
            credential_id=bytes_to_base64url(b"foobarbaz"),
            sign_count=0,
            rp_id=generate_id(),
        )
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            last_auth_threshold="milliseconds=0",
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
            webauthn_user_verification=UserVerification.PREFERRED,
        )
        plan = FlowPlan("")
        stage_view = AuthenticatorValidateStageView(
            FlowExecutorView(flow=None, current_stage=stage, plan=plan), request=request
        )
        challenge = get_challenge_for_device(stage_view, stage, webauthn_device)
        del challenge["challenge"]
        self.assertEqual(
            challenge,
            {
                "allowCredentials": [
                    {
                        "id": "Zm9vYmFyYmF6",
                        "type": "public-key",
                    }
                ],
                "rpId": "testserver",
                "timeout": 60000,
                "userVerification": "preferred",
            },
        )

        with self.assertRaises(ValidationError):
            validate_challenge_webauthn(
                {},
                StageView(FlowExecutorView(current_stage=stage, plan=plan), request=request),
                self.user,
            )

    def test_device_challenge_webauthn_restricted(self):
        """Test webauthn (getting device challenges with a webauthn
        device that is not allowed due to aaguid restrictions)"""
        webauthn_mds_import.send(force=True).get_result()
        request = self.request_factory.get("/")
        request.user = self.user

        WebAuthnDevice.objects.create(
            user=self.user,
            public_key=bytes_to_base64url(b"qwerqwerqre"),
            credential_id=bytes_to_base64url(b"foobarbaz"),
            sign_count=0,
            rp_id=generate_id(),
            device_type=WebAuthnDeviceType.objects.get(
                aaguid="2fc0579f-8113-47ea-b116-bb5a8db9202a"
            ),
        )
        flow = create_test_flow()
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            last_auth_threshold="milliseconds=0",
            not_configured_action=NotConfiguredAction.DENY,
            device_classes=[DeviceClasses.WEBAUTHN],
            webauthn_user_verification=UserVerification.PREFERRED,
        )
        stage.webauthn_allowed_device_types.set(
            WebAuthnDeviceType.objects.filter(description="YubiKey 5 Series")
        )
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append_stage(stage)
        plan.append_stage(UserLoginStage.objects.create(name=generate_id()))
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        self.set_flow_plan(plan)

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-access-denied",
            error_message="No (allowed) MFA authenticator configured.",
        )

    def test_raw_get_challenge(self):
        """Test webauthn"""
        request = self.request_factory.get("/")
        request.user = self.user

        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            last_auth_threshold="milliseconds=0",
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
            webauthn_user_verification=UserVerification.PREFERRED,
        )
        webauthn_device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=(
                "pQECAyYgASFYIGsBLkklToCQkT7qJT_bJYN1sEc1oJdbnmoOc43i0J"
                "H6IlggLTXytuhzFVYYAK4PQNj8_coGrbbzSfUxdiPAcZTQCyU"
            ),
            credential_id="QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
            sign_count=0,
            rp_id=generate_id(),
        )
        plan = FlowPlan("")
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = base64url_to_bytes(
            "g98I51mQvZXo5lxLfhrD2zfolhZbLRyCgqkkYap1jwSaJ13BguoJWCF9_Lg3AgO4Wh-Bqa556JE20oKsYbl6RA"
        )
        stage_view = AuthenticatorValidateStageView(
            FlowExecutorView(flow=None, current_stage=stage, plan=plan), request=request
        )
        challenge = get_challenge_for_device(stage_view, stage, webauthn_device)
        self.assertEqual(
            challenge["allowCredentials"],
            [
                {
                    "id": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                    "type": "public-key",
                }
            ],
        )
        self.assertIsNotNone(challenge["challenge"])
        self.assertEqual(
            challenge["rpId"],
            "testserver",
        )
        self.assertEqual(
            challenge["timeout"],
            60000,
        )
        self.assertEqual(
            challenge["userVerification"],
            "preferred",
        )

    def test_get_challenge_userless(self):
        """Test webauthn (userless)"""
        request = self.request_factory.get("/")
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(), webauthn_user_verification=UserVerification.PREFERRED
        )
        stage.refresh_from_db()
        WebAuthnDevice.objects.create(
            user=self.user,
            public_key=(
                "pQECAyYgASFYIGsBLkklToCQkT7qJT_bJYN1sEc1oJdbnmoOc43i0J"
                "H6IlggLTXytuhzFVYYAK4PQNj8_coGrbbzSfUxdiPAcZTQCyU"
            ),
            credential_id="QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
            sign_count=0,
            rp_id=generate_id(),
        )
        plan = FlowPlan("")
        stage_view = AuthenticatorValidateStageView(
            FlowExecutorView(flow=None, current_stage=stage, plan=plan), request=request
        )
        challenge = get_webauthn_challenge_without_user(stage_view, stage)
        self.assertEqual(challenge["allowCredentials"], [])
        self.assertIsNotNone(challenge["challenge"])
        self.assertEqual(challenge["rpId"], "testserver")
        self.assertEqual(challenge["timeout"], 60000)
        self.assertEqual(challenge["userVerification"], "preferred")

    def test_device_challenge_webauthn_with_hints(self):
        """Test that webauthn hints are included in authentication challenge"""
        request = self.request_factory.get("/")
        request.user = self.user

        webauthn_device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=bytes_to_base64url(b"qwerqwerqre"),
            credential_id=bytes_to_base64url(b"foobarbaz"),
            sign_count=0,
            rp_id=generate_id(),
        )
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            last_auth_threshold="milliseconds=0",
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
            webauthn_user_verification=UserVerification.PREFERRED,
            webauthn_hints=[WebAuthnHint.CLIENT_DEVICE, WebAuthnHint.HYBRID],
        )
        plan = FlowPlan("")
        stage_view = AuthenticatorValidateStageView(
            FlowExecutorView(flow=None, current_stage=stage, plan=plan), request=request
        )
        challenge = get_challenge_for_device(stage_view, stage, webauthn_device)
        self.assertEqual(challenge["hints"], ["client-device", "hybrid"])

    def test_device_challenge_webauthn_no_hints(self):
        """Test that hints key is absent when no hints configured"""
        request = self.request_factory.get("/")
        request.user = self.user

        webauthn_device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=bytes_to_base64url(b"qwerqwerqre"),
            credential_id=bytes_to_base64url(b"foobarbaz"),
            sign_count=0,
            rp_id=generate_id(),
        )
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            last_auth_threshold="milliseconds=0",
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
            webauthn_user_verification=UserVerification.PREFERRED,
        )
        plan = FlowPlan("")
        stage_view = AuthenticatorValidateStageView(
            FlowExecutorView(flow=None, current_stage=stage, plan=plan), request=request
        )
        challenge = get_challenge_for_device(stage_view, stage, webauthn_device)
        self.assertNotIn("hints", challenge)

    def test_get_challenge_userless_with_hints(self):
        """Test that hints are included in userless/passwordless challenge"""
        request = self.request_factory.get("/")
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            webauthn_user_verification=UserVerification.PREFERRED,
            webauthn_hints=[WebAuthnHint.SECURITY_KEY, WebAuthnHint.CLIENT_DEVICE],
        )
        plan = FlowPlan("")
        stage_view = AuthenticatorValidateStageView(
            FlowExecutorView(flow=None, current_stage=stage, plan=plan), request=request
        )
        challenge = get_webauthn_challenge_without_user(stage_view, stage)
        self.assertEqual(challenge["hints"], ["security-key", "client-device"])

    def test_device_challenge_webauthn_hints_order_preserved(self):
        """Test that hint order is preserved in authentication challenge"""
        request = self.request_factory.get("/")
        request.user = self.user

        webauthn_device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=bytes_to_base64url(b"qwerqwerqre"),
            credential_id=bytes_to_base64url(b"foobarbaz"),
            sign_count=0,
            rp_id=generate_id(),
        )
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            last_auth_threshold="milliseconds=0",
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
            webauthn_user_verification=UserVerification.PREFERRED,
            webauthn_hints=[
                WebAuthnHint.HYBRID,
                WebAuthnHint.SECURITY_KEY,
                WebAuthnHint.CLIENT_DEVICE,
            ],
        )
        plan = FlowPlan("")
        stage_view = AuthenticatorValidateStageView(
            FlowExecutorView(flow=None, current_stage=stage, plan=plan), request=request
        )
        challenge = get_challenge_for_device(stage_view, stage, webauthn_device)
        self.assertEqual(challenge["hints"], ["hybrid", "security-key", "client-device"])

    def test_validate_challenge_unrestricted(self):
        """Test webauthn authentication (unrestricted webauthn device)"""
        webauthn_mds_import.send(force=True).get_result()
        device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=(
                "pQECAyYgASFYIF-N4GvQJdTJMAmTOxFX9_boL00zBiSrP0DY9xvJl_FFIlggnyZloVSVofdJNTLMeMdjQHgW2Rzmd5_Xt5AWtNztcdo"
            ),
            credential_id="X43ga9Al1MkwCZM7EXD1r8Sxj7aXnNsuR013XM7he4kZ-GS9TaA-u3i36wsswjPm",
            sign_count=2,
            rp_id=generate_id(),
            device_type=WebAuthnDeviceType.objects.get(
                aaguid="2fc0579f-8113-47ea-b116-bb5a8db9202a"
            ),
        )
        flow = create_test_flow()
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append_stage(stage)
        plan.append_stage(UserLoginStage.objects.create(name=generate_id()))
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_DEVICE_CHALLENGES] = [
            {
                "device_class": device.__class__.__name__.lower().replace("device", ""),
                "device_uid": device.pk,
                "challenge": {},
                "last_used": None,
            }
        ]
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = base64url_to_bytes(
            "aCC6ak_DP45xMH1qyxzUM5iC2xc4QthQb09v7m4qDBmY8FvWvhxFzSuFlDYQmclrh5fWS5q0TPxgJGF4vimcFQ"
        )
        self.set_flow_plan(plan)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={
                "webauthn": {
                    "id": "X43ga9Al1MkwCZM7EXD1r8Sxj7aXnNsuR013XM7he4kZ-GS9TaA-u3i36wsswjPm",
                    "rawId": "X43ga9Al1MkwCZM7EXD1r8Sxj7aXnNsuR013XM7he4kZ-GS9TaA-u3i36wsswjPm",
                    "type": "public-key",
                    "assertionClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uZ2V0IiwiY2hhbGxlbmdlIjoiYUNDN"
                            "mFrX0RQNDV4TUgxcXl4elVNNWlDMnhjNFF0aFFiMDl2N200cURCbV"
                            "k4RnZXdmh4RnpTdUZsRFlRbWNscmg1ZldTNXEwVFB4Z0pHRjR2aW1"
                            "jRlEiLCJvcmlnaW4iOiJodHRwOi8vbG9jYWxob3N0OjkwMDAiLCJj"
                            "cm9zc09yaWdpbiI6ZmFsc2V9"
                        ),
                        "signature": (
                            "MEQCIAHQCGfE_PX1z6mBDaXUNqK_NrllhXylNOmETUD3Khv9AiBTl"
                            "rX3GDRj5OaOfTToOwUwAhtd74tu0T6DZAVHPb_hlQ=="
                        ),
                        "authenticatorData": "SZYN5YgOjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2MFAAAABg==",
                        "userHandle": None,
                    },
                },
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_validate_challenge_restricted(self):
        """Test webauthn authentication (restricted device type, failure)"""
        webauthn_mds_import.send(force=True).get_result()
        device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=(
                "pQECAyYgASFYIF-N4GvQJdTJMAmTOxFX9_boL00zBiSrP0DY9xvJl_FFIlggnyZloVSVofdJNTLMeMdjQHgW2Rzmd5_Xt5AWtNztcdo"
            ),
            credential_id="X43ga9Al1MkwCZM7EXD1r8Sxj7aXnNsuR013XM7he4kZ-GS9TaA-u3i36wsswjPm",
            sign_count=2,
            rp_id=generate_id(),
            device_type=WebAuthnDeviceType.objects.get(
                aaguid="2fc0579f-8113-47ea-b116-bb5a8db9202a"
            ),
        )
        flow = create_test_flow()
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        stage.webauthn_allowed_device_types.set(
            WebAuthnDeviceType.objects.filter(description="YubiKey 5 Series")
        )
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append_stage(stage)
        plan.append_stage(UserLoginStage.objects.create(name=generate_id()))
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_DEVICE_CHALLENGES] = [
            {
                "device_class": device.__class__.__name__.lower().replace("device", ""),
                "device_uid": device.pk,
                "challenge": {},
                "last_used": None,
            }
        ]
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = base64url_to_bytes(
            "aCC6ak_DP45xMH1qyxzUM5iC2xc4QthQb09v7m4qDBmY8FvWvhxFzSuFlDYQmclrh5fWS5q0TPxgJGF4vimcFQ"
        )
        self.set_flow_plan(plan)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={
                "webauthn": {
                    "id": "X43ga9Al1MkwCZM7EXD1r8Sxj7aXnNsuR013XM7he4kZ-GS9TaA-u3i36wsswjPm",
                    "rawId": "X43ga9Al1MkwCZM7EXD1r8Sxj7aXnNsuR013XM7he4kZ-GS9TaA-u3i36wsswjPm",
                    "type": "public-key",
                    "assertionClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uZ2V0IiwiY2hhbGxlbmdlIjoiYUNDN"
                            "mFrX0RQNDV4TUgxcXl4elVNNWlDMnhjNFF0aFFiMDl2N200cURCbV"
                            "k4RnZXdmh4RnpTdUZsRFlRbWNscmg1ZldTNXEwVFB4Z0pHRjR2aW1"
                            "jRlEiLCJvcmlnaW4iOiJodHRwOi8vbG9jYWxob3N0OjkwMDAiLCJj"
                            "cm9zc09yaWdpbiI6ZmFsc2V9"
                        ),
                        "signature": (
                            "MEQCIAHQCGfE_PX1z6mBDaXUNqK_NrllhXylNOmETUD3Khv9AiBTl"
                            "rX3GDRj5OaOfTToOwUwAhtd74tu0T6DZAVHPb_hlQ=="
                        ),
                        "authenticatorData": "SZYN5YgOjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2MFAAAABg==",
                        "userHandle": None,
                    },
                }
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-authenticator-validate",
            response_errors={
                "webauthn": [
                    {
                        "string": (
                            "Invalid device type. Contact your authentik administrator for help."
                        ),
                        "code": "invalid",
                    }
                ]
            },
        )

    def test_validate_challenge_malformed(self):
        """Test that an assertion whose fields can't be decoded is rejected as an invalid
        device"""
        flow = create_test_flow()
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        plan = FlowPlan(flow.pk.hex)
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b"\x01" * 64
        stage_view = AuthenticatorValidateStageView(
            FlowExecutorView(flow=flow, current_stage=stage, plan=plan),
            request=self.request_factory.get("/"),
        )
        for field, value in (
            ("rawId", "a"),
            ("clientDataJSON", "a"),
            ("authenticatorData", "a"),
            ("signature", "\u00e9"),
            ("userHandle", "a"),
            ("userHandle", "\u00e9"),
        ):
            assertion = {
                "id": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                "rawId": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                "type": "public-key",
                "response": {
                    "clientDataJSON": "eyJ0eXBlIjoid2ViYXV0aG4uZ2V0In0",
                    "authenticatorData": "SZYN5YgOjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2MFAAAABQ",
                    "signature": "MEQCIFNlrHf9ablJAalXLWkrqvHB8oIu8kwvRpH3X3rbJVpI",
                    "userHandle": None,
                },
            }
            if field == "rawId":
                assertion[field] = value
            else:
                assertion["response"][field] = value
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValidationError) as cm:
                    validate_challenge_webauthn(assertion, stage_view, self.user)
                self.assertEqual(str(cm.exception.detail[0]), "Invalid device")
                self.assertEqual(cm.exception.detail[0].code, "invalid")

    def test_validate_challenge_malformed_userless(self):
        """Test that a malformed assertion in a passwordless flow gets a validation error"""
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.DENY,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        response = self.client.get(url)
        self.assertStageResponse(response, flow, component="ak-stage-authenticator-validate")

        response = self.client.post(
            url,
            data={
                "webauthn": {
                    "id": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                    "rawId": "a",
                    "type": "public-key",
                    "response": {
                        "clientDataJSON": "eyJ0eXBlIjoid2ViYXV0aG4uZ2V0In0",
                        "authenticatorData": "SZYN5YgOjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2MFAAAABQ",
                        "signature": "MEQCIFNlrHf9ablJAalXLWkrqvHB8oIu8kwvRpH3X3rbJVpI",
                        "userHandle": None,
                    },
                },
            },
        )
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-authenticator-validate",
            response_errors={"webauthn": [{"string": "Invalid device", "code": "invalid"}]},
        )

    def test_validate_challenge_userless(self):
        """Test webauthn"""
        device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=(
                "pQECAyYgASFYIGsBLkklToCQkT7qJT_bJYN1sEc1oJdbnmoOc43i0J"
                "H6IlggLTXytuhzFVYYAK4PQNj8_coGrbbzSfUxdiPAcZTQCyU"
            ),
            credential_id="QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
            sign_count=4,
            rp_id=generate_id(),
        )
        flow = create_test_flow()
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append_stage(stage)
        plan.append_stage(UserLoginStage.objects.create(name=generate_id()))
        plan.context[PLAN_CONTEXT_DEVICE_CHALLENGES] = [
            {
                "device_class": device.__class__.__name__.lower().replace("device", ""),
                "device_uid": device.pk,
                "challenge": {},
                "last_used": None,
            }
        ]
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = base64url_to_bytes(
            "g98I51mQvZXo5lxLfhrD2zfolhZbLRyCgqkkYap1jwSaJ13BguoJWCF9_Lg3AgO4Wh-Bqa556JE20oKsYbl6RA"
        )
        self.set_flow_plan(plan)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={
                "webauthn": {
                    "id": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                    "rawId": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                    "type": "public-key",
                    "assertionClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uZ2V0IiwiY2hhbGxlbmdlIjoiZzk4STUxbVF2Wlhv"
                            "NWx4TGZockQyemZvbGhaYkxSeUNncWtrWWFwMWp3U2FKMTNCZ3VvSldDRjlfTGcz"
                            "QWdPNFdoLUJxYTU1NkpFMjBvS3NZYmw2UkEiLCJvcmlnaW4iOiJodHRwOi8vbG9j"
                            "YWxob3N0OjkwMDAiLCJjcm9zc09yaWdpbiI6ZmFsc2UsIm90aGVyX2tleXNfY2Fu"
                            "X2JlX2FkZGVkX2hlcmUiOiJkbyBub3QgY29tcGFyZSBjbGllbnREYXRhSlNPTiBh"
                            "Z2FpbnN0IGEgdGVtcGxhdGUuIFNlZSBodHRwczovL2dvby5nbC95YWJQZXgifQ=="
                        ),
                        "signature": (
                            "MEQCIFNlrHf9ablJAalXLWkrqvHB8oIu8kwvRpH3X3rbJVpI"
                            "AiAqtOK6mIZPk62kZN0OzFsHfuvu_RlOl7zlqSNzDdz_Ag=="
                        ),
                        "authenticatorData": "SZYN5YgOjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2MFAAAABQ==",
                        "userHandle": None,
                    },
                },
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_add_account_webauthn_challenge_without_pending_user(self):
        """Test add-account flow issues a discoverable-credential challenge
        instead of a challenge for the currently signed-in user"""
        # The signed-in user has a security key, but it must not be targeted
        WebAuthnDevice.objects.create(
            user=self.user,
            public_key=bytes_to_base64url(b"qwerqwerqre"),
            credential_id=bytes_to_base64url(b"foobarbaz"),
            sign_count=0,
            rp_id=generate_id(),
        )
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.DENY,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append_stage(stage)
        plan.append_stage(UserLoginStage.objects.create(name=generate_id()))
        plan.context[PLAN_CONTEXT_USER_SWITCH_ADD_USER] = True
        self.client.force_login(self.user)
        self.set_flow_plan(plan)

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        raw_response = self.assertStageResponse(
            response, flow, component="ak-stage-authenticator-validate"
        )
        self.assertEqual(raw_response["pending_user"], "")
        challenges = self.get_flow_plan().context[PLAN_CONTEXT_DEVICE_CHALLENGES]
        self.assertEqual(len(challenges), 1)
        self.assertEqual(challenges[0]["device_uid"], -1)
        self.assertEqual(challenges[0]["challenge"]["allowCredentials"], [])

    def test_add_account_webauthn_other_user(self):
        """Test add-account flow accepts another user's security key while
        a different user is signed in"""
        other_user = create_test_user()
        WebAuthnDevice.objects.create(
            user=other_user,
            public_key=(
                "pQECAyYgASFYIGsBLkklToCQkT7qJT_bJYN1sEc1oJdbnmoOc43i0J"
                "H6IlggLTXytuhzFVYYAK4PQNj8_coGrbbzSfUxdiPAcZTQCyU"
            ),
            credential_id="QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
            sign_count=4,
            rp_id=generate_id(),
        )
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.DENY,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append_stage(stage)
        plan.append_stage(UserLoginStage.objects.create(name=generate_id()))
        plan.context[PLAN_CONTEXT_USER_SWITCH_ADD_USER] = True
        plan.context[PLAN_CONTEXT_DEVICE_CHALLENGES] = [
            {
                "device_class": DeviceClasses.WEBAUTHN,
                "device_uid": -1,
                "challenge": {},
                "last_used": None,
            }
        ]
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = base64url_to_bytes(
            "g98I51mQvZXo5lxLfhrD2zfolhZbLRyCgqkkYap1jwSaJ13BguoJWCF9_Lg3AgO4Wh-Bqa556JE20oKsYbl6RA"
        )
        self.client.force_login(self.user)
        self.set_flow_plan(plan)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={
                "webauthn": {
                    "id": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                    "rawId": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                    "type": "public-key",
                    "assertionClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uZ2V0IiwiY2hhbGxlbmdlIjoiZzk4STUxbVF2Wlhv"
                            "NWx4TGZockQyemZvbGhaYkxSeUNncWtrWWFwMWp3U2FKMTNCZ3VvSldDRjlfTGcz"
                            "QWdPNFdoLUJxYTU1NkpFMjBvS3NZYmw2UkEiLCJvcmlnaW4iOiJodHRwOi8vbG9j"
                            "YWxob3N0OjkwMDAiLCJjcm9zc09yaWdpbiI6ZmFsc2UsIm90aGVyX2tleXNfY2Fu"
                            "X2JlX2FkZGVkX2hlcmUiOiJkbyBub3QgY29tcGFyZSBjbGllbnREYXRhSlNPTiBh"
                            "Z2FpbnN0IGEgdGVtcGxhdGUuIFNlZSBodHRwczovL2dvby5nbC95YWJQZXgifQ=="
                        ),
                        "signature": (
                            "MEQCIFNlrHf9ablJAalXLWkrqvHB8oIu8kwvRpH3X3rbJVpI"
                            "AiAqtOK6mIZPk62kZN0OzFsHfuvu_RlOl7zlqSNzDdz_Ag=="
                        ),
                        "authenticatorData": "SZYN5YgOjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2MFAAAABQ==",
                        "userHandle": None,
                    },
                },
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertEqual(int(self.client.session["_auth_user_id"]), other_user.pk)

    def test_validate_challenge_single_use(self):
        """Test that a challenge is removed after an assertion verifies"""
        device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=(
                "pQECAyYgASFYIF-N4GvQJdTJMAmTOxFX9_boL00zBiSrP0DY9xvJl_FF"
                "IlggnyZloVSVofdJNTLMeMdjQHgW2Rzmd5_Xt5AWtNztcdo"
            ),
            credential_id="X43ga9Al1MkwCZM7EXD1r8Sxj7aXnNsuR013XM7he4kZ-GS9TaA-u3i36wsswjPm",
            sign_count=2,
            rp_id=generate_id(),
        )
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        plan = FlowPlan("")
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = base64url_to_bytes(
            "aCC6ak_DP45xMH1qyxzUM5iC2xc4QthQb09v7m4qDBmY8FvWvhxFzSuFlDYQmclrh5fWS5q0TPxgJGF4vimcFQ"
        )
        request = self.request_factory.post("/", SERVER_NAME="localhost", SERVER_PORT="9000")
        request.user = self.user
        stage_view = StageView(FlowExecutorView(current_stage=stage, plan=plan), request=request)
        assertion = {
            "id": "X43ga9Al1MkwCZM7EXD1r8Sxj7aXnNsuR013XM7he4kZ-GS9TaA-u3i36wsswjPm",
            "rawId": "X43ga9Al1MkwCZM7EXD1r8Sxj7aXnNsuR013XM7he4kZ-GS9TaA-u3i36wsswjPm",
            "type": "public-key",
            "assertionClientExtensions": "{}",
            "response": {
                "clientDataJSON": (
                    "eyJ0eXBlIjoid2ViYXV0aG4uZ2V0IiwiY2hhbGxlbmdlIjoiYUNDN"
                    "mFrX0RQNDV4TUgxcXl4elVNNWlDMnhjNFF0aFFiMDl2N200cURCbV"
                    "k4RnZXdmh4RnpTdUZsRFlRbWNscmg1ZldTNXEwVFB4Z0pHRjR2aW1"
                    "jRlEiLCJvcmlnaW4iOiJodHRwOi8vbG9jYWxob3N0OjkwMDAiLCJj"
                    "cm9zc09yaWdpbiI6ZmFsc2V9"
                ),
                "signature": (
                    "MEQCIAHQCGfE_PX1z6mBDaXUNqK_NrllhXylNOmETUD3Khv9AiBTl"
                    "rX3GDRj5OaOfTToOwUwAhtd74tu0T6DZAVHPb_hlQ=="
                ),
                "authenticatorData": "SZYN5YgOjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2MFAAAABg==",
                "userHandle": None,
            },
        }

        self.assertEqual(validate_challenge_webauthn(assertion, stage_view, self.user), device)
        self.assertNotIn(PLAN_CONTEXT_WEBAUTHN_CHALLENGE, plan.context)

    def test_validate_challenge_invalid(self):
        """Test webauthn"""
        request = self.request_factory.get("/")
        request.user = self.user

        WebAuthnDevice.objects.create(
            user=self.user,
            public_key=(
                "pQECAyYgASFYIGsBLkklToCQkT7qJT_bJYN1sEc1oJdbnmoOc4"
                "3i0JH6IlggLTXytuhzFVYYAK4PQNj8_coGrbbzSfUxdiPAcZTQCyU"
            ),
            credential_id="QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
            # One more sign count than above, make it invalid
            sign_count=5,
            rp_id=generate_id(),
        )
        flow = create_test_flow()
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        plan = FlowPlan(flow.pk.hex)
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = base64url_to_bytes(
            "g98I51mQvZXo5lxLfhrD2zfolhZbLRyCgqkkYap1jwSaJ13BguoJWCF9_Lg3AgO4Wh-Bqa556JE20oKsYbl6RA"
        )
        request = self.request_factory.get("/")

        stage_view = AuthenticatorValidateStageView(
            FlowExecutorView(flow=flow, current_stage=stage, plan=plan), request=request
        )
        request.META["SERVER_NAME"] = "localhost"
        request.META["SERVER_PORT"] = "9000"
        with self.assertRaises(ValidationError):
            validate_challenge_webauthn(
                {
                    "id": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                    "rawId": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                    "type": "public-key",
                    "assertionClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uZ2V0IiwiY2hhbGxlbmdlIjoiZzk4STUxbVF2WlhvNWx4"
                            "TGZockQyemZvbGhaYkxSeUNncWtrWWFwMWp3U2FKMTNCZ3VvSldDRjlfTGczQWdPNFdo"
                            "LUJxYTU1NkpFMjBvS3NZYmw2UkEiLCJvcmlnaW4iOiJodHRwOi8vbG9jYWxob3N0Ojkw"
                            "MDAiLCJjcm9zc09yaWdpbiI6ZmFsc2UsIm90aGVyX2tleXNfY2FuX2JlX2FkZGVkX2hl"
                            "cmUiOiJkbyBub3QgY29tcGFyZSBjbGllbnREYXRhSlNPTiBhZ2FpbnN0IGEgdGVtcGxh"
                            "dGUuIFNlZSBodHRwczovL2dvby5nbC95YWJQZXgifQ=="
                        ),
                        "signature": (
                            "MEQCIFNlrHf9ablJAalXLWkrqvHB8oIu8kwvRpH3X3rbJVpI"
                            "AiAqtOK6mIZPk62kZN0OzFsHfuvu_RlOl7zlqSNzDdz_Ag=="
                        ),
                        "authenticatorData": "SZYN5YgOjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2MFAAAABQ==",
                        "userHandle": None,
                    },
                },
                stage_view,
                self.user,
            )

    def _validate_unavailable_algorithm(
        self, alg: COSEAlgorithmIdentifier, public_key_class: str
    ) -> str:
        """Authenticate with a credential whose public key cryptography refuses to load, as it
        does when OpenSSL has no implementation for the key's algorithm"""
        credential = SoftwareCredential(rp_id="localhost", origin="http://localhost:9000", alg=alg)
        device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=bytes_to_base64url(credential.cose_public_key),
            credential_id=bytes_to_base64url(credential.credential_id),
            sign_count=0,
            rp_id="localhost",
        )
        flow = create_test_flow()
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        challenge = b"\x03" * 64
        plan = FlowPlan(flow.pk.hex)
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = challenge
        request = self.request_factory.get("/")
        request.META["SERVER_NAME"] = "localhost"
        request.META["SERVER_PORT"] = "9000"
        stage_view = AuthenticatorValidateStageView(
            FlowExecutorView(flow=flow, current_stage=stage, plan=plan), request=request
        )
        with (
            patch(
                f"webauthn.helpers.decoded_public_key_to_cryptography.{public_key_class}."
                "from_public_bytes",
                side_effect=ValueError(f"An {public_key_class} is 32 bytes long"),
            ),
            self.assertRaises(ValidationError) as cm,
        ):
            validate_challenge_webauthn(
                credential.assertion_response(challenge), stage_view, self.user
            )
        # The user sees a generic error; the details go to the log and the event
        self.assertEqual(
            str(cm.exception.detail[0]),
            "Invalid security key. Please re-register or contact an administrator.",
        )
        event = Event.objects.filter(
            action=EventAction.LOGIN_FAILED, context__stage__pk=stage.pk.hex
        ).first()
        self.assertIsNotNone(event)
        self.assertIn(event.context["algorithm"], ("EdDSA (Ed25519)", "ML-DSA-44"))
        device.refresh_from_db()
        self.assertEqual(device.sign_count, 0)
        return event.context["message"]

    def test_validate_challenge_unavailable_algorithm_eddsa(self):
        """cryptography raises its misleading key-length ValueError directly for Ed25519;
        the event names the key type"""
        detail = self._validate_unavailable_algorithm(
            COSEAlgorithmIdentifier.EDDSA, "Ed25519PublicKey"
        )
        self.assertEqual(
            detail,
            "Cannot log in with EdDSA (Ed25519) security key: the key type is not available in "
            "the current OpenSSL configuration",
        )

    def test_validate_challenge_unavailable_algorithm_mldsa(self):
        """py_webauthn wraps the ML-DSA failure in its own UnsupportedPublicKey; the event
        still names the key type"""
        detail = self._validate_unavailable_algorithm(
            COSEAlgorithmIdentifier.ML_DSA_44, "MLDSA44PublicKey"
        )
        self.assertEqual(
            detail,
            "Cannot log in with ML-DSA-44 security key: the key type is not available in the "
            "current OpenSSL configuration",
        )

    def test_validate_challenge_mldsa(self):
        """Test webauthn authentication with an ML-DSA-44 (FIPS 204) credential"""
        credential = SoftwareCredential(rp_id="localhost", origin="http://localhost:9000")
        device = WebAuthnDevice.objects.create(
            user=self.user,
            public_key=bytes_to_base64url(credential.cose_public_key),
            credential_id=bytes_to_base64url(credential.credential_id),
            sign_count=0,
            rp_id="localhost",
        )
        flow = create_test_flow()
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.CONFIGURE,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        challenge = b"\x02" * 64
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append_stage(stage)
        plan.append_stage(UserLoginStage.objects.create(name=generate_id()))
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_DEVICE_CHALLENGES] = [
            {
                "device_class": device.__class__.__name__.lower().replace("device", ""),
                "device_uid": device.pk,
                "challenge": {},
                "last_used": None,
            }
        ]
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = challenge
        self.set_flow_plan(plan)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={"webauthn": credential.assertion_response(challenge)},
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 302)
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        device.refresh_from_db()
        self.assertEqual(device.sign_count, 1)

    def _plan_at_webauthn_stage(self, pending_user: bool = True) -> Flow:
        """Create a flow with its plan stored in the session, currently at a WebAuthn
        validation stage"""
        WebAuthnDevice.objects.create(
            user=self.user,
            public_key=(
                "pQECAyYgASFYIGsBLkklToCQkT7qJT_bJYN1sEc1oJdbnmoOc43i0J"
                "H6IlggLTXytuhzFVYYAK4PQNj8_coGrbbzSfUxdiPAcZTQCyU"
            ),
            credential_id="QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
            sign_count=4,
            rp_id=generate_id(),
        )
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(),
            not_configured_action=NotConfiguredAction.DENY,
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        plan = FlowPlan(flow_pk=flow.pk.hex)
        plan.append_stage(stage)
        plan.append_stage(UserLoginStage.objects.create(name=generate_id()))
        if pending_user:
            plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        self.set_flow_plan(plan)
        return flow

    def _render_stage(self, flow: Flow) -> dict:
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertStageResponse(response, flow, component="ak-stage-authenticator-validate")
        return self.get_flow_plan().context

    def test_render_reuses_webauthn_challenge(self):
        """Test that rendering the stage again doesn't replace the pending challenge"""
        flow = self._plan_at_webauthn_stage()

        first = self._render_stage(flow)
        second = self._render_stage(flow)

        self.assertIsNotNone(first[PLAN_CONTEXT_WEBAUTHN_CHALLENGE])
        self.assertEqual(
            first[PLAN_CONTEXT_WEBAUTHN_CHALLENGE], second[PLAN_CONTEXT_WEBAUTHN_CHALLENGE]
        )
        self.assertEqual(
            first[PLAN_CONTEXT_DEVICE_CHALLENGES], second[PLAN_CONTEXT_DEVICE_CHALLENGES]
        )

    def test_render_reuses_webauthn_challenge_userless(self):
        """Test that rendering the stage again doesn't replace the pending challenge
        (user-less)"""
        flow = self._plan_at_webauthn_stage(pending_user=False)

        first = self._render_stage(flow)
        second = self._render_stage(flow)

        self.assertIsNotNone(first[PLAN_CONTEXT_WEBAUTHN_CHALLENGE])
        self.assertEqual(
            first[PLAN_CONTEXT_WEBAUTHN_CHALLENGE], second[PLAN_CONTEXT_WEBAUTHN_CHALLENGE]
        )

    def test_validate_challenge_after_render(self):
        """Test that a response to a challenge is still accepted after the stage was
        rendered again (e.g. by another tab), and that the challenge can't be answered
        again afterwards"""
        flow = self._plan_at_webauthn_stage()
        plan: FlowPlan = self.get_flow_plan()
        # The challenge the assertion below was signed for
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = base64url_to_bytes(
            "g98I51mQvZXo5lxLfhrD2zfolhZbLRyCgqkkYap1jwSaJ13BguoJWCF9_Lg3AgO4Wh-Bqa556JE20oKsYbl6RA"
        )
        self.set_flow_plan(plan)

        # Render the stage twice, e.g. the original tab and another tab
        self._render_stage(flow)
        self._render_stage(flow)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            data={
                "webauthn": {
                    "id": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                    "rawId": "QKZ97ASJAOIDyipAs6mKUxDUZgDrWrbAsUb5leL7-oU",
                    "type": "public-key",
                    "assertionClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uZ2V0IiwiY2hhbGxlbmdlIjoiZzk4STUxbVF2Wlhv"
                            "NWx4TGZockQyemZvbGhaYkxSeUNncWtrWWFwMWp3U2FKMTNCZ3VvSldDRjlfTGcz"
                            "QWdPNFdoLUJxYTU1NkpFMjBvS3NZYmw2UkEiLCJvcmlnaW4iOiJodHRwOi8vbG9j"
                            "YWxob3N0OjkwMDAiLCJjcm9zc09yaWdpbiI6ZmFsc2UsIm90aGVyX2tleXNfY2Fu"
                            "X2JlX2FkZGVkX2hlcmUiOiJkbyBub3QgY29tcGFyZSBjbGllbnREYXRhSlNPTiBh"
                            "Z2FpbnN0IGEgdGVtcGxhdGUuIFNlZSBodHRwczovL2dvby5nbC95YWJQZXgifQ=="
                        ),
                        "signature": (
                            "MEQCIFNlrHf9ablJAalXLWkrqvHB8oIu8kwvRpH3X3rbJVpI"
                            "AiAqtOK6mIZPk62kZN0OzFsHfuvu_RlOl7zlqSNzDdz_Ag=="
                        ),
                        "authenticatorData": "SZYN5YgOjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2MFAAAABQ==",
                        "userHandle": None,
                    },
                },
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 302)
        plan: FlowPlan = self.get_flow_plan()
        self.assertNotIn(PLAN_CONTEXT_WEBAUTHN_CHALLENGE, plan.context)
