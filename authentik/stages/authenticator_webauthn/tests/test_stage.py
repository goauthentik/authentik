"""Test WebAuthn API"""

from base64 import b64decode
from json import loads
from unittest import skipIf
from unittest.mock import MagicMock, patch

from cryptography.hazmat.backends.openssl.backend import backend
from django.urls import reverse
from webauthn.helpers.base64url_to_bytes import base64url_to_bytes
from webauthn.helpers.bytes_to_base64url import bytes_to_base64url
from webauthn.helpers.cose import COSEAlgorithmIdentifier

from authentik.core.tests.utils import create_test_admin_user, create_test_flow, create_test_user
from authentik.flows.markers import StageMarker
from authentik.flows.models import FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlan
from authentik.flows.tests import APIFlowTestCase
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.lib.tests.utils import load_fixture
from authentik.stages.authenticator_webauthn.algorithms import PREFERRED_PUB_KEY_ALGS
from authentik.stages.authenticator_webauthn.models import (
    UNKNOWN_DEVICE_TYPE_AAGUID,
    AuthenticatorWebAuthnStage,
    WebAuthnDevice,
    WebAuthnDeviceType,
    WebAuthnHint,
)
from authentik.stages.authenticator_webauthn.stage import PLAN_CONTEXT_WEBAUTHN_CHALLENGE
from authentik.stages.authenticator_webauthn.tasks import webauthn_mds_import
from authentik.stages.authenticator_webauthn.tests.credentials import (
    SoftwareCredential,
    SoftwareES256Credential,
)
from authentik.stages.dummy.models import DummyStage


