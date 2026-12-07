"""WebAuthn RP configs: a fixed RP ID shared by brands under one parent domain"""

from uuid import uuid4

from django.urls import reverse
from webauthn.helpers.cose import COSEAlgorithmIdentifier

from authentik.brands.models import Brand
from authentik.brands.utils import get_brand_for_request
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
    WebAuthnDeviceType,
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

    def test_rp_id_duplicate(self):
        """The unique constraint is case-sensitive, so a differently cased duplicate is caught
        by validation rather than failing on save"""
        self.assertEqual(self.create_config("example.com").status_code, 201)
        for rp_id in ["example.com", "Example.COM"]:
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
            ("auth.example.com:9443", True),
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

    def test_default_brand_domain_covered(self):
        """The config is only used on the default brand's own domain, so that domain must be
        covered too"""
        Brand.objects.filter(default=True).update(default=False)
        config = WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="example.com")
        for domain, valid in [("authentik-default", False), ("auth.example.com", True)]:
            with self.subTest(domain=domain):
                response = self.client.post(
                    reverse("authentik_api:brand-list"),
                    data={"domain": domain, "default": True, "webauthn_rp_config": config.pk},
                )
                self.assertEqual(response.status_code, 201 if valid else 400, response.content)

    def test_delete_detaches(self):
        config = WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="example.com")
        brand = Brand.objects.create(domain="auth.example.com", webauthn_rp_config=config)
        response = self.client.delete(
            reverse("authentik_api:webauthnrpconfig-detail", kwargs={"pk": config.pk})
        )
        self.assertEqual(response.status_code, 204)
        brand.refresh_from_db()
        self.assertIsNone(brand.webauthn_rp_config)

    def test_device_rp_id(self):
        """Admins see which RP ID a device is bound to"""
        user = create_test_user()
        WebAuthnDevice.objects.create(
            user=user, name="old", credential_id="old", public_key="", rp_id="auth.example.com"
        )
        response = self.client.get(
            reverse("authentik_api:admin-device-list"), data={"user": user.pk}
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([device["rp_id"] for device in response.json()], ["auth.example.com"])


class TestGetRPID(APIFlowTestCase):
    """RP ID selection"""

    def setUp(self):
        self.config = WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="example.com")

    def rp_id(self, host: str) -> str:
        request = RequestFactory().get("/", HTTP_HOST=host)
        request.brand = get_brand_for_request(request)
        return get_rp_id(request)

    def test_without_config(self):
        Brand.objects.create(domain="auth.example.com")
        self.assertEqual(self.rp_id("auth.example.com"), "auth.example.com")
        self.assertEqual(self.rp_id("auth.example.com:9443"), "auth.example.com")

    def test_brand_domain(self):
        Brand.objects.create(domain="auth.example.com", webauthn_rp_config=self.config)
        self.assertEqual(self.rp_id("auth.example.com"), "example.com")
        self.assertEqual(self.rp_id("Auth.Example.com"), "example.com")

    def test_brand_subdomain(self):
        """A brand also serves the subdomains of its domain. The expected origin comes from the
        request's host, so a page on such a subdomain, for example one serving user content,
        must not get the shared RP ID"""
        Brand.objects.create(domain="example.com", webauthn_rp_config=self.config)
        self.assertEqual(self.rp_id("example.com"), "example.com")
        self.assertEqual(self.rp_id("evil.example.com"), "evil.example.com")

    def test_default_brand(self):
        """The default brand serves every host no other brand matches; only its own domain gets
        the shared RP ID"""
        Brand.objects.filter(default=True).update(default=False)
        Brand.objects.create(
            domain="auth.example.com", default=True, webauthn_rp_config=self.config
        )
        self.assertEqual(self.rp_id("auth.example.com"), "example.com")
        self.assertEqual(self.rp_id("evil.example.com"), "evil.example.com")
        self.assertEqual(self.rp_id("auth.example.net"), "auth.example.net")

    def test_port(self):
        """The host must match the brand's domain including the port"""
        Brand.objects.create(domain="auth.example.com", webauthn_rp_config=self.config)
        self.assertEqual(self.rp_id("auth.example.com:9443"), "auth.example.com")
        Brand.objects.create(domain="login.example.com:9443", webauthn_rp_config=self.config)
        self.assertEqual(self.rp_id("login.example.com:9443"), "example.com")

    def test_brand_read_fresh(self):
        """The brand cache can hold a stale brand; the RP ID follows the database"""
        brand = Brand.objects.create(domain="auth.example.com", webauthn_rp_config=self.config)
        self.assertEqual(self.rp_id("auth.example.com"), "example.com")
        Brand.objects.filter(pk=brand.pk).update(webauthn_rp_config=None)
        self.assertEqual(self.rp_id("auth.example.com"), "auth.example.com")
        Brand.objects.filter(pk=brand.pk).update(
            webauthn_rp_config=self.config, domain="example.com"
        )
        self.assertEqual(self.rp_id("auth.example.com"), "auth.example.com")

    def test_memoized(self):
        Brand.objects.create(domain="auth.example.com", webauthn_rp_config=self.config)
        request = RequestFactory().get("/", HTTP_HOST="auth.example.com")
        request.brand = get_brand_for_request(request)
        with self.assertNumQueries(1):
            self.assertEqual(get_rp_id(request), "example.com")
            self.assertEqual(get_rp_id(request), "example.com")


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

    def assert_relay_rejected(self, device: WebAuthnDevice, host: str):
        """A page on `host` can get an assertion for the shared RP ID from the browser, as `host`
        is under it. Relaying it to authentik with `host` as the Host header must fail."""
        flow, _, plan = self.validation_flow()
        response = self.execute(flow, plan, host)
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-access-denied",
            error_message=(
                "Your passkeys and security keys were registered for a different domain "
                "and can't be used here. Contact your administrator."
            ),
        )
        plan.context[PLAN_CONTEXT_DEVICE_CHALLENGES] = [
            {
                "device_class": "webauthn",
                "device_uid": device.pk,
                "challenge": {},
                "last_used": None,
            }
        ]
        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = b"\x02" * 64
        self.credential.origin = f"https://{host}"
        response = self.execute(
            flow, plan, host, {"webauthn": self.credential.assertion_response(b"\x02" * 64)}
        )
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-authenticator-validate",
            response_errors={"webauthn": [{"string": "Invalid device", "code": "invalid"}]},
        )

    def test_relay_from_brand_subdomain(self):
        """A brand on the RP ID's domain also serves its subdomains"""
        Brand.objects.create(domain="example.com", webauthn_rp_config=self.config)
        device = self.register("auth.example.com")
        self.assert_relay_rejected(device, "evil.example.com")

    def test_relay_from_default_brand_host(self):
        """The default brand serves every host no other brand matches"""
        Brand.objects.filter(default=True).update(default=False)
        Brand.objects.create(domain="sso.example.com", default=True, webauthn_rp_config=self.config)
        device = self.register("auth.example.com")
        self.assert_relay_rejected(device, "evil.example.com")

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

    def test_other_rp_id_disallowed_type(self):
        """A device the stage ignores for its type doesn't count as bound to another RP ID, so
        the stage's not configured action applies as before"""
        allowed = WebAuthnDeviceType.objects.create(aaguid=uuid4(), description="allowed")
        other = WebAuthnDeviceType.objects.create(aaguid=uuid4(), description="other")
        WebAuthnDevice.objects.create(
            user=self.user,
            name="old",
            credential_id="old",
            public_key="",
            rp_id="auth.example.com",
            device_type=other,
        )
        flow, stage, plan = self.validation_flow(not_configured_action=NotConfiguredAction.SKIP)
        stage.webauthn_allowed_device_types.set([allowed])
        response = self.execute(flow, plan, "auth.example.com")
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_unconfirmed_device(self):
        """Unconfirmed devices are neither offered nor accepted"""
        device = self.register("auth.example.com")
        WebAuthnDevice.objects.create(
            user=self.user,
            name="pending",
            credential_id="pending",
            public_key="",
            rp_id="example.com",
            confirmed=False,
        )
        flow, _, plan = self.validation_flow()
        response = self.execute(flow, plan, "auth.example.com")
        challenges = response.json()["device_challenges"]
        self.assertEqual(
            [c["id"] for c in challenges[0]["challenge"]["allowCredentials"]],
            [device.credential_id],
        )

        device.confirmed = False
        device.save()
        plan = self.client.session[SESSION_KEY_PLAN]
        challenge = plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE]
        response = self.execute(
            flow,
            plan,
            "auth.example.com",
            {"webauthn": self.credential.assertion_response(challenge)},
        )
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-authenticator-validate",
            response_errors={"webauthn": [{"string": "Invalid device", "code": "invalid"}]},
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
