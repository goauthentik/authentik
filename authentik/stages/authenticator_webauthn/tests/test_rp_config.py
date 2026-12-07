"""WebAuthn RP configs: a fixed RP ID shared by brands under one parent domain"""

from django.urls import reverse
from webauthn.helpers.cose import COSEAlgorithmIdentifier

from authentik.brands.models import Brand
from authentik.core.tests.utils import (
    RequestFactory,
    create_test_admin_user,
    create_test_flow,
    create_test_user,
)
from authentik.flows.markers import StageMarker
from authentik.flows.models import FlowStageBinding, NotConfiguredAction
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlan
from authentik.flows.tests import APIFlowTestCase
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.stages.authenticator_totp.models import TOTPDevice
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage, DeviceClasses
from authentik.stages.authenticator_validate.stage import PLAN_CONTEXT_DEVICE_CHALLENGES
from authentik.stages.authenticator_webauthn.models import (
    AuthenticatorWebAuthnStage,
    WebAuthnDevice,
    WebAuthnRPConfig,
)
from authentik.stages.authenticator_webauthn.stage import PLAN_CONTEXT_WEBAUTHN_CHALLENGE
from authentik.stages.authenticator_webauthn.tests.credentials import SoftwareCredential
from authentik.stages.authenticator_webauthn.utils import get_rp_id
from authentik.stages.dummy.models import DummyStage

ES256 = COSEAlgorithmIdentifier.ECDSA_SHA_256


class TestWebAuthnRPConfigAPI(APIFlowTestCase):
    """RP config and brand validation"""

    def setUp(self):
        self.client.force_login(create_test_admin_user())

    def create_config(self, rp_id: str):
        return self.client.post(
            reverse("authentik_api:webauthnrpconfig-list"),
            data={"name": generate_id(), "rp_id": rp_id},
        )

    def test_rp_id_normalized(self):
        response = self.create_config("Example.COM")
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(response.json()["rp_id"], "example.com")

    def test_rp_id_invalid(self):
        for rp_id in ["example.com.", "exämple.com", "https://example.com", "*.example.com"]:
            with self.subTest(rp_id=rp_id):
                self.assertEqual(self.create_config(rp_id).status_code, 400)

    def test_rp_id_immutable(self):
        config = WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="example.com")
        url = reverse("authentik_api:webauthnrpconfig-detail", kwargs={"pk": config.rp_config_uuid})
        response = self.client.patch(url, data={"rp_id": "example.net"})
        self.assertEqual(response.status_code, 400)
        response = self.client.patch(url, data={"rp_id": "example.com", "name": "renamed"})
        self.assertEqual(response.status_code, 200, response.content)

    def test_brand_domain_covered(self):
        """A brand's domain must be the RP ID or one of its subdomains"""
        config = WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="example.com")
        for domain, valid in [
            ("example.com", True),
            ("auth.example.com", True),
            ("Auth.Example.com", True),
            ("example.net", False),
            ("notexample.com", False),
        ]:
            with self.subTest(domain=domain):
                response = self.client.post(
                    reverse("authentik_api:brand-list"),
                    data={"domain": domain, "webauthn_rp_config": config.pk},
                )
                self.assertEqual(response.status_code, 201 if valid else 400, response.content)
                Brand.objects.filter(domain=domain).delete()

    def test_brand_domain_change(self):
        config = WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="example.com")
        brand = Brand.objects.create(domain="auth.example.com", webauthn_rp_config=config)
        response = self.client.patch(
            reverse("authentik_api:brand-detail", kwargs={"pk": brand.pk}),
            data={"domain": "auth.example.net"},
        )
        self.assertEqual(response.status_code, 400)

    def test_default_brand_any_domain(self):
        """The default brand serves every host, so its RP ID is checked per request"""
        Brand.objects.filter(default=True).update(default=False)
        config = WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="example.com")
        response = self.client.post(
            reverse("authentik_api:brand-list"),
            data={"domain": "authentik-default", "default": True, "webauthn_rp_config": config.pk},
        )
        self.assertEqual(response.status_code, 201, response.content)

    def test_delete_detaches(self):
        config = WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="example.com")
        brand = Brand.objects.create(domain="auth.example.com", webauthn_rp_config=config)
        response = self.client.delete(
            reverse("authentik_api:webauthnrpconfig-detail", kwargs={"pk": config.pk})
        )
        self.assertEqual(response.status_code, 204)
        brand.refresh_from_db()
        self.assertIsNone(brand.webauthn_rp_config)


