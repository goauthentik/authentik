"""identification tests"""

from json import loads
from unittest.mock import Mock, patch

from django.urls import reverse
from requests_mock import Mocker
from rest_framework.exceptions import ValidationError

from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.enterprise.tests import enterprise_test
from authentik.flows.models import FlowDesignation, FlowStageBinding
from authentik.flows.stage import PLAN_CONTEXT_PENDING_USER_IDENTIFIER
from authentik.flows.tests import APIFlowTestCase
from authentik.lib.generators import generate_id
from authentik.sources.oauth.models import OAuthSource
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage, DeviceClasses
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
from authentik.stages.captcha.models import CaptchaStage
from authentik.stages.captcha.stage import (
    PLAN_CONTEXT_CAPTCHA_PRIVATE_KEY,
    PLAN_CONTEXT_CAPTCHA_SITE_KEY,
)
from authentik.stages.captcha.tests import RECAPTCHA_PRIVATE_KEY, RECAPTCHA_PUBLIC_KEY
from authentik.stages.identification.api import IdentificationStageSerializer
from authentik.stages.identification.models import IdentificationStage, UserFields
from authentik.stages.password import BACKEND_INBUILT
from authentik.stages.password.models import PasswordDevice, PasswordStage


class TestIdentificationStagePasskey(APIFlowTestCase):
    """Passkey authentication tests"""

    def setUp(self):
        super().setUp()
        self.user = create_test_admin_user()
        self.flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        self.webauthn_stage = AuthenticatorValidateStage.objects.create(
            name="webauthn-validate",
            device_classes=[DeviceClasses.WEBAUTHN],
        )
        self.stage = IdentificationStage.objects.create(
            name="identification",
            user_fields=[UserFields.E_MAIL],
            webauthn_stage=self.webauthn_stage,
        )
        FlowStageBinding.objects.create(target=self.flow, stage=self.stage, order=0)
        self.device = WebAuthnDevice.objects.create(
            user=self.user,
            name="Test Passkey",
            credential_id="test-credential-id",
            public_key="test-public-key",
            sign_count=0,
            rp_id="testserver",
        )

    def test_passkey_auth_success(self):
        """Test passkey sets device, user, backend and updates last_used"""
        # Get challenge to initialize session
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        self.client.get(url)

        with patch(
            "authentik.stages.identification.stage.validate_challenge_webauthn",
            return_value=self.device,
        ):
            response = self.client.post(
                url, {"passkey": {"id": "test"}}, content_type="application/json"
            )

        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        # Verify device last_used was updated
        self.device.refresh_from_db()
        self.assertIsNotNone(self.device.last_used)

    def test_passkey_auth_other_user_logged_in(self):
        """Test passkey login of a user while another user is still logged in
        (e.g. re-authentication with prompt=login)"""
        self.client.force_login(create_test_admin_user())
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        self.client.get(url)

        with (
            patch(
                "authentik.stages.authenticator_validate.challenge."
                "parse_authentication_credential_json",
                return_value=Mock(id=self.device.credential_id),
            ),
            patch(
                "authentik.stages.authenticator_validate.challenge.verify_authentication_response",
                return_value=Mock(new_sign_count=1),
            ),
        ):
            response = self.client.post(
                url, {"passkey": {"id": "test"}}, content_type="application/json"
            )

        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.device.refresh_from_db()
        self.assertEqual(self.device.sign_count, 1)

    def test_passkey_auth_after_unknown_identifier(self):
        """Test passkey login after an identifier that doesn't match any user was submitted
        in the same flow"""
        self.stage.pretend_user_exists = False
        self.stage.save()
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        self.client.get(url)
        response = self.client.post(url, {"uid_field": generate_id()})
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-identification",
            response_errors={
                "non_field_errors": [{"string": "Failed to authenticate.", "code": "invalid"}]
            },
        )

        with (
            patch(
                "authentik.stages.authenticator_validate.challenge."
                "parse_authentication_credential_json",
                return_value=Mock(id=self.device.credential_id),
            ),
            patch(
                "authentik.stages.authenticator_validate.challenge.verify_authentication_response",
                return_value=Mock(new_sign_count=1),
            ),
        ):
            response = self.client.post(
                url, {"passkey": {"id": "test"}}, content_type="application/json"
            )

        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.device.refresh_from_db()
        self.assertEqual(self.device.sign_count, 1)

    def test_passkey_challenge_disabled(self):
        """Test that passkey challenge is not included when webauthn_stage is not set"""
        self.stage.webauthn_stage = None
        self.stage.save()
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNone(data.get("passkey_challenge"))

    def test_passkey_challenge_enabled(self):
        """Test that passkey challenge is included when webauthn_stage is set"""
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNotNone(data.get("passkey_challenge"))
        passkey_challenge = data["passkey_challenge"]
        self.assertIn("challenge", passkey_challenge)
        self.assertIn("rpId", passkey_challenge)
        self.assertEqual(passkey_challenge["allowCredentials"], [])

    def test_passkey_challenge_generation(self):
        """Test passkey challenge is generated correctly"""
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIsNotNone(data.get("passkey_challenge"))

    def test_passkey_no_uid_field_required(self):
        """Test that uid_field is not required when passkey is provided"""
        # Get the challenge first to set up the session
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertEqual(response.status_code, 200)

        # Submit without uid_field but with passkey (invalid passkey will fail validation)
        form_data = {
            "passkey": {
                "id": "invalid",
                "rawId": "invalid",
                "type": "public-key",
                "response": {
                    "clientDataJSON": "invalid",
                    "authenticatorData": "invalid",
                    "signature": "invalid",
                },
            }
        }
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        response = self.client.post(url, form_data, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertIn("response_errors", data)
        errors = data.get("response_errors", {})
        self.assertNotIn("uid_field", errors)


class TestIdentificationStage(APIFlowTestCase):
    """Identification tests"""

    def setUp(self):
        super().setUp()
        self.user = create_test_admin_user()

        # OAuthSource for the login view
        self.source = OAuthSource.objects.create(name=generate_id(), slug=generate_id())

        self.flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        self.stage = IdentificationStage.objects.create(
            name="identification",
            user_fields=[UserFields.E_MAIL],
            pretend_user_exists=False,
        )
        self.stage.sources.set([self.source])
        self.stage.save()
        FlowStageBinding.objects.create(
            target=self.flow,
            stage=self.stage,
            order=0,
        )

    def test_valid_render(self):
        """Test that View renders correctly"""
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertEqual(response.status_code, 200)

    def test_source_icon_themed_urls(self):
        """Test themed icon URLs of login sources"""
        sources = [
            # Built-in default icon
            OAuthSource(provider_type="github"),
            # Built-in icon picked in the file picker
            OAuthSource(icon="/static/authentik/sources/github/%(theme)s.svg"),
            OAuthSource(icon="https://example.com/logo-%(theme)s.svg"),
            OAuthSource(icon="https://example.com/logo.png"),
        ]
        for idx, source in enumerate(sources):
            source.name = f"{idx}-{generate_id()}"
            source.slug = generate_id()
            source.save()
        self.stage.sources.set(sources)

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertEqual(
            [source["icon_themed_urls"] for source in loads(response.content)["sources"]],
            [
                # Default icons are relative, like their icon_url
                {
                    "light": "/static/authentik/sources/github/light.svg",
                    "dark": "/static/authentik/sources/github/dark.svg",
                },
                {
                    "light": "http://testserver/static/authentik/sources/github/light.svg",
                    "dark": "http://testserver/static/authentik/sources/github/dark.svg",
                },
                {
                    "light": "https://example.com/logo-light.svg",
                    "dark": "https://example.com/logo-dark.svg",
                },
                None,
            ],
        )

    def test_valid_with_email(self):
        """Test with valid email, check that URL redirects back to itself"""
        form_data = {"uid_field": self.user.email}
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        response = self.client.post(url, form_data)
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_valid_with_password(self):
        """Test with valid email and password in single step"""
        pw_stage = PasswordStage.objects.create(name="password", backends=[BACKEND_INBUILT])
        self.stage.password_stage = pw_stage
        self.stage.save()
        form_data = {"uid_field": self.user.email, "password": self.user.username}
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        response = self.client.post(url, form_data)
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_invalid_with_password(self):
        """Test with valid email and invalid password in single step"""
        pw_stage = PasswordStage.objects.create(name="password", backends=[BACKEND_INBUILT])
        self.stage.password_stage = pw_stage
        self.stage.save()
        form_data = {
            "uid_field": self.user.email,
            "password": self.user.username + "test",
        }
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        response = self.client.post(url, form_data)
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-identification",
            password_fields=True,
            primary_action="Log in",
            response_errors={
                "non_field_errors": [{"code": "invalid", "string": "Failed to authenticate."}]
            },
            sources=[
                {
                    "challenge": {
                        "component": "xak-flow-redirect",
                        "to": f"/source/oauth/login/{self.source.slug}/",
                        "final_redirect": False,
                    },
                    "icon_url": "/static/authentik/sources/default/light.svg",
                    "icon_themed_urls": {
                        "light": "/static/authentik/sources/default/light.svg",
                        "dark": "/static/authentik/sources/default/dark.svg",
                    },
                    "name": self.source.name,
                    "promoted": False,
                }
            ],
            show_source_labels=False,
            user_fields=["email"],
        )

    @enterprise_test()
    def test_invalid_with_password_lockout(self):
        """Test lockout applies to a password embedded in identification"""
        pw_stage = PasswordStage.objects.create(
            name="password-lockout",
            backends=[BACKEND_INBUILT],
            failed_attempts_before_lockout=2,
            last_attempt_warning_message="One attempt remains.",
            lockout_message="Password locked.",
        )
        self.stage.password_stage = pw_stage
        self.stage.save(update_fields=("password_stage",))
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        form_data = {
            "uid_field": self.user.email,
            "password": self.user.username + "test",
        }

        response = self.client.post(url, form_data)
        self.assertEqual(
            response.json()["response_errors"]["non_field_errors"][0]["string"],
            "One attempt remains.",
        )

        response = self.client.post(url, form_data)
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-access-denied",
            error_message="Password locked.",
        )
        self.assertTrue(PasswordDevice.objects.get(user=self.user).locked)

    def test_invalid_with_password_pretend(self):
        """Test with invalid email and invalid password in single step (with pretend_user_exists)"""
        self.stage.pretend_user_exists = True
        pw_stage = PasswordStage.objects.create(name="password", backends=[BACKEND_INBUILT])
        self.stage.password_stage = pw_stage
        self.stage.save()
        form_data = {
            "uid_field": self.user.email + "test",
            "password": self.user.username + "test",
        }
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        response = self.client.post(url, form_data)
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-identification",
            password_fields=True,
            primary_action="Log in",
            response_errors={
                "non_field_errors": [{"code": "invalid", "string": "Failed to authenticate."}]
            },
            sources=[
                {
                    "challenge": {
                        "component": "xak-flow-redirect",
                        "to": f"/source/oauth/login/{self.source.slug}/",
                        "final_redirect": False,
                    },
                    "icon_url": "/static/authentik/sources/default/light.svg",
                    "icon_themed_urls": {
                        "light": "/static/authentik/sources/default/light.svg",
                        "dark": "/static/authentik/sources/default/dark.svg",
                    },
                    "name": self.source.name,
                    "promoted": False,
                }
            ],
            show_source_labels=False,
            user_fields=["email"],
        )

    @Mocker()
    def test_valid_with_captcha(self, mock: Mocker):
        """Test with valid email and captcha token in single step"""
        mock.post(
            "https://www.recaptcha.net/recaptcha/api/siteverify",
            json={
                "success": True,
                "score": 0.5,
            },
        )

        captcha_stage = CaptchaStage.objects.create(
            name="captcha",
            public_key=RECAPTCHA_PUBLIC_KEY,
            private_key=RECAPTCHA_PRIVATE_KEY,
        )
        self.stage.captcha_stage = captcha_stage
        self.stage.save()

        form_data = {"uid_field": self.user.email, "captcha_token": "PASSED"}
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        response = self.client.post(url, form_data)
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    @Mocker()
    def test_valid_with_captcha_override(self, mock: Mocker):
        """Test embedded captcha with overridden site and private keys"""
        mock.post(
            "https://www.recaptcha.net/recaptcha/api/siteverify",
            json={
                "success": True,
                "score": 0.5,
            },
        )
        configured_site_key = generate_id()
        captcha_stage = CaptchaStage.objects.create(
            name="captcha",
            public_key=configured_site_key,
            private_key=generate_id(),
        )
        self.stage.captcha_stage = captcha_stage
        self.stage.save()
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})

        response = self.client.get(url)
        challenge = self.assertStageResponse(response, self.flow)
        self.assertEqual(challenge["captcha_stage"]["site_key"], configured_site_key)

        site_key = generate_id()
        private_key = generate_id()
        plan = self.get_flow_plan()
        plan.context.update(
            {
                PLAN_CONTEXT_CAPTCHA_SITE_KEY: site_key,
                PLAN_CONTEXT_CAPTCHA_PRIVATE_KEY: private_key,
            }
        )
        self.set_flow_plan(plan)

        response = self.client.get(url)
        challenge = self.assertStageResponse(response, self.flow)
        self.assertEqual(challenge["captcha_stage"]["site_key"], site_key)

        response = self.client.post(
            url,
            {"uid_field": self.user.email, "captcha_token": "PASSED"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertIn(private_key, mock.request_history[0].text)

    @Mocker()
    def test_invalid_with_captcha(self, mock: Mocker):
        """Test with valid email and invalid captcha token in single step"""
        mock.post(
            "https://www.recaptcha.net/recaptcha/api/siteverify",
            json={
                "success": False,
                "score": 0.5,
            },
        )

        captcha_stage = CaptchaStage.objects.create(
            name="captcha",
            public_key=RECAPTCHA_PUBLIC_KEY,
            private_key=RECAPTCHA_PRIVATE_KEY,
        )

        self.stage.captcha_stage = captcha_stage
        self.stage.save()

        form_data = {
            "uid_field": self.user.email,
            "captcha_token": "FAILED",
        }
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        response = self.client.post(url, form_data)
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-identification",
            password_fields=False,
            primary_action="Log in",
            response_errors={
                "non_field_errors": [{"code": "invalid", "string": "Failed to authenticate."}]
            },
            sources=[
                {
                    "challenge": {
                        "component": "xak-flow-redirect",
                        "to": f"/source/oauth/login/{self.source.slug}/",
                        "final_redirect": False,
                    },
                    "icon_url": "/static/authentik/sources/default/light.svg",
                    "icon_themed_urls": {
                        "light": "/static/authentik/sources/default/light.svg",
                        "dark": "/static/authentik/sources/default/dark.svg",
                    },
                    "name": self.source.name,
                    "promoted": False,
                }
            ],
            show_source_labels=False,
            user_fields=["email"],
        )

    @Mocker()
    def test_invalid_with_captcha_retriable(self, mock: Mocker):
        """Test with valid email and invalid captcha token in single step"""
        mock.post(
            "https://www.recaptcha.net/recaptcha/api/siteverify",
            json={
                "success": False,
                "score": 0.5,
                "error-codes": ["timeout-or-duplicate"],
            },
        )

        captcha_stage = CaptchaStage.objects.create(
            name="captcha",
            public_key=RECAPTCHA_PUBLIC_KEY,
            private_key=RECAPTCHA_PRIVATE_KEY,
        )

        self.stage.captcha_stage = captcha_stage
        self.stage.save()

        form_data = {
            "uid_field": self.user.email,
            "captcha_token": "FAILED",
        }
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        response = self.client.post(url, form_data)
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-identification",
            password_fields=False,
            primary_action="Log in",
            response_errors={
                "non_field_errors": [
                    {
                        "code": "invalid",
                        "string": "Failed to authenticate.",
                    }
                ]
            },
            sources=[
                {
                    "challenge": {
                        "component": "xak-flow-redirect",
                        "to": f"/source/oauth/login/{self.source.slug}/",
                        "final_redirect": False,
                    },
                    "icon_url": "/static/authentik/sources/default/light.svg",
                    "icon_themed_urls": {
                        "light": "/static/authentik/sources/default/light.svg",
                        "dark": "/static/authentik/sources/default/dark.svg",
                    },
                    "name": self.source.name,
                    "promoted": False,
                }
            ],
            show_source_labels=False,
            user_fields=["email"],
        )

    def test_invalid_with_username(self):
        """Test invalid with username (user exists but stage only allows email)"""
        form_data = {"uid_field": self.user.username}
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            form_data,
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-identification",
            response_errors={
                "non_field_errors": [{"string": "Failed to authenticate.", "code": "invalid"}]
            },
        )

    def test_invalid_with_username_pretend(self):
        """Test invalid with username (user exists but stage only allows email)"""
        self.stage.pretend_user_exists = True
        self.stage.save()
        form_data = {"uid_field": self.user.username}
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            form_data,
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_invalid_no_fields(self):
        """Test invalid with username (no user fields are enabled)"""
        self.stage.user_fields = []
        self.stage.save()
        form_data = {"uid_field": self.user.username}
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            form_data,
        )
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-identification",
            password_fields=False,
            primary_action="Log in",
            response_errors={
                "non_field_errors": [{"code": "invalid", "string": "Failed to authenticate."}]
            },
            show_source_labels=False,
            sources=[
                {
                    "challenge": {
                        "component": "xak-flow-redirect",
                        "to": f"/source/oauth/login/{self.source.slug}/",
                        "final_redirect": False,
                    },
                    "icon_url": "/static/authentik/sources/default/light.svg",
                    "icon_themed_urls": {
                        "light": "/static/authentik/sources/default/light.svg",
                        "dark": "/static/authentik/sources/default/dark.svg",
                    },
                    "name": self.source.name,
                    "promoted": False,
                }
            ],
            user_fields=[],
        )

    def test_invalid_with_invalid_email(self):
        """Test with invalid email (user doesn't exist) -> Will return to login form"""
        form_data = {"uid_field": self.user.email + "test"}
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            form_data,
        )
        self.assertEqual(response.status_code, 200)

    def test_enrollment_flow(self):
        """Test that enrollment flow is linked correctly"""
        flow = create_test_flow()
        self.stage.enrollment_flow = flow
        self.stage.save()
        FlowStageBinding.objects.create(
            target=flow,
            stage=self.stage,
            order=0,
        )

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-identification",
            user_fields=["email"],
            password_fields=False,
            enroll_url=reverse(
                "authentik_core:if-flow",
                kwargs={"flow_slug": flow.slug},
            ),
            show_source_labels=False,
            primary_action="Log in",
            sources=[
                {
                    "icon_url": "/static/authentik/sources/default/light.svg",
                    "icon_themed_urls": {
                        "light": "/static/authentik/sources/default/light.svg",
                        "dark": "/static/authentik/sources/default/dark.svg",
                    },
                    "name": self.source.name,
                    "challenge": {
                        "component": "xak-flow-redirect",
                        "to": f"/source/oauth/login/{self.source.slug}/",
                        "final_redirect": False,
                    },
                    "promoted": False,
                }
            ],
        )

    def test_link_recovery_flow(self):
        """Test that recovery flow is linked correctly"""
        flow = create_test_flow()
        self.stage.recovery_flow = flow
        self.stage.save()
        FlowStageBinding.objects.create(
            target=flow,
            stage=self.stage,
            order=0,
        )
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-identification",
            user_fields=["email"],
            password_fields=False,
            recovery_url=reverse(
                "authentik_core:if-flow",
                kwargs={"flow_slug": flow.slug},
            ),
            show_source_labels=False,
            primary_action="Log in",
            sources=[
                {
                    "challenge": {
                        "component": "xak-flow-redirect",
                        "to": f"/source/oauth/login/{self.source.slug}/",
                        "final_redirect": False,
                    },
                    "icon_url": "/static/authentik/sources/default/light.svg",
                    "icon_themed_urls": {
                        "light": "/static/authentik/sources/default/light.svg",
                        "dark": "/static/authentik/sources/default/dark.svg",
                    },
                    "name": self.source.name,
                    "promoted": False,
                }
            ],
        )

    def test_recovery_flow_invalid_user(self):
        """Test that an invalid user can proceed in a recovery flow"""
        self.flow.designation = FlowDesignation.RECOVERY
        self.flow.save()
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
        )
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-identification",
            user_fields=["email"],
            password_fields=False,
            show_source_labels=False,
            primary_action="Continue",
            sources=[
                {
                    "challenge": {
                        "component": "xak-flow-redirect",
                        "to": f"/source/oauth/login/{self.source.slug}/",
                        "final_redirect": False,
                    },
                    "icon_url": "/static/authentik/sources/default/light.svg",
                    "icon_themed_urls": {
                        "light": "/static/authentik/sources/default/light.svg",
                        "dark": "/static/authentik/sources/default/dark.svg",
                    },
                    "name": self.source.name,
                    "promoted": False,
                }
            ],
        )
        form_data = {"uid_field": generate_id()}
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        response = self.client.post(url, form_data)
        self.assertEqual(response.status_code, 200)

    def test_related_flow_query(self):
        """Related flow URLs only contain the query parameters the flow was started with"""
        flow = create_test_flow()
        self.stage.enrollment_flow = flow
        self.stage.recovery_flow = flow
        self.stage.passwordless_flow = flow
        self.stage.save()
        flow_url = reverse("authentik_core:if-flow", kwargs={"flow_slug": flow.slug})

        for query, expected in (("", flow_url), ("foo=bar", f"{flow_url}?foo=bar")):
            with self.subTest(query=query):
                response = self.client.get(
                    reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
                    # The web UI always sends `query`, even when it's empty
                    data={"query": query},
                )
                self.assertStageResponse(
                    response,
                    self.flow,
                    enroll_url=expected,
                    recovery_url=expected,
                    passwordless_url=expected,
                )

    def test_api_validate(self):
        """Test API validation"""
        self.assertTrue(
            IdentificationStageSerializer(
                data={
                    "name": generate_id(),
                    "user_fields": [UserFields.E_MAIL, UserFields.USERNAME],
                }
            ).is_valid(raise_exception=True)
        )
        with self.assertRaises(ValidationError):
            IdentificationStageSerializer(
                data={
                    "name": generate_id(),
                    "user_fields": [],
                    "sources": [],
                }
            ).is_valid(raise_exception=True)

    def test_prefill(self):
        """Username prefill from existing flow context"""
        pw_stage = PasswordStage.objects.create(name=generate_id(), backends=[BACKEND_INBUILT])
        self.stage.password_stage = pw_stage
        self.stage.save()

        self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        plan = self.get_flow_plan()
        plan.context[PLAN_CONTEXT_PENDING_USER_IDENTIFIER] = "foo"
        self.set_flow_plan(plan)
        with self.assertFlowFinishes() as plan:
            response = self.client.get(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
            )
            self.assertEqual(response.status_code, 200)
            self.assertStageResponse(
                response,
                self.flow,
                component="ak-stage-identification",
                pending_user_identifier="foo",
            )

    def test_prefill_simple(self):
        """Username prefill from existing flow context"""
        self.stage.pretend_user_exists = True
        self.stage.save()

        self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        plan = self.get_flow_plan()
        plan.context[PLAN_CONTEXT_PENDING_USER_IDENTIFIER] = "foo"
        self.set_flow_plan(plan)
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
