"""WebAuthn RP configs with related origins: one RP ID shared across registrable domains"""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection
from django.test import SimpleTestCase
from django.test.utils import CaptureQueriesContext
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
from authentik.flows.models import FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlan
from authentik.flows.tests import APIFlowTestCase
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage, DeviceClasses
from authentik.stages.authenticator_webauthn.models import (
    AuthenticatorWebAuthnStage,
    WebAuthnDevice,
    WebAuthnRPConfig,
)
from authentik.stages.authenticator_webauthn.stage import PLAN_CONTEXT_WEBAUTHN_CHALLENGE
from authentik.stages.authenticator_webauthn.tests.credentials import SoftwareCredential
from authentik.stages.authenticator_webauthn.utils import get_rp_id, validate_related_origin


class TestRelatedOriginValidation(SimpleTestCase):
    """Related origins must match the browser's serialization exactly"""

    def test_valid(self):
        for origin in [
            "https://login.company.net",
            "https://login.company.net:8443",
            "https://xn--bcher-kva.example",
        ]:
            with self.subTest(origin=origin):
                validate_related_origin(origin)

    def test_invalid(self):
        for origin in [
            "",
            "login.company.net",
            "http://login.company.net",
            "https://login.company.net/",
            "https://login.company.net/path",
            "https://login.company.net?query",
            "https://login.company.net:443",
            "https://Login.company.net",
            "https://*.company.net",
            "https://user@login.company.net",
            "https://192.0.2.1",
            "https://login.company.net:notaport",
            "android:apk-key-hash:abc",
            "https://[login.company.net",
            "https://b\u00fccher.example",
            "https://\u2100.com",
        ]:
            with self.subTest(origin=origin), self.assertRaises(DjangoValidationError):
                validate_related_origin(origin)