class TestGetRPID(APIFlowTestCase):
    """RP ID selection"""

    def setUp(self):
        self.config = WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="example.com")

    def rp_id(self, host: str, brand: Brand | None) -> str:
        request = RequestFactory().get("/", HTTP_HOST=host)
        if brand:
            request.brand = brand
        return get_rp_id(request)

    def test_without_config(self):
        brand = Brand(domain="auth.example.com")
        self.assertEqual(self.rp_id("auth.example.com:9443", brand), "auth.example.com")
        self.assertEqual(self.rp_id("auth.example.com", None), "auth.example.com")

    def test_with_config(self):
        brand = Brand(domain="example.com", webauthn_rp_config=self.config)
        self.assertEqual(self.rp_id("auth.example.com:9443", brand), "example.com")
        self.assertEqual(self.rp_id("example.com", brand), "example.com")

    def test_host_outside_rp_id(self):
        """The default brand can serve hosts the RP ID doesn't cover; the browser would reject
        the RP ID there, so the host is used instead"""
        brand = Brand(domain="authentik-default", default=True, webauthn_rp_config=self.config)
        self.assertEqual(self.rp_id("auth.example.net", brand), "auth.example.net")
        self.assertEqual(self.rp_id("auth.example.com", brand), "example.com")

    def test_config_read_fresh(self):
        """A brand from the brand cache still references a deleted config; the RP ID follows
        the database, not the cache"""
        brand = Brand(domain="example.com", webauthn_rp_config=self.config)
        self.config.delete()
        self.assertEqual(self.rp_id("auth.example.com", brand), "auth.example.com")


