"""Test Source flow_manager"""

from unittest.mock import MagicMock, patch

from django.contrib.auth.models import AnonymousUser
from django.db import DEFAULT_DB_ALIAS, IntegrityError, connection, transaction
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from guardian.shortcuts import get_anonymous_user

from authentik.core import user_switching
from authentik.core.models import SourceUserMatchingModes, User, UserSourceConnection
from authentik.core.sources.flow_manager import Action
from authentik.core.sources.matcher import MatchFailureReason
from authentik.core.sources.stage import PLAN_CONTEXT_SOURCES_CONNECTION, PostSourceStage
from authentik.core.tests.utils import RequestFactory, create_test_flow, create_test_user
from authentik.events.models import Event, EventAction
from authentik.flows.models import FlowAuthenticationRequirement
from authentik.flows.planner import (
    PLAN_CONTEXT_PENDING_USER,
    PLAN_CONTEXT_USER_SWITCH_ADD_USER,
    FlowPlan,
)
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.policies.denied import AccessDeniedResponse
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.sources.oauth.models import (
    OAuthSource,
    OAuthSourcePropertyMapping,
    UserOAuthSourceConnection,
)
from authentik.sources.oauth.views.callback import OAuthSourceFlowManager


class TestSourceFlowManager(TestCase):
    """Test Source flow_manager"""

    def setUp(self) -> None:
        super().setUp()
        self.authentication_flow = create_test_flow()
        self.enrollment_flow = create_test_flow()
        self.source: OAuthSource = OAuthSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            authentication_flow=self.authentication_flow,
            enrollment_flow=self.enrollment_flow,
        )
        self.identifier = generate_id()
        self.request_factory = RequestFactory()

    def test_unauthenticated_enroll(self):
        """Test un-authenticated user enrolling"""
        request = self.request_factory.get("/", user=AnonymousUser())
        flow_manager = OAuthSourceFlowManager(
            self.source, request, self.identifier, {"info": {}}, {}
        )
        action, _ = flow_manager.get_action()
        self.assertEqual(action, Action.ENROLL)
        response = flow_manager.get_flow()
        self.assertEqual(response.status_code, 302)
        flow_plan: FlowPlan = request.session[SESSION_KEY_PLAN]
        self.assertEqual(flow_plan.bindings[0].stage.view, PostSourceStage)

    def test_unauthenticated_auth(self):
        """Test un-authenticated user authenticating"""
        UserOAuthSourceConnection.objects.create(
            user=get_anonymous_user(), source=self.source, identifier=self.identifier
        )
        request = self.request_factory.get("/", user=AnonymousUser())
        flow_manager = OAuthSourceFlowManager(
            self.source, request, self.identifier, {"info": {}}, {}
        )
        action, _ = flow_manager.get_action()
        self.assertEqual(action, Action.AUTH)
        response = flow_manager.get_flow()
        self.assertEqual(response.status_code, 302)
        flow_plan: FlowPlan = request.session[SESSION_KEY_PLAN]
        self.assertEqual(flow_plan.bindings[0].stage.view, PostSourceStage)

    def test_authenticated_link(self):
        """Test authenticated user linking"""
        user = User.objects.create(username="foo", email="foo@bar.baz")
        request = self.request_factory.get("/", user=user)
        flow_manager = OAuthSourceFlowManager(
            self.source, request, self.identifier, {"info": {}}, {}
        )
        action, connection = flow_manager.get_action()
        self.assertEqual(action, Action.LINK)
        self.assertIsNone(connection.pk)
        response = flow_manager.get_flow()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse("authentik_core:if-user") + "settings/sources",
        )

    def test_authenticated_auth_forwards_kwargs(self):
        """kwargs must reach update_user_connection() for the *existing* connection.

        Sources carry their credential in kwargs — Plex's `plex_token`, for
        example. The AUTH branch dropped them, so `update_user_connection()`
        read `kwargs.get(...)` as None and overwrote a valid stored credential
        with NULL on every subsequent login through the source.

        `get_action()` calls `update_user_connection()` twice on this path: once
        for a fresh unsaved connection (which always forwarded kwargs) and once
        for the existing row (which did not). Recording per call and keying on
        whether the connection is saved is what separates them — an accumulated
        dict is satisfied by the first call and proves nothing.
        """
        user = User.objects.create(username="foo", email="foo@bar.baz")
        existing_connection = UserOAuthSourceConnection.objects.create(
            user=user, source=self.source, identifier=self.identifier
        )
        request = self.request_factory.get("/", user=user)

        calls: list[tuple] = []

        class RecordingFlowManager(OAuthSourceFlowManager):
            def update_user_connection(self, connection, **kwargs):
                calls.append((connection.pk, kwargs))
                return connection

        flow_manager = RecordingFlowManager(self.source, request, self.identifier, {"info": {}}, {})
        action, connection = flow_manager.get_action(some_token="a-credential")

        self.assertEqual(action, Action.AUTH)
        self.assertEqual(connection.pk, existing_connection.pk)

        for_existing = [kw for pk, kw in calls if pk == existing_connection.pk]
        self.assertEqual(
            len(for_existing), 1, "expected exactly one update for the existing connection"
        )
        self.assertEqual(
            for_existing[0].get("some_token"),
            "a-credential",
            "get_action() dropped kwargs when updating the existing connection",
        )

    def test_authenticated_auth(self):
        """Test authenticated user linking"""
        user = User.objects.create(username="foo", email="foo@bar.baz")
        UserOAuthSourceConnection.objects.create(
            user=user, source=self.source, identifier=self.identifier
        )
        request = self.request_factory.get("/", user=user)
        flow_manager = OAuthSourceFlowManager(
            self.source, request, self.identifier, {"info": {}}, {}
        )
        action, connection = flow_manager.get_action()
        self.assertEqual(action, Action.AUTH)
        self.assertIsNotNone(connection.pk)
        response = flow_manager.get_flow()
        self.assertEqual(response.status_code, 302)

    def test_authenticated_auth_require_unauthenticated(self):
        """Test authenticated user re-authenticating with a require_unauthenticated flow"""
        self.authentication_flow.authentication = (
            FlowAuthenticationRequirement.REQUIRE_UNAUTHENTICATED
        )
        self.authentication_flow.save()
        user = create_test_user()
        UserOAuthSourceConnection.objects.create(
            user=user, source=self.source, identifier=self.identifier
        )
        request = self.request_factory.get("/", user=user)
        flow_manager = OAuthSourceFlowManager(
            self.source, request, self.identifier, {"info": {}}, {}
        )
        response = flow_manager.get_flow()
        self.assertEqual(response.status_code, 302)

        # A different logged-in user is still refused
        request = self.request_factory.get("/", user=create_test_user())
        flow_manager = OAuthSourceFlowManager(
            self.source, request, self.identifier, {"info": {}}, {}
        )
        response = flow_manager.get_flow()
        self.assertIsInstance(response, AccessDeniedResponse)

    def test_unauthenticated_link(self):
        """Test un-authenticated user linking"""
        flow_manager = OAuthSourceFlowManager(
            self.source,
            self.request_factory.get("/", user=get_anonymous_user()),
            self.identifier,
            {"info": {}},
            {},
        )
        action, connection = flow_manager.get_action()
        self.assertEqual(action, Action.LINK)
        self.assertIsNone(connection.pk)
        flow_manager.get_flow()

    def _add_user_request(self, user: User):
        """Request from a signed-in browser that started a source login from "Add user"."""
        request = self.request_factory.get("/", user=user)
        request.session[user_switching.SESSION_KEY_ADD_USER] = True
        return request

    def test_add_user_auth_logs_in_connected_user(self):
        """Test "Add user" logs in the source's user instead of linking the current user"""
        current_user = create_test_user()
        other_user = create_test_user()
        UserOAuthSourceConnection.objects.create(
            user=other_user, source=self.source, identifier=self.identifier
        )
        request = self._add_user_request(current_user)
        flow_manager = OAuthSourceFlowManager(
            self.source, request, self.identifier, {"info": {}}, {}
        )

        response = flow_manager.get_flow()

        self.assertEqual(response.status_code, 302)
        flow_plan: FlowPlan = request.session[SESSION_KEY_PLAN]
        self.assertEqual(flow_plan.flow_pk, self.authentication_flow.pk.hex)
        self.assertEqual(flow_plan.context[PLAN_CONTEXT_PENDING_USER], other_user)
        self.assertTrue(flow_plan.context[PLAN_CONTEXT_USER_SWITCH_ADD_USER])
        self.assertNotIn(user_switching.SESSION_KEY_ADD_USER, request.session)

    def test_add_user_refuses_enrollment(self):
        """Test "Add user" with a new source identity neither links nor enrolls"""
        current_user = create_test_user()
        users = User.objects.count()
        request = self._add_user_request(current_user)
        flow_manager = OAuthSourceFlowManager(
            self.source, request, self.identifier, {"info": {}}, {}
        )

        action, _ = flow_manager.get_action()
        response = flow_manager.get_flow()

        self.assertEqual(action, Action.ENROLL)
        self.assertIsInstance(response, AccessDeniedResponse)
        self.assertEqual(response.error_message, "New users can't enroll while adding a user.")
        self.assertNotIn(SESSION_KEY_PLAN, request.session)
        self.assertEqual(User.objects.count(), users)
        self.assertFalse(UserOAuthSourceConnection.objects.filter(user=current_user).exists())

    def test_unusable_group_identifier_does_not_abort(self):
        """Test a group identifier that cannot be used as a key being skipped (#25191)"""
        request = self.request_factory.get("/", user=AnonymousUser())
        flow_manager = OAuthSourceFlowManager(
            self.source,
            request,
            self.identifier,
            {"info": {"groups": ["usable", {"id": "unusable"}, ["also-unusable"]]}},
            {},
        )
        # Enrolling has to remain possible: raising here surfaced as HTTP 500 and
        # locked out every member of such a group.
        self.assertEqual(list(flow_manager.groups_properties.keys()), ["usable"])
        self.assertEqual(flow_manager.get_action()[0], Action.ENROLL)
        self.assertEqual(flow_manager.get_flow().status_code, 302)

        event = Event.objects.filter(action=EventAction.CONFIGURATION_ERROR).first()
        self.assertIsNotNone(event)
        self.assertIn("2 group(s)", event.context["message"])
        self.assertEqual(event.context["groups"], [{"id": "unusable"}, ["also-unusable"]])

    def test_unauthenticated_enroll_email(self):
        """Test un-authenticated user enrolling (link on email)"""
        User.objects.create(username="foo", email="foo@bar.baz")
        self.source.user_matching_mode = SourceUserMatchingModes.EMAIL_LINK

        # Without email, deny
        flow_manager = OAuthSourceFlowManager(
            self.source,
            self.request_factory.get("/", user=AnonymousUser()),
            self.identifier,
            {"info": {}},
            {},
        )
        action, _ = flow_manager.get_action()
        self.assertEqual(action, Action.DENY)
        failure = flow_manager.matcher.failure
        self.assertIsNotNone(failure)
        self.assertEqual(failure.reason, MatchFailureReason.MISSING_PROPERTY)
        self.assertEqual(failure.property, "email")
        self.assertEqual(failure.source_slug, self.source.slug)
        self.assertFalse(UserOAuthSourceConnection.objects.exists())
        flow_manager.get_flow()
        # With email
        flow_manager = OAuthSourceFlowManager(
            self.source,
            self.request_factory.get("/", user=AnonymousUser()),
            self.identifier,
            {
                "info": {
                    "email": "foo@bar.baz",
                },
            },
            {},
        )
        action, _ = flow_manager.get_action()
        self.assertEqual(action, Action.LINK)
        self.assertIsNone(flow_manager.matcher.failure)
        flow_manager.get_flow()

    def test_unauthenticated_enroll_username(self):
        """Test un-authenticated user enrolling (link on username)"""
        User.objects.create(username="foo", email="foo@bar.baz")
        self.source.user_matching_mode = SourceUserMatchingModes.USERNAME_LINK

        # Without username, deny
        flow_manager = OAuthSourceFlowManager(
            self.source,
            self.request_factory.get("/", user=AnonymousUser()),
            self.identifier,
            {"info": {}},
            {},
        )
        action, _ = flow_manager.get_action()
        self.assertEqual(action, Action.DENY)
        failure = flow_manager.matcher.failure
        self.assertIsNotNone(failure)
        self.assertEqual(failure.reason, MatchFailureReason.MISSING_PROPERTY)
        self.assertEqual(failure.property, "username")
        flow_manager.get_flow()
        # With username
        flow_manager = OAuthSourceFlowManager(
            self.source,
            self.request_factory.get("/", user=AnonymousUser()),
            self.identifier,
            {
                "info": {"username": "foo"},
            },
            {},
        )
        action, _ = flow_manager.get_action()
        self.assertEqual(action, Action.LINK)
        flow_manager.get_flow()

    def test_unauthenticated_enroll_username_deny(self):
        """Test un-authenticated user enrolling (deny on username)"""
        User.objects.create(username="foo", email="foo@bar.baz")
        self.source.user_matching_mode = SourceUserMatchingModes.USERNAME_DENY

        # With non-existent username, enroll
        flow_manager = OAuthSourceFlowManager(
            self.source,
            self.request_factory.get("/", user=AnonymousUser()),
            self.identifier,
            {
                "info": {
                    "username": "bar",
                },
            },
            {},
        )
        action, _ = flow_manager.get_action()
        self.assertEqual(action, Action.ENROLL)
        flow_manager.get_flow()
        # With username
        flow_manager = OAuthSourceFlowManager(
            self.source,
            self.request_factory.get("/", user=AnonymousUser()),
            self.identifier,
            {
                "info": {"username": "foo"},
            },
            {},
        )
        action, _ = flow_manager.get_action()
        self.assertEqual(action, Action.DENY)
        self.assertIsNone(flow_manager.matcher.failure)
        flow_manager.get_flow()

    def test_unauthenticated_enroll_link_non_existent(self):
        """Test un-authenticated user enrolling (link on username), username doesn't exist"""
        self.source.user_matching_mode = SourceUserMatchingModes.USERNAME_LINK

        flow_manager = OAuthSourceFlowManager(
            self.source,
            self.request_factory.get("/", user=AnonymousUser()),
            self.identifier,
            {
                "info": {"username": "foo"},
            },
            {},
        )
        action, _ = flow_manager.get_action()
        self.assertEqual(action, Action.ENROLL)
        flow_manager.get_flow()

    def test_error_non_applicable_flow(self):
        """Test error handling when a source selected flow is non-applicable due to a policy"""
        self.source.user_matching_mode = SourceUserMatchingModes.USERNAME_LINK

        flow = create_test_flow()
        policy = ExpressionPolicy.objects.create(
            name="false", expression="""ak_message("foo");return False"""
        )
        PolicyBinding.objects.create(
            policy=policy,
            target=flow,
            order=0,
        )
        self.source.enrollment_flow = flow
        self.source.save()

        flow_manager = OAuthSourceFlowManager(
            self.source,
            self.request_factory.get("/", user=AnonymousUser()),
            self.identifier,
            {
                "info": {"username": "foo"},
            },
            {},
        )
        action, _ = flow_manager.get_action()
        self.assertEqual(action, Action.ENROLL)
        response = flow_manager.get_flow()
        self.assertIsInstance(response, AccessDeniedResponse)

        self.assertEqual(response.error_message, "foo")

    def calculate_group_property_mapping_queries(self, group_count: int) -> int:
        """Build group properties for `group_count` groups, check them, and return the
        number of queries it took"""
        group_ids = [f"group-{index}" for index in range(group_count)]
        with CaptureQueriesContext(connection) as queries:
            flow_manager = OAuthSourceFlowManager(
                self.source,
                self.request_factory.get("/", user=AnonymousUser()),
                self.identifier,
                {"info": {"groups": group_ids}},
                {},
            )
        self.assertEqual(len(flow_manager.groups_properties), group_count)
        for group_id in group_ids:
            # Each group must get its own properties, from both the base properties and
            # the property mapping
            self.assertEqual(
                flow_manager.groups_properties[group_id],
                {"name": group_id, "attributes": {"group_id": group_id}},
            )
        return len(queries.captured_queries)

    def test_group_properties_reuse_mapping_manager(self):
        """Test that building group properties doesn't re-fetch and re-compile the
        source's group property mappings for every single group"""
        self.source.group_property_mappings.add(
            OAuthSourcePropertyMapping.objects.create(
                name=generate_id(),
                expression="""return {"attributes": {"group_id": group_id}}""",
            )
        )
        # Building N groups must take fewer than N queries
        self.assertLess(self.calculate_group_property_mapping_queries(100), 100)


