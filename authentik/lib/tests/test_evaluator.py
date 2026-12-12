"""Test Evaluator base functions"""

from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from django.test import RequestFactory, TestCase
from django.urls import reverse
from jwt import decode
from webauthn.helpers.bytes_to_base64url import bytes_to_base64url

from authentik.blueprints.tests import apply_blueprint
from authentik.brands.models import Brand
from authentik.core.tests.utils import create_test_admin_user, create_test_flow, create_test_user
from authentik.events.models import Event
from authentik.lib.expression.evaluator import BaseEvaluator
from authentik.lib.generators import generate_id
from authentik.policies.expression.evaluator import PolicyEvaluator
from authentik.policies.types import PolicyRequest
from authentik.providers.oauth2.models import OAuth2Provider, ScopeMapping
from authentik.stages.authenticator_totp.models import TOTPDevice
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice, WebAuthnRPConfig


class TestEvaluator(TestCase):
    """Test Evaluator base functions"""

    def test_expr_regex_match(self):
        """Test expr_regex_match"""
        self.assertFalse(BaseEvaluator.expr_regex_match("foo", "bar"))
        self.assertTrue(BaseEvaluator.expr_regex_match("foo", "foo"))

    def test_expr_regex_replace(self):
        """Test expr_regex_replace"""
        self.assertEqual(BaseEvaluator.expr_regex_replace("foo", "o", "a"), "faa")

    def test_expr_user_by(self):
        """Test expr_user_by"""
        user = create_test_admin_user()
        self.assertIsNotNone(BaseEvaluator.expr_user_by(username=user.username))
        self.assertIsNone(BaseEvaluator.expr_user_by(username="bar"))
        self.assertIsNone(BaseEvaluator.expr_user_by(foo="bar"))

    def test_expr_is_group_member(self):
        """Test expr_is_group_member"""
        self.assertFalse(BaseEvaluator.expr_is_group_member(create_test_admin_user(), name="test"))

    def test_expr_obj_attr(self):
        """Test expr_obj_attr"""
        user = create_test_user()
        user.attributes = {"locale": "en-US"}

        self.assertEqual(BaseEvaluator.expr_obj_attr(user, "locale", "en-GB"), "en-US")
        self.assertEqual(BaseEvaluator.expr_obj_attr(user, "missing", "username"), user.username)
        self.assertEqual(BaseEvaluator.expr_obj_attr(user, "missing", "en-GB"), "en-GB")
        self.assertEqual(BaseEvaluator.expr_obj_attr(user, "missing", ""), "")
        self.assertIsNone(BaseEvaluator.expr_obj_attr(user, "missing"))

    def test_expr_event_create(self):
        """Test expr_event_create"""
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {
            "foo": "bar",
        }
        evaluator.evaluate("ak_create_event('foo', bar='baz')")
        event = Event.objects.filter(action="custom_foo").first()
        self.assertIsNotNone(event)
        self.assertEqual(event.context, {"bar": "baz", "foo": "bar"})

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_expr_create_jwt(self):
        """Test expr_create_jwt"""
        rf = RequestFactory()
        user = create_test_user()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-email",
                    "goauthentik.io/providers/oauth2/scope-profile",
                ]
            )
        )
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {
            "http_request": rf.get(reverse("authentik_core:root-redirect")),
            "user": user,
            "provider": provider.name,
        }
        jwt = evaluator.evaluate(
            "return ak_create_jwt(user, provider, ['openid', 'email', 'profile'])"
        )
        decoded = decode(
            jwt, provider.client_secret, algorithms=["HS256"], audience=provider.client_id
        )
        self.assertEqual(decoded["preferred_username"], user.username)

    def test_expr_create_jwt_raw(self):
        """Test expr_create_jwt_raw"""
        rf = RequestFactory()
        user = create_test_user()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
        )
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {
            "http_request": rf.get(reverse("authentik_core:root-redirect")),
            "user": user,
            "provider": provider.name,
        }
        jwt = evaluator.evaluate("return ak_create_jwt_raw(provider, foo='bar')")
        decoded = decode(
            jwt, provider.client_secret, algorithms=["HS256"], audience=provider.client_id
        )
        self.assertEqual(decoded["foo"], "bar")

    @patch("authentik.stages.email.tasks.send_mails")
    def test_expr_send_email_with_body(self, mock_send_mails):
        """Test ak_send_email with body parameter"""
        user = create_test_user()
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {"user": user}

        # Test sending email with body
        result = evaluator.evaluate(
            "return ak_send_email('test@example.com', 'Test Subject', body='Test Body')"
        )

        self.assertTrue(result)
        mock_send_mails.assert_called_once()

        # Verify the call arguments - send_mails is called with (stage, message)
        args, kwargs = mock_send_mails.call_args
        stage, message = args

        # Check that global settings are used (stage is None)
        self.assertIsNone(stage)

        # Check message properties
        self.assertEqual(message.subject, "Test Subject")
        self.assertEqual(message.to, ["test@example.com"])
        self.assertEqual(message.body, "Test Body")

    @patch("authentik.stages.email.tasks.send_mails")
    def test_expr_send_email_with_named_recipients(self, mock_send_mails):
        """Test ak_send_email keeps recipient names"""
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {}

        result = evaluator.evaluate(
            "return ak_send_email("
            "[('John Doe', 'john@example.com'), 'Jane Doe <jane@example.com>'], "
            "'Test Subject', body='Test Body', cc=('Manager', 'manager@example.com'))"
        )

        self.assertTrue(result)
        mock_send_mails.assert_called_once()
        _, message = mock_send_mails.call_args.args
        self.assertEqual(message.to, ["John Doe <john@example.com>", "Jane Doe <jane@example.com>"])
        self.assertEqual(message.cc, ["Manager <manager@example.com>"])

    @patch("authentik.stages.email.tasks.send_mails")
    def test_expr_send_email_with_template(self, mock_send_mails):
        """Test ak_send_email with template parameter"""
        user = create_test_user()
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {"user": user}

        # Test sending email with template
        result = evaluator.evaluate(
            "return ak_send_email('test@example.com', 'Test Subject', "
            "template='email/password_reset.html')"
        )

        self.assertTrue(result)
        mock_send_mails.assert_called_once()

    def test_expr_send_email_validation_errors(self):
        """Test ak_send_email validation errors"""
        evaluator = BaseEvaluator(generate_id())

        # Test error when both body and template are provided
        with self.assertRaises(ValueError) as cm:
            evaluator.evaluate(
                "return ak_send_email('test@example.com', 'Test', "
                "body='Body', template='template.html')"
            )
        self.assertIn("mutually exclusive", str(cm.exception))

        # Test error when neither body nor template are provided
        with self.assertRaises(ValueError) as cm:
            evaluator.evaluate("return ak_send_email('test@example.com', 'Test')")
        self.assertIn("Either body or template parameter must be provided", str(cm.exception))

    @patch("authentik.stages.email.tasks.send_mails")
    def test_expr_send_email_with_custom_stage(self, mock_send_mails):
        """Test ak_send_email with custom EmailStage"""
        from authentik.stages.email.models import EmailStage

        user = create_test_user()
        custom_stage = EmailStage(
            name="custom-stage", use_global_settings=False, from_address="custom@example.com"
        )

        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {"user": user, "custom_stage": custom_stage}

        # Test sending email with custom stage
        result = evaluator.evaluate(
            "return ak_send_email('test@example.com', 'Test Subject', "
            "body='Test Body', stage=custom_stage)"
        )

        self.assertTrue(result)
        mock_send_mails.assert_called_once()

        # Verify the custom stage was used
        args, kwargs = mock_send_mails.call_args
        stage, message = args

        self.assertEqual(stage, custom_stage)
        self.assertFalse(stage.use_global_settings)

    @patch("authentik.stages.email.tasks.send_mails")
    def test_expr_send_email_with_context(self, mock_send_mails):
        """Test ak_send_email with custom context parameter"""
        user = create_test_user()
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {
            "user": user,
            "request_id": "123",
            "expires": datetime(year=2026, month=1, day=1),
        }

        # Test sending email with template and custom context
        result = evaluator.evaluate(
            "return ak_send_email('test@example.com', 'Test Subject', "
            "template='email/password_reset.html', "
            "context={'url': 'http://localhost', 'expires': expires})"
        )

        self.assertTrue(result)
        mock_send_mails.assert_called_once()

        # Verify the call arguments - send_mails is called with (stage, message)
        args, kwargs = mock_send_mails.call_args
        stage, message = args

        # Check that global settings are used (stage is None)
        self.assertIsNone(stage)

        self.assertEqual(message.subject, "Test Subject")
        self.assertEqual(message.to, ["test@example.com"])
        self.assertIn("minutes", message.body)
        self.assertIn("http://localhost", message.body)

    @patch("authentik.stages.email.tasks.send_mails")
    def test_expr_send_email_multiple_addresses(self, mock_send_mails):
        """Test ak_send_email with multiple email addresses"""
        user = create_test_user()
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {"user": user}

        # Test sending email to multiple addresses
        result = evaluator.evaluate(
            "return ak_send_email(['user1@example.com', 'user2@example.com'], "
            "'Test Subject', body='Test Body')"
        )

        self.assertTrue(result)
        mock_send_mails.assert_called_once()

        # Verify the call arguments - send_mails is called with (stage, message)
        args, kwargs = mock_send_mails.call_args
        stage, message = args

        # Check that global settings are used (stage is None)
        self.assertIsNone(stage)

        # Check message properties - should have multiple recipients
        self.assertEqual(message.subject, "Test Subject")
        self.assertEqual(message.to, ["user1@example.com", "user2@example.com"])
        self.assertEqual(message.body, "Test Body")

    def test_expr_send_email_multiple_addresses_validation(self):
        """Test ak_send_email validation with multiple addresses"""
        evaluator = BaseEvaluator(generate_id())

        # Test error when empty list is provided
        with self.assertRaises(ValueError) as cm:
            evaluator.evaluate("return ak_send_email([], 'Test', body='Body')")
        self.assertIn("Address list cannot be empty", str(cm.exception))

        # Test error when invalid type is provided
        with self.assertRaises(ValueError) as cm:
            evaluator.evaluate("return ak_send_email(123, 'Test', body='Body')")
        self.assertIn("Address must be a string", str(cm.exception))

    @patch("authentik.stages.email.tasks.send_mails")
    def test_expr_send_email_with_cc(self, mock_send_mails):
        """Test ak_send_email with CC parameter"""
        user = create_test_user()
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {"user": user}

        # Test sending email with single CC address
        result = evaluator.evaluate(
            "return ak_send_email('to@example.com', 'Test Subject', "
            "body='Test Body', cc='cc@example.com')"
        )

        self.assertTrue(result)
        mock_send_mails.assert_called_once()

        args, kwargs = mock_send_mails.call_args
        stage, message = args

        self.assertEqual(message.to, ["to@example.com"])
        self.assertEqual(message.cc, ["cc@example.com"])
        self.assertEqual(message.bcc, [])

    @patch("authentik.stages.email.tasks.send_mails")
    def test_expr_send_email_with_bcc(self, mock_send_mails):
        """Test ak_send_email with BCC parameter"""
        user = create_test_user()
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {"user": user}

        # Test sending email with single BCC address
        result = evaluator.evaluate(
            "return ak_send_email('to@example.com', 'Test Subject', "
            "body='Test Body', bcc='bcc@example.com')"
        )

        self.assertTrue(result)
        mock_send_mails.assert_called_once()

        args, kwargs = mock_send_mails.call_args
        stage, message = args

        self.assertEqual(message.to, ["to@example.com"])
        self.assertEqual(message.cc, [])
        self.assertEqual(message.bcc, ["bcc@example.com"])

    @patch("authentik.stages.email.tasks.send_mails")
    def test_expr_send_email_with_cc_and_bcc(self, mock_send_mails):
        """Test ak_send_email with both CC and BCC parameters"""
        user = create_test_user()
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {"user": user}

        # Test sending email with both CC and BCC
        result = evaluator.evaluate(
            "return ak_send_email('to@example.com', 'Test Subject', "
            "body='Test Body', cc='cc@example.com', bcc='bcc@example.com')"
        )

        self.assertTrue(result)
        mock_send_mails.assert_called_once()

        args, kwargs = mock_send_mails.call_args
        stage, message = args

        self.assertEqual(message.to, ["to@example.com"])
        self.assertEqual(message.cc, ["cc@example.com"])
        self.assertEqual(message.bcc, ["bcc@example.com"])

    @patch("authentik.stages.email.tasks.send_mails")
    def test_expr_send_email_with_multiple_cc_bcc(self, mock_send_mails):
        """Test ak_send_email with multiple CC and BCC addresses"""
        user = create_test_user()
        evaluator = BaseEvaluator(generate_id())
        evaluator._context = {"user": user}

        # Test sending email with multiple CC and BCC addresses
        result = evaluator.evaluate(
            "return ak_send_email('to@example.com', 'Test Subject', "
            "body='Test Body', "
            "cc=['cc1@example.com', 'cc2@example.com'], "
            "bcc=['bcc1@example.com', 'bcc2@example.com'])"
        )

        self.assertTrue(result)
        mock_send_mails.assert_called_once()

        args, kwargs = mock_send_mails.call_args
        stage, message = args

        self.assertEqual(message.to, ["to@example.com"])
        self.assertEqual(message.cc, ["cc1@example.com", "cc2@example.com"])
        self.assertEqual(message.bcc, ["bcc1@example.com", "bcc2@example.com"])

    def test_expr_arg_escape(self):
        """Test escaping of arguments"""
        eval = BaseEvaluator()
        eval._context = {
            'z=getattr(getattr(__import__("os"), "popen")("id > /tmp/test"), "read")()': "bar",
            "@@": "baz",
            "{{": "baz",
            "aa@@": "baz",
        }
        res = eval.evaluate("return locals()")
        self.assertEqual(
            res, {"zgetattrgetattr__import__os_popenid_tmptest_read": "bar", "aa": "baz"}
        )
        self.assertFalse(Path("/tmp/test").exists())