class TestSharedRPIDCeremonies(APIFlowTestCase):
    """A passkey registered on one brand works on another brand sharing the RP ID"""

    def setUp(self):
        self.user = create_test_user()
        self.config = WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="example.com")
        Brand.objects.create(domain="auth.example.com", webauthn_rp_config=self.config)
        Brand.objects.create(domain="login.example.com", webauthn_rp_config=self.config)
        self.credential = SoftwareCredential(
            rp_id="example.com", origin="https://auth.example.com", alg=ES256
        )

    def execute(self, flow, plan: FlowPlan, host: str, data: dict | None = None):
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        if data is None:
            return self.client.get(url, HTTP_HOST=host, secure=True)
        return self.client.post(url, data=data, HTTP_HOST=host, secure=True)

    def register(self, host: str) -> WebAuthnDevice:
        flow = create_test_flow()
        stage = AuthenticatorWebAuthnStage.objects.create(name=generate_id())
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        plan = FlowPlan(flow_pk=flow.pk.hex, bindings=[binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        response = self.execute(flow, plan, host)
        self.assertEqual(response.json()["registration"]["rp"]["id"], "example.com")
        plan = self.client.session[SESSION_KEY_PLAN]
        challenge = plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE]
        response = self.execute(
            flow,
            plan,
            host,
            {
                "component": "ak-stage-authenticator-webauthn",
                "response": self.credential.registration_response(challenge),
            },
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        return WebAuthnDevice.objects.get(user=self.user)

    def validation_flow(self, device_classes=(DeviceClasses.WEBAUTHN,), **kwargs):
        flow = create_test_flow()
        stage = AuthenticatorValidateStage.objects.create(
            name=generate_id(), device_classes=list(device_classes), **kwargs
        )
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        plan = FlowPlan(flow_pk=flow.pk.hex, bindings=[binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        return flow, stage, plan

    def test_register_and_authenticate_across_brands(self):
        device = self.register("auth.example.com")
        self.assertEqual(device.rp_id, "example.com")

        flow, _, plan = self.validation_flow()
        response = self.execute(flow, plan, "login.example.com")
        challenges = response.json()["device_challenges"]
        self.assertEqual(len(challenges), 1)
        webauthn = challenges[0]["challenge"]
        self.assertEqual(webauthn["rpId"], "example.com")
        self.assertEqual([c["id"] for c in webauthn["allowCredentials"]], [device.credential_id])

        self.credential.origin = "https://login.example.com"
        plan = self.client.session[SESSION_KEY_PLAN]
        challenge = plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE]
        response = self.execute(
            flow,
            plan,
            "login.example.com",
            {"webauthn": self.credential.assertion_response(challenge)},
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_other_rp_id_not_offered(self):
        """Only WebAuthn devices for the request's RP ID are offered"""
        WebAuthnDevice.objects.create(
            user=self.user, name="old", credential_id="old", public_key="", rp_id="auth.example.com"
        )
        current = WebAuthnDevice.objects.create(
            user=self.user, name="new", credential_id="new", public_key="", rp_id="example.com"
        )
        flow, _, plan = self.validation_flow()
        response = self.execute(flow, plan, "auth.example.com")
        challenges = response.json()["device_challenges"]
        self.assertEqual([c["device_uid"] for c in challenges], [str(current.pk)])
        self.assertEqual([c["id"] for c in challenges[0]["challenge"]["allowCredentials"]], ["new"])

    def test_other_rp_id_assertion_rejected(self):
        """A credential registered under another RP ID is rejected before verification"""
        device = self.register("auth.example.com")
        device.rp_id = "auth.example.com"
        device.save()
        flow, stage, plan = self.validation_flow()
        plan.context[PLAN_CONTEXT_DEVICE_CHALLENGES] = [
            {
                "device_class": "webauthn",
                "device_uid": device.pk,
                "challenge": {},
                "last_used": None,
            }
        ]
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b"\x02" * 64
        response = self.execute(
            flow,
            plan,
            "auth.example.com",
            {"webauthn": self.credential.assertion_response(b"\x02" * 64)},
        )
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-authenticator-validate",
            response_errors={"webauthn": [{"string": "Invalid device", "code": "invalid"}]},
        )

    def test_only_other_rp_id_devices_denied(self):
        """A user whose only devices are bound to another RP ID has MFA configured, so the
        stage must neither skip nor let them enroll a new device with just a password"""
        WebAuthnDevice.objects.create(
            user=self.user, name="old", credential_id="old", public_key="", rp_id="auth.example.com"
        )
        for action in NotConfiguredAction:
            with self.subTest(action=action):
                flow, stage, plan = self.validation_flow(not_configured_action=action)
                stage.configuration_stages.set([DummyStage.objects.create(name=generate_id())])
                response = self.execute(flow, plan, "auth.example.com")
                self.assertStageResponse(
                    response,
                    flow,
                    component="ak-stage-access-denied",
                    error_message=(
                        "Your passkeys and security keys were registered for a different domain "
                        "and can't be used here. Contact your administrator."
                    ),
                )

    def test_other_device_class_still_offered(self):
        WebAuthnDevice.objects.create(
            user=self.user, name="old", credential_id="old", public_key="", rp_id="auth.example.com"
        )
        totp = TOTPDevice.objects.create(user=self.user, confirmed=True)
        flow, _, plan = self.validation_flow(
            device_classes=[DeviceClasses.WEBAUTHN, DeviceClasses.TOTP]
        )
        response = self.execute(flow, plan, "auth.example.com")
        challenges = response.json()["device_challenges"]
        self.assertEqual([c["device_uid"] for c in challenges], [str(totp.pk)])