class TestAuthenticatorWebAuthnStage(APIFlowTestCase):
    """Test WebAuthn API"""

    def setUp(self) -> None:
        self.stage = AuthenticatorWebAuthnStage.objects.create(
            name=generate_id(),
        )
        self.flow = create_test_flow()
        self.binding = FlowStageBinding.objects.create(
            target=self.flow,
            stage=self.stage,
            order=0,
        )
        self.user = create_test_admin_user()

    def test_api_delete(self):
        """Test api delete"""
        self.client.force_login(self.user)
        dev = WebAuthnDevice.objects.create(user=self.user)
        response = self.client.delete(
            reverse("authentik_api:webauthndevice-detail", kwargs={"pk": dev.pk})
        )
        self.assertEqual(response.status_code, 204)

    @skipIf(backend._fips_enabled, "The FIPS provider has no Ed25519 or ML-DSA")
    def test_registration_options(self):
        """Test registration options"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )

        plan: FlowPlan = self.client.session[SESSION_KEY_PLAN]

        self.assertEqual(response.status_code, 200)
        session = self.client.session
        self.assertStageResponse(
            response,
            self.flow,
            self.user,
            registration={
                "rp": {"name": "authentik", "id": "testserver"},
                "user": {
                    "id": bytes_to_base64url(self.user.uid.encode("utf-8")),
                    "name": self.user.username,
                    "displayName": self.user.name,
                },
                "challenge": bytes_to_base64url(plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE]),
                "pubKeyCredParams": [
                    {"type": "public-key", "alg": -8},
                    {"type": "public-key", "alg": -7},
                    {"type": "public-key", "alg": -257},
                    {"type": "public-key", "alg": -48},
                    {"type": "public-key", "alg": -49},
                    {"type": "public-key", "alg": -50},
                ],
                "timeout": 60000,
                "excludeCredentials": [],
                "authenticatorSelection": {
                    "residentKey": "preferred",
                    "requireResidentKey": False,
                    "userVerification": "preferred",
                },
                "attestation": "direct",
            },
        )

    def test_register(self):
        """Test registration"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b64decode(
            b"iHIX3AtkZZCxSYLxOhk80ZXI7RnAC0Pb4WTk9dEJ4eLJdzoh8jRmjKW2U9oE/CBn5n6Zj67BIIZvFL3lpiwJwg=="
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": loads(load_fixture("fixtures/register.json")),
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        device = WebAuthnDevice.objects.filter(user=self.user).first()
        self.assertIsNotNone(device)
        self.assertEqual(
            device.credential_id, "f7wv8mP-poSxh-567eWxZntzCBDW8hWlvzf92QJkT--Y2oBRz4IEAZ6M2PI9_KEQ"
        )
        self.assertEqual(
            device.attestation_certificate_fingerprint,
            "3e:28:fc:df:45:19:bb:94:0a:0c:90:98:f2:08:72:53:2a:9e:e2:76:13:02:3e:69:61:4a:d9:90:49:80:3d:34",
        )

    def test_registration_options_exclude_credentials(self):
        """Test that already registered credentials are excluded from registration options"""
        device = WebAuthnDevice.objects.create(
            user=self.user,
            name=generate_id(),
            credential_id=bytes_to_base64url(b"existing-credential"),
            rp_id="testserver",
        )
        # Devices of other users, devices registered for a different RP, and unconfirmed devices
        # must not leak into the exclusion list
        WebAuthnDevice.objects.create(
            user=create_test_user(),
            name=generate_id(),
            credential_id=bytes_to_base64url(b"other-users-credential"),
            rp_id="testserver",
        )
        WebAuthnDevice.objects.create(
            user=self.user,
            name=generate_id(),
            credential_id=bytes_to_base64url(b"other-rp-credential"),
            rp_id="other.rp.example.com",
        )
        WebAuthnDevice.objects.create(
            user=self.user,
            name=generate_id(),
            credential_id=bytes_to_base64url(b"unconfirmed-credential"),
            rp_id="testserver",
            confirmed=False,
        )

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            loads(response.content)["registration"]["excludeCredentials"],
            [{"id": device.credential_id, "type": "public-key"}],
        )

    def test_register_removes_challenge(self):
        """Test that the registration challenge is removed from the plan once answered"""
        dummy_binding = FlowStageBinding.objects.create(
            target=self.flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=1,
        )
        plan = FlowPlan(
            flow_pk=self.flow.pk.hex,
            bindings=[self.binding, dummy_binding],
            markers=[StageMarker(), StageMarker()],
        )
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b64decode(
            b"iHIX3AtkZZCxSYLxOhk80ZXI7RnAC0Pb4WTk9dEJ4eLJdzoh8jRmjKW2U9oE/CBn5n6Zj67BIIZvFL3lpiwJwg=="
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": loads(load_fixture("fixtures/register.json")),
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 302)
        self.assertTrue(WebAuthnDevice.objects.filter(user=self.user).exists())
        plan: FlowPlan = self.client.session[SESSION_KEY_PLAN]
        self.assertNotIn(PLAN_CONTEXT_WEBAUTHN_CHALLENGE, plan.context)

    def test_register_shared_attestation_certificate(self):
        """Test that a device sharing an attestation certificate with an existing device of
        another user can still be registered.

        Attestation certificates are shared across entire manufacturing batches, so they must
        never be treated as identifying an individual device."""
        WebAuthnDevice.objects.create(
            user=create_test_user(),
            name=generate_id(),
            credential_id=bytes_to_base64url(b"batch-sibling-credential"),
            rp_id="localhost",
            attestation_certificate_fingerprint=(
                "3e:28:fc:df:45:19:bb:94:0a:0c:90:98:f2:08:72:53:"
                "2a:9e:e2:76:13:02:3e:69:61:4a:d9:90:49:80:3d:34"
            ),
        )

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b64decode(
            b"iHIX3AtkZZCxSYLxOhk80ZXI7RnAC0Pb4WTk9dEJ4eLJdzoh8jRmjKW2U9oE/CBn5n6Zj67BIIZvFL3lpiwJwg=="
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": loads(load_fixture("fixtures/register.json")),
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertTrue(WebAuthnDevice.objects.filter(user=self.user).exists())

    def _register_malformed_attestation_certificate(self):
        """Register with a packed attestation whose certificate encodes explicit NULL parameters
        for ecdsa-with-SHA256, which OpenSSL accepts but cryptography rejects with a ValueError"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b64decode(
            b"03Xodi54gKsfnP5I9VFfhaGXVVE2NUyZpBBXns/JI+x6V9RY2Tw2QmxRJkhh7174EkRazUntIwjMVY9bFG60Lw=="
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": loads(
                    load_fixture("fixtures/register_malformed_attestation_certificate.json")
                ),
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        return response

    def test_register_malformed_attestation_certificate(self):
        """Test registration with an attestation certificate that fails verification"""
        response = self._register_malformed_attestation_certificate()
        self.assertStageResponse(
            response,
            flow=self.flow,
            component="ak-stage-authenticator-webauthn",
            response_errors={
                "response": [
                    {
                        "string": "Registration failed. Please contact your administrator.",
                        "code": "invalid",
                    }
                ]
            },
        )
        self.assertFalse(WebAuthnDevice.objects.filter(user=self.user).exists())

    def test_register_verified_malformed_attestation_certificate(self):
        """Test registration with an attestation certificate that only OpenSSL can parse,
        like android-key attestation which verifies with OpenSSL"""
        attestation_object = base64url_to_bytes(
            loads(load_fixture("fixtures/register_malformed_attestation_certificate.json"))[
                "response"
            ]["attestationObject"]
        )
        registration = MagicMock(
            attestation_object=attestation_object,
            credential_id=b"credential",
            credential_public_key=b"public-key",
            sign_count=0,
            aaguid="00000000-0000-0000-0000-000000000000",
        )
        with patch(
            "authentik.stages.authenticator_webauthn.registration.verify_registration_response",
            return_value=registration,
        ):
            response = self._register_malformed_attestation_certificate()
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        device = WebAuthnDevice.objects.get(user=self.user)
        self.assertIsNone(device.attestation_certificate_pem)
        self.assertIsNone(device.attestation_certificate_fingerprint)

    def test_register_restricted_device_type_deny(self):
        """Test registration with restricted devices (fail)"""
        webauthn_mds_import.send(force=True)
        self.stage.device_type_restrictions.set(
            WebAuthnDeviceType.objects.filter(description="YubiKey 5 Series")
        )

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b64decode(
            b"03Xodi54gKsfnP5I9VFfhaGXVVE2NUyZpBBXns/JI+x6V9RY2Tw2QmxRJkhh7174EkRazUntIwjMVY9bFG60Lw=="
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": {
                    "id": "kqnmrVLnDG-OwsSNHkihYZaNz5s",
                    "rawId": "kqnmrVLnDG-OwsSNHkihYZaNz5s",
                    "type": "public-key",
                    "registrationClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uY3JlYXRlIiwiY2hhbGxlbmd"
                            "lIjoiMDNYb2RpNTRnS3NmblA1STlWRmZoYUdYVlZFMk5VeV"
                            "pwQkJYbnNfSkkteDZWOVJZMlR3MlFteFJKa2hoNzE3NEVrU"
                            "mF6VW50SXdqTVZZOWJGRzYwTHciLCJvcmlnaW4iOiJodHRw"
                            "Oi8vbG9jYWxob3N0OjkwMDAiLCJjcm9zc09yaWdpbiI6ZmFsc2V9"
                        ),
                        "attestationObject": (
                            "o2NmbXRkbm9uZWdhdHRTdG10oGhhdXRoRGF0YViYSZYN5Yg"
                            "OjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2NdAAAAAPv8MA"
                            "cVTk7MjAtuAgVX170AFJKp5q1S5wxvjsLEjR5IoWGWjc-bp"
                            "QECAyYgASFYIKtcZHPumH37XHs0IM1v3pUBRIqHVV_SE-Lq"
                            "2zpJAOVXIlgg74Fg_WdB0kuLYqCKbxogkEPaVtR_iR3IyQFIJAXBzds"
                        ),
                    },
                },
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageResponse(
            response,
            flow=self.flow,
            component="ak-stage-authenticator-webauthn",
            response_errors={
                "response": [
                    {
                        "string": (
                            "Invalid device type. Contact your authentik administrator for help."
                        ),
                        "code": "invalid",
                    }
                ]
            },
        )
        self.assertFalse(WebAuthnDevice.objects.filter(user=self.user).exists())

    def test_register_restricted_device_type_allow(self):
        """Test registration with restricted devices (allow)"""
        webauthn_mds_import.send(force=True)
        self.stage.device_type_restrictions.set(
            WebAuthnDeviceType.objects.filter(description="iCloud Keychain")
        )

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b64decode(
            b"03Xodi54gKsfnP5I9VFfhaGXVVE2NUyZpBBXns/JI+x6V9RY2Tw2QmxRJkhh7174EkRazUntIwjMVY9bFG60Lw=="
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": {
                    "id": "kqnmrVLnDG-OwsSNHkihYZaNz5s",
                    "rawId": "kqnmrVLnDG-OwsSNHkihYZaNz5s",
                    "type": "public-key",
                    "registrationClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uY3JlYXRlIiwiY2hhbGxlbmd"
                            "lIjoiMDNYb2RpNTRnS3NmblA1STlWRmZoYUdYVlZFMk5VeV"
                            "pwQkJYbnNfSkkteDZWOVJZMlR3MlFteFJKa2hoNzE3NEVrU"
                            "mF6VW50SXdqTVZZOWJGRzYwTHciLCJvcmlnaW4iOiJodHRw"
                            "Oi8vbG9jYWxob3N0OjkwMDAiLCJjcm9zc09yaWdpbiI6ZmFsc2V9"
                        ),
                        "attestationObject": (
                            "o2NmbXRkbm9uZWdhdHRTdG10oGhhdXRoRGF0YViYSZYN5Yg"
                            "OjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2NdAAAAAPv8MA"
                            "cVTk7MjAtuAgVX170AFJKp5q1S5wxvjsLEjR5IoWGWjc-bp"
                            "QECAyYgASFYIKtcZHPumH37XHs0IM1v3pUBRIqHVV_SE-Lq"
                            "2zpJAOVXIlgg74Fg_WdB0kuLYqCKbxogkEPaVtR_iR3IyQFIJAXBzds"
                        ),
                    },
                },
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertTrue(WebAuthnDevice.objects.filter(user=self.user).exists())

    def test_register_restricted_device_type_allow_unknown(self):
        """Test registration with restricted devices (allow, unknown device type)"""
        webauthn_mds_import.send(force=True)
        WebAuthnDeviceType.objects.filter(aaguid="fbfc3007-154e-4ecc-8c0b-6e020557d7bd").delete()
        self.stage.device_type_restrictions.set(
            WebAuthnDeviceType.objects.filter(aaguid=UNKNOWN_DEVICE_TYPE_AAGUID)
        )

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b64decode(
            b"03Xodi54gKsfnP5I9VFfhaGXVVE2NUyZpBBXns/JI+x6V9RY2Tw2QmxRJkhh7174EkRazUntIwjMVY9bFG60Lw=="
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": {
                    "id": "kqnmrVLnDG-OwsSNHkihYZaNz5s",
                    "rawId": "kqnmrVLnDG-OwsSNHkihYZaNz5s",
                    "type": "public-key",
                    "registrationClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uY3JlYXRlIiwiY2hhbGxlbmd"
                            "lIjoiMDNYb2RpNTRnS3NmblA1STlWRmZoYUdYVlZFMk5VeV"
                            "pwQkJYbnNfSkkteDZWOVJZMlR3MlFteFJKa2hoNzE3NEVrU"
                            "mF6VW50SXdqTVZZOWJGRzYwTHciLCJvcmlnaW4iOiJodHRw"
                            "Oi8vbG9jYWxob3N0OjkwMDAiLCJjcm9zc09yaWdpbiI6ZmFsc2V9"
                        ),
                        "attestationObject": (
                            "o2NmbXRkbm9uZWdhdHRTdG10oGhhdXRoRGF0YViYSZYN5Yg"
                            "OjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2NdAAAAAPv8MA"
                            "cVTk7MjAtuAgVX170AFJKp5q1S5wxvjsLEjR5IoWGWjc-bp"
                            "QECAyYgASFYIKtcZHPumH37XHs0IM1v3pUBRIqHVV_SE-Lq"
                            "2zpJAOVXIlgg74Fg_WdB0kuLYqCKbxogkEPaVtR_iR3IyQFIJAXBzds"
                        ),
                    },
                },
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertTrue(WebAuthnDevice.objects.filter(user=self.user).exists())

    def test_registration_options_with_hints(self):
        """Test that hints are included in registration options"""
        self.stage.hints = [WebAuthnHint.CLIENT_DEVICE, WebAuthnHint.SECURITY_KEY]
        self.stage.save()

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        registration = response.json()["registration"]
        self.assertEqual(registration["hints"], ["client-device", "security-key"])

    def test_registration_options_hints_empty(self):
        """Test that no hints key is present when hints are empty"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        registration = response.json()["registration"]
        self.assertNotIn("hints", registration)

    def test_registration_options_hints_infer_attachment_cross_platform(self):
        """Test that authenticatorAttachment is auto-inferred as cross-platform
        from security-key/hybrid hints for backwards compatibility"""
        self.stage.hints = [WebAuthnHint.SECURITY_KEY]
        self.stage.authenticator_attachment = None
        self.stage.save()

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        registration = response.json()["registration"]
        self.assertEqual(
            registration["authenticatorSelection"]["authenticatorAttachment"], "cross-platform"
        )

    def test_registration_options_hints_infer_attachment_platform(self):
        """Test that authenticatorAttachment is auto-inferred as platform
        from client-device hint for backwards compatibility"""
        self.stage.hints = [WebAuthnHint.CLIENT_DEVICE]
        self.stage.authenticator_attachment = None
        self.stage.save()

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        registration = response.json()["registration"]
        self.assertEqual(
            registration["authenticatorSelection"]["authenticatorAttachment"], "platform"
        )

    def test_registration_options_hints_no_infer_when_attachment_set(self):
        """Test that authenticatorAttachment is NOT overridden when explicitly set"""
        self.stage.hints = [WebAuthnHint.SECURITY_KEY]
        self.stage.authenticator_attachment = "platform"
        self.stage.save()

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        registration = response.json()["registration"]
        self.assertEqual(
            registration["authenticatorSelection"]["authenticatorAttachment"], "platform"
        )

    def test_registration_options_hints_no_infer_mixed(self):
        """Test that authenticatorAttachment is NOT inferred when hints are mixed"""
        self.stage.hints = [WebAuthnHint.SECURITY_KEY, WebAuthnHint.CLIENT_DEVICE]
        self.stage.authenticator_attachment = None
        self.stage.save()

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        registration = response.json()["registration"]
        self.assertNotIn("authenticatorAttachment", registration["authenticatorSelection"])

    def test_registration_options_hints_order_preserved(self):
        """Test that hint order is preserved (first hint = highest priority)"""
        self.stage.hints = [
            WebAuthnHint.HYBRID,
            WebAuthnHint.CLIENT_DEVICE,
            WebAuthnHint.SECURITY_KEY,
        ]
        self.stage.save()

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        registration = response.json()["registration"]
        self.assertEqual(registration["hints"], ["hybrid", "client-device", "security-key"])

    def test_register_max_retries(self):
        """Test registration (exceeding max retries)"""
        self.stage.max_attempts = 2
        self.stage.save()

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b64decode(
            b"03Xodi54gKsfnP5I9VFfhaGXVVE2NUyZpBBXns/JI+x6V9RY2Tw2QmxRJkhh7174EkRazUntIwjMVY9bFG60Lw=="
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        # first failed request
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": {
                    "id": "kqnmrVLnDG-OwsSNHkihYZaNz5s",
                    "rawId": "kqnmrVLnDG-OwsSNHkihYZaNz5s",
                    "type": "public-key",
                    "registrationClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uY3JlYXRlIiwiY2hhbGxlbmd"
                            "lIjoiMDNYb2RpNTRnS3NmblA1STlWRmZoYUdYVlZFMk5VeV"
                            "pwQkJYbnNfSkkteDZWOVJZMlR3MlFteFJKa2hoNzE3NEVrU"
                            "mF6VW50SXdqTVZZOWJGRzYwTHciLCJvcmlnaW4iOiJodHRw"
                            "Oi8vbG9jYWxob3N0OjkwMDAiLCJjcm9zc09yaWdpbiI6ZmF"
                        ),
                        "attestationObject": (
                            "o2NmbXRkbm9uZWdhdHRTdG10oGhhdXRoRGF0YViYSZYN5Yg"
                            "OjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2NdAAAAAPv8MA"
                            "cVTk7MjAtuAgVX170AFJKp5q1S5wxvjsLEjR5IoWGWjc-bp"
                            "QECAyYgASFYIKtcZHPumH37XHs0IM1v3pUBRIqHVV_SE-Lq"
                            "2zpJAOVXIlgg74Fg_WdB0kuLYqCKbxogkEPaVtR_iR3IyQFIJAXBzds"
                        ),
                    },
                },
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageResponse(
            response,
            flow=self.flow,
            component="ak-stage-authenticator-webauthn",
            response_errors={
                "response": [
                    {
                        "string": "Registration failed. Please contact your administrator.",
                        "code": "invalid",
                    }
                ]
            },
        )
        self.assertFalse(WebAuthnDevice.objects.filter(user=self.user).exists())

        # Second failed request
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": {
                    "id": "kqnmrVLnDG-OwsSNHkihYZaNz5s",
                    "rawId": "kqnmrVLnDG-OwsSNHkihYZaNz5s",
                    "type": "public-key",
                    "registrationClientExtensions": "{}",
                    "response": {
                        "clientDataJSON": (
                            "eyJ0eXBlIjoid2ViYXV0aG4uY3JlYXRlIiwiY2hhbGxlbmd"
                            "lIjoiMDNYb2RpNTRnS3NmblA1STlWRmZoYUdYVlZFMk5VeV"
                            "pwQkJYbnNfSkkteDZWOVJZMlR3MlFteFJKa2hoNzE3NEVrU"
                            "mF6VW50SXdqTVZZOWJGRzYwTHciLCJvcmlnaW4iOiJodHRw"
                            "Oi8vbG9jYWxob3N0OjkwMDAiLCJjcm9zc09yaWdpbiI6ZmF"
                        ),
                        "attestationObject": (
                            "o2NmbXRkbm9uZWdhdHRTdG10oGhhdXRoRGF0YViYSZYN5Yg"
                            "OjGh0NBcPZHZgW4_krrmihjLHmVzzuoMdl2NdAAAAAPv8MA"
                            "cVTk7MjAtuAgVX170AFJKp5q1S5wxvjsLEjR5IoWGWjc-bp"
                            "QECAyYgASFYIKtcZHPumH37XHs0IM1v3pUBRIqHVV_SE-Lq"
                            "2zpJAOVXIlgg74Fg_WdB0kuLYqCKbxogkEPaVtR_iR3IyQFIJAXBzds"
                        ),
                    },
                },
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageResponse(
            response,
            flow=self.flow,
            component="ak-stage-access-denied",
            error_message=(
                "Exceeded maximum attempts. Contact your authentik administrator for help."
            ),
        )
        self.assertFalse(WebAuthnDevice.objects.filter(user=self.user).exists())

    @skipIf(backend._fips_enabled, "The FIPS provider has no Ed25519 or ML-DSA")
    def test_registration_options_algorithms(self):
        """Registration offers the classical algorithms first and the ML-DSA sets last"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        params = response.json()["registration"]["pubKeyCredParams"]
        self.assertEqual([p["alg"] for p in params], [int(alg) for alg in PREFERRED_PUB_KEY_ALGS])
        self.assertEqual([p["alg"] for p in params][-3:], [-48, -49, -50])

    def _enable_fips(self):
        """Pretend the OpenSSL FIPS provider is active, which has neither Ed25519 nor ML-DSA"""
        patcher = patch(
            "authentik.stages.authenticator_webauthn.algorithms.backend._fips_enabled", True
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_registration_options_algorithms_fips(self):
        """With FIPS enabled only the algorithms the FIPS provider can verify are offered"""
        self._enable_fips()
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertEqual(response.status_code, 200)
        params = response.json()["registration"]["pubKeyCredParams"]
        self.assertEqual([p["alg"] for p in params], [-7, -257])

    def _register_software_credential(self, credential: SoftwareCredential):
        challenge = b"\x01" * 64
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = challenge
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        return self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": credential.registration_response(challenge),
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )

    @skipIf(backend._fips_enabled, "The FIPS provider has no Ed25519")
    def test_register_eddsa(self):
        """Test registration of an Ed25519 credential"""
        credential = SoftwareCredential(
            rp_id="localhost", origin="http://localhost:9000", alg=COSEAlgorithmIdentifier.EDDSA
        )
        response = self._register_software_credential(credential)
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        device = WebAuthnDevice.objects.get(user=self.user)
        self.assertEqual(device.public_key, bytes_to_base64url(credential.cose_public_key))

    @skipIf(backend._fips_enabled, "The FIPS provider has no Ed25519")
    def test_register_unavailable_algorithm_fips(self):
        """An authenticator that ignores the offered algorithms and creates a credential the
        FIPS provider cannot verify is rejected at registration, not at first login"""
        self._enable_fips()
        credential = SoftwareCredential(
            rp_id="localhost", origin="http://localhost:9000", alg=COSEAlgorithmIdentifier.EDDSA
        )
        response = self._register_software_credential(credential)
        self.assertStageResponse(
            response,
            flow=self.flow,
            component="ak-stage-authenticator-webauthn",
            response_errors={
                "response": [
                    {
                        "string": "Registration failed. Please contact your administrator.",
                        "code": "invalid",
                    }
                ]
            },
        )
        self.assertFalse(WebAuthnDevice.objects.filter(user=self.user).exists())

    @skipIf(backend._fips_enabled, "The FIPS provider has no ML-DSA")
    def test_register_mldsa(self):
        """Test registration of an ML-DSA-44 (FIPS 204) credential"""
        credential = SoftwareCredential(rp_id="localhost", origin="http://localhost:9000")
        challenge = b"\x01" * 64
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = challenge
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": credential.registration_response(challenge),
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        device = WebAuthnDevice.objects.filter(user=self.user).first()
        self.assertIsNotNone(device)
        self.assertEqual(device.credential_id, bytes_to_base64url(credential.credential_id))
        self.assertEqual(device.public_key, bytes_to_base64url(credential.cose_public_key))
        self.assertIsNone(device.attestation_certificate_pem)

    def test_required_user_verification_rejects_unverified_registration(self):
        self.stage.user_verification = "required"
        self.stage.save(update_fields=["user_verification"])
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        options = self.client.get(url, SERVER_NAME="localhost", SERVER_PORT="9000").json()
        credential = SoftwareES256Credential("localhost", "http://localhost:9000")
        response = self.client.post(
            url,
            data={
                "component": "ak-stage-authenticator-webauthn",
                "response": credential.registration_response(
                    base64url_to_bytes(options["registration"]["challenge"]), user_verified=False
                ),
            },
            SERVER_NAME="localhost",
            SERVER_PORT="9000",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["component"], "ak-stage-authenticator-webauthn")
        self.assertIn("response", response.json()["response_errors"])

    def test_registration_retains_issued_and_current_policy(self):
        cases = (
            ("required", "discouraged", [-7], [-7], False, False),
            ("discouraged", "required", [-7], [-7], False, False),
            ("preferred", "preferred", [-257], [-7, -257], True, False),
            ("preferred", "preferred", [-7, -257], [-257], True, False),
            ("preferred", "preferred", [-7], [-7], True, True),
        )
        for issued_uv, current_uv, issued_algs, current_algs, verified, accepted in cases:
            with self.subTest(
                issued_uv=issued_uv,
                current_uv=current_uv,
                issued_algs=issued_algs,
                current_algs=current_algs,
            ):
                self.stage.user_verification = issued_uv
                self.stage.save()
                plan = FlowPlan(
                    flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()]
                )
                plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
                session = self.client.session
                session[SESSION_KEY_PLAN] = plan
                session.save()
                url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
                with patch(
                    "authentik.stages.authenticator_webauthn.registration.supported_pub_key_algs",
                    return_value=issued_algs,
                ):
                    options = self.client.get(
                        url, SERVER_NAME="localhost", SERVER_PORT="9000"
                    ).json()
                self.stage.user_verification = current_uv
                self.stage.save()
                credential = SoftwareES256Credential("localhost", "http://localhost:9000")
                with patch(
                    "authentik.stages.authenticator_webauthn.registration.supported_pub_key_algs",
                    return_value=current_algs,
                ):
                    response = self.client.post(
                        url,
                        data={
                            "component": "ak-stage-authenticator-webauthn",
                            "response": credential.registration_response(
                                base64url_to_bytes(options["registration"]["challenge"]),
                                user_verified=verified,
                            ),
                        },
                        SERVER_NAME="localhost",
                        SERVER_PORT="9000",
                    )
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    WebAuthnDevice.objects.filter(
                        user=self.user, credential_id=bytes_to_base64url(credential.credential_id)
                    ).exists(),
                    accepted,
                )
                if not accepted:
                    self.assertIn("response", response.json()["response_errors"])
