"""write tests"""

from unittest.mock import patch

from django.urls import reverse
from django.utils.timezone import now
from rest_framework.exceptions import ValidationError

from authentik.core.models import (
    USER_ATTRIBUTE_SOURCES,
    Group,
    Source,
    User,
    UserSourceConnection,
)
from authentik.core.signals import password_changed
from authentik.core.sources.stage import PLAN_CONTEXT_SOURCES_CONNECTION
from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.events.models import Event, EventAction
from authentik.flows.markers import StageMarker
from authentik.flows.models import FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlan
from authentik.flows.tests import APIFlowTestCase
from authentik.flows.tests.test_executor import TO_STAGE_RESPONSE_MOCK
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_key
from authentik.stages.prompt.stage import PLAN_CONTEXT_PROMPT
from authentik.stages.user_write.models import UserCreationMode, UserWriteStage
from authentik.stages.user_write.stage import PLAN_CONTEXT_GROUPS, UserWriteStageView


class TestUserWriteStage(APIFlowTestCase):
    """Write tests"""

    def setUp(self):
        super().setUp()
        self.flow = create_test_flow()
        self.group = Group.objects.create(name="test-group")
        self.other_group = Group.objects.create(name="other-group")
        self.stage: UserWriteStage = UserWriteStage.objects.create(
            name="write", create_users_as_inactive=True, create_users_group=self.group
        )
        self.binding = FlowStageBinding.objects.create(target=self.flow, stage=self.stage, order=2)
        self.source = Source.objects.create(name="fake_source")
        self.user = create_test_admin_user()

    def test_user_create(self):
        """Test creation of user"""
        password = generate_key()

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PROMPT] = {
            "username": "test-user",
            "name": "name",
            "email": "test@goauthentik.io",
            "password": password,
        }
        plan.context[PLAN_CONTEXT_GROUPS] = [self.other_group]
        plan.context[PLAN_CONTEXT_SOURCES_CONNECTION] = UserSourceConnection(source=self.source)
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        user_qs = User.objects.filter(username=plan.context[PLAN_CONTEXT_PROMPT]["username"])
        self.assertTrue(user_qs.exists())
        user = user_qs.first()
        self.assertTrue(user.check_password(password))
        self.assertEqual(list(user.groups.order_by("name")), [self.other_group, self.group])
        self.assertEqual(user.attributes, {USER_ATTRIBUTE_SOURCES: [self.source.name]})

        self.assertTrue(
            Event.objects.filter(
                action=EventAction.MODEL_CREATED,
                context__model={
                    "app": "authentik_core",
                    "model_name": "user",
                    "pk": user.pk,
                    "name": "name",
                },
            )
        )
        self.assertTrue(
            Event.objects.filter(
                action=EventAction.MODEL_UPDATED,
                context__model={
                    "app": "authentik_core",
                    "model_name": "user",
                    "pk": user.pk,
                    "name": "name",
                },
            )
        )

    def test_user_update(self):
        """Test update of existing user"""
        new_password = generate_key()
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = User.objects.create(
            username="unittest", email="test@goauthentik.io"
        )
        plan.context[PLAN_CONTEXT_PROMPT] = {
            "username": "test-user-new",
            "password": new_password,
            "attributes.some.custom-attribute": "test",
            "attributes.some_custom_attribute": "test",
            "attributes": {
                "foo": "bar",
            },
            "some_ignored_attribute": "bar",
        }
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        user_qs = User.objects.filter(username=plan.context[PLAN_CONTEXT_PROMPT]["username"])
        self.assertTrue(user_qs.exists())
        self.assertTrue(user_qs.first().check_password(new_password))
        self.assertEqual(user_qs.first().attributes["some"]["custom-attribute"], "test")
        self.assertEqual(user_qs.first().attributes["foo"], "bar")
        self.assertEqual(user_qs.first().attributes["some_custom_attribute"], "test")

    def test_password_only_update(self):
        """Password-only updates persist and keep the user's session authenticated."""
        self.client.force_login(self.user)
        password = generate_key()
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_PROMPT] = {"password": password}
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertEqual(response.status_code, 200)
        user = User.objects.get(pk=self.user.pk)
        self.assertTrue(user.check_password(password))
        response = self.client.get(reverse("authentik_api:user-me"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["user"]["pk"], user.pk)

    def run_stage(self, prompt: dict, user: User | None = None):
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        if user:
            plan.context[PLAN_CONTEXT_PENDING_USER] = user
        plan.context[PLAN_CONTEXT_PROMPT] = prompt
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        return self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

    def test_refused_password_keeps_error_event(self):
        """A source refusing a password writes nothing but keeps its error event"""

        def refuse(sender, user, **_):
            Event.new(EventAction.CONFIGURATION_ERROR, message="refused").set_user(user).save()
            raise ValidationError("Failed to set password")

        password_changed.connect(refuse, dispatch_uid="test_refuse")
        self.addCleanup(password_changed.disconnect, dispatch_uid="test_refuse")

        response = self.run_stage({"password": generate_key(), "name": "changed"}, self.user)

        self.assertStageResponse(response, self.flow, component="ak-stage-access-denied")
        user = User.objects.get(pk=self.user.pk)
        self.assertTrue(user.check_password(self.user.username))
        self.assertNotEqual(user.name, "changed")
        self.assertTrue(
            Event.objects.filter(
                action=EventAction.CONFIGURATION_ERROR, context__message="refused"
            ).exists()
        )

    def test_new_user_password_sends_no_signal(self):
        """A new user's first password is stored without a password change signal"""
        password = generate_key()
        with patch.object(password_changed, "send") as send:
            self.run_stage({"username": "new-user", "password": password})
        send.assert_not_called()
        self.assertTrue(User.objects.get(username="new-user").check_password(password))

    def test_user_update_complex(self):
        """Test update of existing user"""
        new_password = generate_key()
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = User.objects.create(
            username="unittest", email="test@goauthentik.io"
        )
        time = now()
        plan.context[PLAN_CONTEXT_PROMPT] = {
            "username": "test-user-new",
            "password": new_password,
            "attributes.foo": time,
        }
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        user_qs = User.objects.filter(username=plan.context[PLAN_CONTEXT_PROMPT]["username"])
        self.assertTrue(user_qs.exists())
        self.assertTrue(user_qs.first().check_password(new_password))
        self.assertEqual(user_qs.first().attributes["foo"], time.isoformat()[:-6] + "Z")

    def test_user_update_no_change(self):
        """A write whose prompt data matches the existing user must not save the
        user or emit a `model_updated` event, while group membership is still
        reconciled (#23799)."""
        user = User.objects.create(
            username="unittest",
            name="Test User",
            email="test@goauthentik.io",
        )
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = user
        plan.context[PLAN_CONTEXT_PROMPT] = {
            "username": "unittest",
            "name": "Test User",
            "email": "test@goauthentik.io",
        }
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        # No unchanged-write should have been persisted as an event
        self.assertFalse(
            Event.objects.filter(
                action=EventAction.MODEL_UPDATED,
                context__model__model_name="user",
                context__model__pk=str(user.pk),
            ).exists()
        )
        # Group membership is still reconciled even when the user is unchanged
        self.assertIn(self.group, user.groups.all())

    def test_user_update_source(self):
        """Test update of existing user with a source"""
        new_password = generate_key()
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = User.objects.create(
            username="unittest",
            email="test@goauthentik.io",
            attributes={
                USER_ATTRIBUTE_SOURCES: [
                    self.source.name,
                ]
            },
        )
        plan.context[PLAN_CONTEXT_SOURCES_CONNECTION] = UserSourceConnection(source=self.source)
        plan.context[PLAN_CONTEXT_PROMPT] = {
            "username": "test-user-new",
            "password": new_password,
            "attributes.some.custom-attribute": "test",
            "attributes": {
                "foo": "bar",
            },
            "some_ignored_attribute": "bar",
        }
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        user_qs = User.objects.filter(username=plan.context[PLAN_CONTEXT_PROMPT]["username"])
        self.assertTrue(user_qs.exists())
        self.assertTrue(user_qs.first().check_password(new_password))
        self.assertEqual(user_qs.first().attributes["some"]["custom-attribute"], "test")
        self.assertEqual(user_qs.first().attributes["foo"], "bar")
        self.assertEqual(user_qs.first().attributes[USER_ATTRIBUTE_SOURCES], [self.source.name])
        self.assertNotIn("some_ignored_attribute", user_qs.first().attributes)

    @patch(
        "authentik.flows.views.executor.to_stage_response",
        TO_STAGE_RESPONSE_MOCK,
    )
    def test_without_data(self):
        """Test without data results in error"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-access-denied",
        )

    @patch(
        "authentik.flows.views.executor.to_stage_response",
        TO_STAGE_RESPONSE_MOCK,
    )
    def test_blank_username(self):
        """Test with blank username results in error"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        session = self.client.session
        plan.context[PLAN_CONTEXT_PROMPT] = {
            "username": "",
            "attribute_some-custom-attribute": "test",
            "some_ignored_attribute": "bar",
        }
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-access-denied",
        )

    def test_authenticated_no_user(self):
        """Test user in session and none in plan"""
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        self.client.force_login(self.user)
        session = self.client.session
        plan.context[PLAN_CONTEXT_PROMPT] = {
            "username": "foo",
            "attribute_some-custom-attribute": "test",
            "some_ignored_attribute": "bar",
        }
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.user.refresh_from_db()
        self.assertEqual(self.user.username, "foo")

    def test_no_create(self):
        """Test can_create_users set to false"""
        self.stage.user_creation_mode = UserCreationMode.NEVER_CREATE
        self.stage.save()
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        session = self.client.session
        plan.context[PLAN_CONTEXT_PROMPT] = {
            "username": "foo",
            "attribute_some-custom-attribute": "test",
            "some_ignored_attribute": "bar",
        }
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )
        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-access-denied",
        )

    @patch(
        "authentik.flows.views.executor.to_stage_response",
        TO_STAGE_RESPONSE_MOCK,
    )
    def test_duplicate_data(self):
        """Test with duplicate data, should trigger error"""
        user = create_test_admin_user()
        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        session = self.client.session
        plan.context[PLAN_CONTEXT_PROMPT] = {
            "username": user.username,
            "attribute_some-custom-attribute": "test",
            "some_ignored_attribute": "bar",
        }
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertStageResponse(
            response,
            self.flow,
            component="ak-stage-access-denied",
        )

    def test_user_update_ignores_id_from_idp(self):
        """IdP-supplied `id`/`pk` attributes must not land on the model
        primary key and crash user save (#21580)."""
        existing = User.objects.create(username="unittest", email="test@goauthentik.io")
        original_pk = existing.pk

        plan = FlowPlan(flow_pk=self.flow.pk.hex, bindings=[self.binding], markers=[StageMarker()])
        plan.context[PLAN_CONTEXT_PENDING_USER] = existing
        plan.context[PLAN_CONTEXT_PROMPT] = {
            "username": "idp-user",
            # Hex string from a SAML IdP; would previously crash with
            # ValueError: Field 'id' expected a number but got '<hex>'.
            "id": "1dda9fb491dc01bd24d2423ba2f22ae561f56ddf2376b29a11c80281d21201f9",
            "pk": "also-not-an-int",
        }
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        user = User.objects.get(username="idp-user")
        self.assertEqual(user.pk, original_pk)

    def test_write_attribute(self):
        """Test write_attribute"""
        user = create_test_admin_user()
        user.attributes = {
            "foo": "bar",
            "baz": {
                "qwer": [
                    "quox",
                ]
            },
        }
        user.save()
        UserWriteStageView.write_attribute(user, "attributes.foo", "baz")
        self.assertEqual(
            user.attributes,
            {
                "foo": "baz",
                "baz": {
                    "qwer": [
                        "quox",
                    ]
                },
            },
        )
        UserWriteStageView.write_attribute(user, "attributes.foob.bar", "baz")
        self.assertEqual(
            user.attributes,
            {
                "foo": "baz",
                "foob": {
                    "bar": "baz",
                },
                "baz": {
                    "qwer": [
                        "quox",
                    ]
                },
            },
        )

    def test_api_create_users_group_obj(self):
        """Test the API returns the group alongside its pk"""
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("authentik_api:userwritestage-detail", kwargs={"pk": self.stage.pk})
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["create_users_group_obj"]["name"], self.group.name)