class TestPostSourceStage(TestCase):
    """Test PostSourceStage"""

    def setUp(self) -> None:
        super().setUp()
        self.source = OAuthSource.objects.create(name=generate_id(), slug=generate_id())
        self.user = create_test_user()
        self.identifier = generate_id()

    def run_stage(self, connection: UserOAuthSourceConnection) -> FlowPlan:
        """Run PostSourceStage on a plan with `connection`, as the flow executor does"""
        plan = FlowPlan(flow_pk=generate_id())
        plan.context[PLAN_CONTEXT_PENDING_USER] = self.user
        plan.context[PLAN_CONTEXT_SOURCES_CONNECTION] = connection
        executor = MagicMock(plan=plan)
        request = RequestFactory().get("/", user=self.user)
        PostSourceStage(executor, request=request).dispatch(request)
        executor.stage_ok.assert_called_once()
        return plan

    def test_new_link(self):
        """Test that a new link is saved, and logged once"""
        plan = self.run_stage(
            UserOAuthSourceConnection(source=self.source, identifier=self.identifier)
        )
        link = UserOAuthSourceConnection.objects.get(user=self.user, source=self.source)
        self.assertEqual(plan.context[PLAN_CONTEXT_SOURCES_CONNECTION].pk, link.pk)
        self.assertEqual(Event.objects.filter(action=EventAction.SOURCE_LINKED).count(), 1)

    def test_link_created_meanwhile(self):
        """Test that the plan's new link is replaced by the same link which another request of
        the plan, such as a second tab or a repeated source callback, saved first"""
        connection = UserOAuthSourceConnection(source=self.source, identifier=self.identifier)
        existing = UserOAuthSourceConnection.objects.create(
            user=self.user, source=self.source, identifier=self.identifier
        )
        plan = self.run_stage(connection)
        self.assertEqual(
            list(UserOAuthSourceConnection.objects.filter(user=self.user, source=self.source)),
            [existing],
        )
        self.assertEqual(plan.context[PLAN_CONTEXT_SOURCES_CONNECTION].pk, existing.pk)
        self.assertFalse(Event.objects.filter(action=EventAction.SOURCE_LINKED).exists())

    def test_link_created_meanwhile_read_from_written_database(self):
        """Test that the link saved meanwhile is read from the database that the stage wrote
        to, not from a read replica"""
        existing = UserOAuthSourceConnection.objects.create(
            user=self.user, source=self.source, identifier=self.identifier
        )

        def db_for_read(model, **_):
            # No replica is configured, so a read of a link routed to one fails
            return "replica" if issubclass(model, UserSourceConnection) else DEFAULT_DB_ALIAS

        with patch("authentik.root.db.router.FailoverRouter.db_for_read", side_effect=db_for_read):
            plan = self.run_stage(
                UserOAuthSourceConnection(source=self.source, identifier=self.identifier)
            )
        self.assertEqual(plan.context[PLAN_CONTEXT_SOURCES_CONNECTION].pk, existing.pk)

    def test_link_to_other_identity(self):
        """Test that the user's link to another identity of the same source still fails"""
        UserOAuthSourceConnection.objects.create(
            user=self.user, source=self.source, identifier=generate_id()
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.run_stage(
                UserOAuthSourceConnection(source=self.source, identifier=self.identifier)
            )
        self.assertEqual(
            UserOAuthSourceConnection.objects.filter(user=self.user, source=self.source).count(),
            1,
        )
        self.assertFalse(Event.objects.filter(action=EventAction.SOURCE_LINKED).exists())