class TestRelatedOriginsAPI(APIFlowTestCase):
    """Brand and config validation"""

    def setUp(self):
        self.client.force_login(create_test_admin_user())
        self.config = WebAuthnRPConfig.objects.create(
            name=generate_id(), rp_id="company.com", origins=["https://login.company.net"]
        )

    def test_brand_on_related_origin(self):
        for domain, valid in [
            ("login.company.net", True),
            ("login.company.net:8443", False),
            ("other.company.net", False),
        ]:
            with self.subTest(domain=domain):
                response = self.client.post(
                    reverse("authentik_api:brand-list"),
                    data={"domain": domain, "webauthn_rp_config": self.config.pk},
                )
                self.assertEqual(response.status_code, 201 if valid else 400, response.content)

    def test_removing_used_origin(self):
        """An origin a brand depends on can't be removed while the brand uses the config"""
        Brand.objects.create(domain="Login.Company.net", webauthn_rp_config=self.config)
        url = reverse(
            "authentik_api:webauthnrpconfig-detail", kwargs={"pk": self.config.rp_config_uuid}
        )
        response = self.client.patch(url, data={"origins": []}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("https://login.company.net", response.json()["origins"][0])
        response = self.client.patch(
            url,
            data={"origins": ["https://login.company.net", "https://sso.company.org"]},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)

    def test_default_brand(self):
        """The default brand is validated like any other brand"""
        Brand.objects.filter(default=True).update(default=False)
        for domain, valid in [("authentik-default", False), ("login.company.net", True)]:
            with self.subTest(domain=domain):
                response = self.client.post(
                    reverse("authentik_api:brand-list"),
                    data={"domain": domain, "default": True, "webauthn_rp_config": self.config.pk},
                )
                self.assertEqual(response.status_code, 201 if valid else 400, response.content)
        url = reverse(
            "authentik_api:webauthnrpconfig-detail", kwargs={"pk": self.config.rp_config_uuid}
        )
        response = self.client.patch(url, data={"origins": []}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_invalid_origin_rejected(self):
        url = reverse(
            "authentik_api:webauthnrpconfig-detail", kwargs={"pk": self.config.rp_config_uuid}
        )
        for origin in [
            "https://login.company.net/",
            "https://[login.company.net",
            "https://b\u00fccher.example",
        ]:
            with self.subTest(origin=origin):
                response = self.client.patch(url, data={"origins": [origin]}, format="json")
                self.assertEqual(response.status_code, 400, response.content)

    def test_error_suggests_origin(self):
        """The brand error suggests the origin in the form related origins accept"""
        for domain, suggestion in [
            ("Other.Company.net", "https://other.company.net"),
            ("other.company.net:8443", "https://other.company.net:8443"),
            ("sso-default", None),
        ]:
            with self.subTest(domain=domain):
                response = self.client.post(
                    reverse("authentik_api:brand-list"),
                    data={"domain": domain, "webauthn_rp_config": self.config.pk},
                )
                self.assertEqual(response.status_code, 400)
                message = response.json()["webauthn_rp_config"][0]
                if suggestion:
                    self.assertIn(f"must list {suggestion} as a related origin", message)
                else:
                    self.assertNotIn("related origin", message)

    def test_validation_locks_config(self):
        """Assigning a brand and changing origins both lock the config, so concurrent requests
        can't each pass validation against the other's old state"""
        config_url = reverse(
            "authentik_api:webauthnrpconfig-detail", kwargs={"pk": self.config.rp_config_uuid}
        )
        requests = [
            lambda: self.client.post(
                reverse("authentik_api:brand-list"),
                data={"domain": "login.company.net", "webauthn_rp_config": self.config.pk},
            ),
            lambda: self.client.patch(
                config_url,
                data={"origins": ["https://login.company.net", "https://sso.company.org"]},
                format="json",
            ),
        ]
        for send in requests:
            with CaptureQueriesContext(connection) as queries:
                response = send()
            self.assertLess(response.status_code, 300, response.content)
            self.assertTrue(
                any(
                    "FOR UPDATE" in query["sql"] and "webauthnrpconfig" in query["sql"]
                    for query in queries.captured_queries
                )
            )


class TestRelatedOriginsRPID(APIFlowTestCase):
    """RP ID selection with related origins"""

    def setUp(self):
        self.config = WebAuthnRPConfig.objects.create(
            name=generate_id(), rp_id="company.com", origins=["https://login.company.net"]
        )

    def rp_id(self, host: str, secure=True) -> str:
        request = RequestFactory().get("/", HTTP_HOST=host, secure=secure)
        request.brand = get_brand_for_request(request)
        return get_rp_id(request)

    def test_related_origin(self):
        Brand.objects.create(domain="login.company.net", webauthn_rp_config=self.config)
        self.assertEqual(self.rp_id("login.company.net"), "company.com")
        # Not the listed origin
        self.assertEqual(self.rp_id("login.company.net", secure=False), "login.company.net")

    def test_port(self):
        """The listed origin must include the brand's port"""
        Brand.objects.create(domain="login.company.net:8443", webauthn_rp_config=self.config)
        self.assertEqual(self.rp_id("login.company.net:8443"), "login.company.net")
        WebAuthnRPConfig.objects.filter(pk=self.config.pk).update(
            origins=["https://login.company.net:8443"]
        )
        self.assertEqual(self.rp_id("login.company.net:8443"), "company.com")

    def test_default_brand(self):
        """Only the default brand's own domain gets the shared RP ID, not every host it serves"""
        Brand.objects.filter(default=True).update(default=False)
        Brand.objects.create(
            domain="login.company.net", default=True, webauthn_rp_config=self.config
        )
        self.assertEqual(self.rp_id("login.company.net"), "company.com")
        self.assertEqual(self.rp_id("other.company.net"), "other.company.net")

    def test_origin_removed(self):
        """Removing a related origin applies on the next ceremony, despite the brand cache"""
        Brand.objects.create(domain="login.company.net", webauthn_rp_config=self.config)
        self.assertEqual(self.rp_id("login.company.net"), "company.com")
        WebAuthnRPConfig.objects.filter(pk=self.config.pk).update(origins=[])
        self.assertEqual(self.rp_id("login.company.net"), "login.company.net")


class TestWellKnownWebAuthn(APIFlowTestCase):
    """The Related Origin Requests document"""

    def test_document(self):
        WebAuthnRPConfig.objects.create(
            name=generate_id(),
            rp_id="company.com",
            origins=["https://login.company.net", "https://sso.company.org"],
        )
        response = self.client.get("/.well-known/webauthn", HTTP_HOST="company.com")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertEqual(
            response.json(), {"origins": ["https://login.company.net", "https://sso.company.org"]}
        )

    def test_not_found(self):
        WebAuthnRPConfig.objects.create(name=generate_id(), rp_id="company.com")
        WebAuthnRPConfig.objects.create(
            name=generate_id(), rp_id="company.org", origins=["https://login.company.net"]
        )
        for host in ["company.com", "auth.company.org", "unknown.example"]:
            with self.subTest(host=host):
                response = self.client.get("/.well-known/webauthn", HTTP_HOST=host)
                self.assertEqual(response.status_code, 404)


class TestRelatedOriginCeremonies(APIFlowTestCase):
    """A passkey registered on the RP ID's domain works on a related origin, and the reverse"""

    def setUp(self):
        self.user = create_test_user()
        config = WebAuthnRPConfig.objects.create(
            name=generate_id(), rp_id="company.com", origins=["https://login.company.net"]
        )
        Brand.objects.create(domain="auth.company.com", webauthn_rp_config=config)
        Brand.objects.create(domain="login.company.net", webauthn_rp_config=config)

    def execute(self, flow, plan: FlowPlan, host: str, data: dict | None = None):
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        if data is None:
            return self.client.get(url, HTTP_HOST=host, secure=True)
        return self.client.post(url, data=data, HTTP_HOST=host, secure=True)

    def plan(self, stage):
        flow = create_test_flow()
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        plan = FlowPlan(flow_pk=flow.pk.hex, bindings=[binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        return flow, plan

    def test_register_on_related_origin_authenticate_on_rp_domain(self):
        credential = SoftwareCredential(
            rp_id="company.com",
            origin="https://login.company.net",
            alg=COSEAlgorithmIdentifier.ECDSA_SHA_256,
        )
        flow, plan = self.plan(AuthenticatorWebAuthnStage.objects.create(name=generate_id()))
        response = self.execute(flow, plan, "login.company.net")
        self.assertEqual(response.json()["registration"]["rp"]["id"], "company.com")
        plan = self.client.session[SESSION_KEY_PLAN]
        challenge = plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE]
        response = self.execute(
            flow,
            plan,
            "login.company.net",
            {
                "component": "ak-stage-authenticator-webauthn",
                "response": credential.registration_response(challenge),
            },
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertEqual(WebAuthnDevice.objects.get(user=self.user).rp_id, "company.com")

        credential.origin = "https://auth.company.com"
        flow, plan = self.plan(
            AuthenticatorValidateStage.objects.create(
                name=generate_id(), device_classes=[DeviceClasses.WEBAUTHN]
            )
        )
        response = self.execute(flow, plan, "auth.company.com")
        self.assertEqual(
            response.json()["device_challenges"][0]["challenge"]["rpId"], "company.com"
        )
        plan = self.client.session[SESSION_KEY_PLAN]
        challenge = plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE]
        response = self.execute(
            flow, plan, "auth.company.com", {"webauthn": credential.assertion_response(challenge)}
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_origin_must_match_request(self):
        """A response made on one related origin isn't accepted on another brand's host, even
        though both may use the RP ID: the server still expects the request's own origin"""
        credential = SoftwareCredential(
            rp_id="company.com",
            origin="https://login.company.net",
            alg=COSEAlgorithmIdentifier.ECDSA_SHA_256,
        )
        flow, plan = self.plan(AuthenticatorWebAuthnStage.objects.create(name=generate_id()))
        self.execute(flow, plan, "auth.company.com")
        plan = self.client.session[SESSION_KEY_PLAN]
        challenge = plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE]
        response = self.execute(
            flow,
            plan,
            "auth.company.com",
            {
                "component": "ak-stage-authenticator-webauthn",
                "response": credential.registration_response(challenge),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(WebAuthnDevice.objects.filter(user=self.user).exists())