class TestUserHasAuthenticatorRPID(TestCase):
    """RP ID filtering for the authenticator expression helper."""

    def setUp(self):
        self.user = create_test_user()
        self.device = WebAuthnDevice.objects.create(
            user=self.user,
            name="key",
            public_key=bytes_to_base64url(b"public-key"),
            credential_id=bytes_to_base64url(b"credential"),
            rp_id="example.com",
        )
        self.has_authenticator = BaseEvaluator.expr_func_user_has_authenticator

    def test_omitted_rp_id(self):
        self.assertTrue(self.has_authenticator(self.user))
        self.assertTrue(self.has_authenticator(self.user, "webauthn"))
        self.assertFalse(self.has_authenticator(self.user, "totp"))

    def test_rp_id_filter(self):
        self.assertTrue(self.has_authenticator(self.user, webauthn_rp_id="example.com"))
        self.assertTrue(self.has_authenticator(self.user, "webauthn", webauthn_rp_id="Example.COM"))
        self.assertFalse(self.has_authenticator(self.user, webauthn_rp_id="login.example.com"))
        self.assertFalse(
            self.has_authenticator(self.user, "webauthn", webauthn_rp_id="example.net")
        )

    def test_unconfirmed_devices_are_ignored(self):
        self.device.confirmed = False
        self.device.save(update_fields=["confirmed"])
        self.assertFalse(
            self.has_authenticator(self.user, "webauthn", webauthn_rp_id="example.com")
        )

    def test_other_device_types_unaffected(self):
        TOTPDevice.objects.create(user=self.user, confirmed=True, name="totp")
        self.assertTrue(self.has_authenticator(self.user, "totp", webauthn_rp_id="example.net"))
        self.assertTrue(self.has_authenticator(self.user, webauthn_rp_id="example.net"))
        self.assertFalse(
            self.has_authenticator(self.user, "webauthn", webauthn_rp_id="example.net")
        )

    def test_expression_policy_uses_effective_rp_id(self):
        config = WebAuthnRPConfig.objects.create(name="Shared RP ID", rp_id="example.com")
        brand = Brand.objects.create(domain="login.example.com", webauthn_rp_config=config)
        policy_request = PolicyRequest(self.user)
        expression = (
            "from authentik.stages.authenticator_webauthn.utils import get_rp_id\n"
            'return ak_user_has_authenticator(request.user, "webauthn", '
            "webauthn_rp_id=get_rp_id(request.http_request))"
        )
        for host, request_brand, expected in (
            (brand.domain, brand, True),
            ("login.example.net", None, False),
        ):
            with self.subTest(host=host):
                request = RequestFactory().get("/", secure=True, HTTP_HOST=host)
                request.brand = request_brand
                policy_request.http_request = request
                evaluator = PolicyEvaluator()
                evaluator.set_policy_request(policy_request)
                self.assertIs(evaluator.evaluate(expression).passing, expected)
