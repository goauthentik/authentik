"""Telegram source tests"""

import hashlib
import hmac
from datetime import datetime, timedelta
from http import HTTPStatus
from json import dumps, loads
from unittest.mock import Mock

from django.test import TestCase
from django.urls import reverse
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from authentik.core.models import Group, User
from authentik.core.sources.flow_manager import PLAN_CONTEXT_SOURCE_GROUPS
from authentik.core.tests.utils import create_test_admin_user, create_test_flow, create_test_user
from authentik.flows.models import FlowDesignation, FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_REDIRECT, FlowPlan
from authentik.flows.tests import APIFlowTestCase
from authentik.flows.views.executor import NEXT_ARG_NAME, SESSION_KEY_GET, SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.sources.telegram.models import (
    TelegramSource,
    TelegramSourcePropertyMapping,
    UserTelegramSourceConnection,
)
from authentik.sources.telegram.stage import TelegramChallengeResponse
from authentik.stages.identification.models import IdentificationStage, UserFields
from authentik.stages.prompt.stage import PLAN_CONTEXT_PROMPT


class MockTelegramResponseMixin:
    def _add_hash(self, response):
        to_hash = "\n".join([f"{key}={value}" for key, value in sorted(response.items())])
        response["hash"] = hmac.new(
            hashlib.sha256(self.source.bot_token.encode("utf-8")).digest(),
            to_hash.encode("utf-8"),
            "sha256",
        ).hexdigest()

    def _make_valid_response(self):
        resp = {
            "id": "123456789",
            "first_name": "Test",
            "last_name": "User",
            "username": "testuser",
            "auth_date": str(int(datetime.now().timestamp())),
        }
        self._add_hash(resp)
        return resp

    def _make_outdated_response(self):
        resp = self._make_valid_response()
        resp["auth_date"] = str(int((datetime.now() - timedelta(days=1)).timestamp()))
        self._add_hash(resp)
        return resp


class TestTelegramSource(MockTelegramResponseMixin, TestCase):
    """Telegram Source tests"""

    def setUp(self):
        from authentik.sources.telegram.models import TelegramSource

        self.source = TelegramSource.objects.create(
            name="test",
            slug="test",
            bot_username="test_bot",
            bot_token="modern_token",  # nosec
            request_message_access=True,
            pre_authentication_flow=create_test_flow(),
        )
        self.mock_stage = Mock()
        self.mock_stage.source = self.source

    def test_ui_login_button(self):
        """Test UI login button"""
        ui_login_button = self.source.ui_login_button(None)
        self.assertIsNotNone(ui_login_button)
        self.assertEqual(ui_login_button.name, "test")
        self.assertTrue(ui_login_button.challenge.is_valid(raise_exception=True))

    def test_challenge_response(self):
        """Test correct Telegram response validation"""
        cr = TelegramChallengeResponse(data=self._make_valid_response())
        cr.stage = self.mock_stage
        self.assertTrue(cr.is_valid(raise_exception=True))

    def test_outdated_challenge_response(self):
        """Test outdated Telegram response validation"""
        cr = TelegramChallengeResponse(data=self._make_outdated_response())
        cr.stage = self.mock_stage
        with self.assertRaises(ValidationError):
            cr.is_valid(raise_exception=True)

    def test_invalid_hash_challenge_response(self):
        """Test invalid hash in Telegram response validation"""
        resp = self._make_valid_response()
        resp["hash"] = "invalid_hash"
        cr = TelegramChallengeResponse(data=resp)
        cr.stage = self.mock_stage
        with self.assertRaises(ValidationError):
            cr.is_valid(raise_exception=True)

    def test_user_base_properties(self):
        """Test user base properties"""
        cr = TelegramChallengeResponse(data=self._make_valid_response())
        cr.stage = self.mock_stage
        cr.is_valid(raise_exception=True)
        properties = self.source.get_base_user_properties(info=cr.validated_data)
        self.assertEqual(
            properties,
            {
                "username": "testuser",
                "name": "Test User",
                "email": None,
            },
        )

    def test_group_base_properties(self):
        """Test group base properties"""
        for group_id in ["group 1", "group 2"]:
            properties = self.source.get_base_group_properties(group_id=group_id)
            self.assertEqual(properties, {"name": group_id})


class TestTelegramViews(MockTelegramResponseMixin, APIFlowTestCase):
    """Test Telegram source views"""

    def setUp(self):
        super().setUp()
        from authentik.sources.telegram.models import TelegramSource

        self.pre_auth_flow = create_test_flow()

        self.source = TelegramSource.objects.create(
            name="test",
            slug="test",
            bot_username="test_bot",
            bot_token="modern_token",  # nosec
            request_message_access=True,
            enrollment_flow=create_test_flow(),
            pre_authentication_flow=self.pre_auth_flow,
        )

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

    def _make_initial_request(self):
        return self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

    def _make_start_request(self):
        return self.client.get(
            reverse("authentik_sources_telegram:start", kwargs={"source_slug": self.source.slug}),
            follow=True,
        )

    def test_start_view(self):
        """Test TelegramStartView"""
        self.assertEqual(self._make_initial_request().status_code, 200)

        response = self._make_start_request()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.redirect_chain[0][0],
            reverse("authentik_core:if-flow", kwargs={"flow_slug": self.pre_auth_flow.slug}),
        )

    def test_challenge_view(self):
        """Test TelegramLoginView"""
        self._make_initial_request()
        self._make_start_request()
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.pre_auth_flow.slug})
        get_response = self.client.get(url)
        self.assertEqual(get_response.status_code, 200)
        form_data = self._make_valid_response()
        form_data["component"] = "ak-source-telegram"
        response = self.client.post(url, form_data)
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(
            response,
            reverse(
                "authentik_core:if-flow", kwargs={"flow_slug": self.source.enrollment_flow.slug}
            ),
        )

    def test_challenge_view_preserves_next_redirect(self):
        """Regression test for #18450: completing Telegram auth must preserve the OIDC
        redirect_uri so the user returns to the application instead of /if/user/.

        Root cause: the pre_authentication_flow executor overwrites SESSION_KEY_GET with
        an empty dict (its redirect URL has no query string), losing the original next=
        parameter. The fix reads PLAN_CONTEXT_REDIRECT from the executor plan context —
        where TelegramStartView saved it before the overwrite — and restores SESSION_KEY_GET.
        """
        initial_redirect = f"http://{generate_id()}"

        self._make_initial_request()

        # Simulate SESSION_KEY_GET as set by the flow executor when the user arrives
        # from an OIDC authorization request (e.g. next=/application/o/authorize/?...).
        session = self.client.session
        session[SESSION_KEY_GET] = {NEXT_ARG_NAME: initial_redirect}
        session.save()

        # TelegramStartView reads SESSION_KEY_GET and saves it as PLAN_CONTEXT_REDIRECT
        # in the pre_authentication_flow plan, then redirects to that flow.
        self._make_start_request()

        # GET the pre_auth_flow executor. This runs FlowExecutorView.dispatch() which
        # unconditionally overwrites SESSION_KEY_GET with an empty dict (the redirect URL
        # from TelegramStartView carries no query string). PLAN_CONTEXT_REDIRECT in the
        # plan is still intact at this point.
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.pre_auth_flow.slug})
        self.client.get(url)

        form_data = self._make_valid_response()
        form_data["component"] = "ak-source-telegram"
        response = self.client.post(url, form_data)
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(
            response,
            reverse(
                "authentik_core:if-flow", kwargs={"flow_slug": self.source.enrollment_flow.slug}
            ),
        )

        # The enrollment plan must carry PLAN_CONTEXT_REDIRECT so the user eventually
        # reaches the application's callback URL rather than the default /if/user/.
        plan: FlowPlan = self.client.session.get(SESSION_KEY_PLAN)
        self.assertIsNotNone(plan)
        self.assertEqual(plan.context.get(PLAN_CONTEXT_REDIRECT), initial_redirect)

    def test_property_mapping_examples_match_real_path(self):
        """The property mapping test examples contain exactly the variables and properties
        a real login provides"""
        user_mapping = TelegramSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression=(
                'return {"groups": ["telegram-users"], "attributes": {'
                '"ctx": sorted(locals().keys()), "info": info, '
                '"properties": {k: v for k, v in properties.items() if k != "attributes"}}}'
            ),
        )
        group_mapping = TelegramSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression=(
                'return {"attributes": {"ctx": sorted(locals().keys()), "info": info, '
                '"properties": {k: v for k, v in properties.items() if k != "attributes"}}}'
            ),
        )
        self.source.user_property_mappings.add(user_mapping)
        self.source.group_property_mappings.add(group_mapping)
        examples = {
            example.object_type: example
            for example in user_mapping.get_test_examples(source=self.source)
        }
        self.assertEqual(set(examples), {User, Group})
        self.assertEqual(examples[Group].context["group_id"], "telegram-users")
        self._make_initial_request()
        self._make_start_request()
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.pre_auth_flow.slug})
        self.client.get(url)
        # Log in with the example's user info, as sent by the login widget
        form_data = {
            **examples[User].context["info"],
            "auth_date": str(int(datetime.now().timestamp())),
        }
        self._add_hash(form_data)
        form_data["component"] = "ak-source-telegram"
        response = self.client.post(url, form_data)
        self.assertEqual(response.status_code, HTTPStatus.OK)
        plan: FlowPlan = self.client.session[SESSION_KEY_PLAN]
        visible = {
            User: plan.context[PLAN_CONTEXT_PROMPT]["attributes"],
            Group: plan.context[PLAN_CONTEXT_SOURCE_GROUPS]["telegram-users"]["attributes"],
        }
        for object_type, example in examples.items():
            with self.subTest(example=str(example.name)):
                self.assertEqual(
                    set(example.context),
                    set(visible[object_type]["ctx"])
                    - {"request", "source"}
                    - TelegramSourcePropertyMapping.test_context_unavailable,
                )
                self.assertEqual(example.context["info"], visible[object_type]["info"])
                self.assertEqual(
                    example.context["properties"],
                    {**visible[object_type]["properties"], "attributes": {}},
                )

    def test_connect_user(self):
        user = create_test_user("testuser")
        user2 = create_test_user("testuser2")
        self.client.force_login(user)
        response = self.client.post(
            reverse("authentik_api:telegramsource-connect-user", args=[self.source.slug]),
            self._make_valid_response(),
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(
            UserTelegramSourceConnection.objects.filter(user=user, source=self.source).exists()
        )
        self.client.logout()
        self.client.force_login(user2)
        response = self.client.post(
            reverse("authentik_api:telegramsource-connect-user", args=[self.source.slug]),
            self._make_valid_response(),
        )
        self.assertEqual(response.status_code, 403)


class TestTelegramSourcePropertyMappingTest(APITestCase):
    """Test the property mapping test examples of Telegram sources"""

    def test_example_properties(self):
        """The example properties are the base properties the source derives from the
        example's info, using the user path of the source the mapping is tested with"""
        mapping = TelegramSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return {}"
        )
        source = TelegramSource(slug=generate_id(), user_path_template="custom/%(slug)s")
        for test_source, path in (
            (source, f"custom/{source.slug}"),
            (TelegramSource(), "goauthentik.io/sources/telegram"),
            (None, "goauthentik.io/sources/telegram"),
        ):
            examples = {
                example.object_type: example.context
                for example in mapping.get_test_examples(source=test_source)
            }
            self.assertEqual(
                examples[User]["properties"],
                {
                    **source.get_base_user_properties(info=examples[User]["info"]),
                    "path": path,
                    "attributes": {},
                },
            )
            self.assertEqual(
                examples[Group]["properties"],
                {
                    **source.get_base_group_properties(group_id=examples[Group]["group_id"]),
                    "attributes": {},
                },
            )

    def test_examples_endpoint(self):
        """Every example evaluates with the test endpoint to the expected result"""
        self.client.force_login(create_test_admin_user())
        mappings = {
            User: TelegramSourcePropertyMapping.objects.create(
                name=generate_id(),
                expression=(
                    'return {"username": info["username"], "attributes": {'
                    '"telegram_id": info["id"], "name": properties["name"], '
                    '"path": properties["path"], "source_path": source.get_user_path()}}'
                ),
            ),
            Group: TelegramSourcePropertyMapping.objects.create(
                name=generate_id(),
                expression=(
                    'return {"name": group_id, "attributes": {'
                    '"telegram_id": info["id"], "name": properties["name"], '
                    '"source": source.slug}}'
                ),
            ),
        }
        source = TelegramSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            bot_username=generate_id(),
            bot_token=generate_id(),
            pre_authentication_flow=create_test_flow(),
        )
        source.user_property_mappings.add(mappings[User])
        source.group_property_mappings.add(mappings[Group])
        expected = {
            User: {
                "username": "janedoe",
                "attributes": {
                    "telegram_id": 123456789,
                    "name": "Jane Doe",
                    "path": f"goauthentik.io/sources/{source.slug}",
                    "source_path": f"goauthentik.io/sources/{source.slug}",
                },
            },
            Group: {
                "name": "telegram-users",
                "attributes": {
                    "telegram_id": 123456789,
                    "name": "telegram-users",
                    "source": source.slug,
                },
            },
        }
        for example in mappings[User].get_test_examples(source=source):
            with self.subTest(example=str(example.name)):
                mapping = mappings[example.object_type]
                response = self.client.post(
                    reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                    data={"context": loads(dumps(example.context))},
                    format="json",
                )
                self.assertEqual(response.status_code, HTTPStatus.OK)
                body = loads(response.content.decode())
                self.assertTrue(body["successful"], body["result"])
                self.assertEqual(loads(body["result"]), expected[example.object_type])
