"""Test tasks"""

from datetime import timedelta
from time import mktime
from unittest.mock import patch

from django.apps import apps
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.utils.timezone import now
from django_channels_postgres.models import GroupChannel, Message
from django_postgres_cache.models import CacheEntry
from guardian.shortcuts import get_anonymous_user
from rest_framework.test import APITestCase

from authentik.core.models import (
    USER_ATTRIBUTE_EXPIRES,
    USER_ATTRIBUTE_GENERATED,
    Actor,
    ActorPolicyInheritance,
    Session,
    Token,
    TokenIntents,
    User,
    UserSwitchingSession,
)
from authentik.core.tasks import (
    clean_expired_models,
    clean_temporary_users,
)
from authentik.core.tests.utils import create_test_admin_user, create_test_session
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.lib.models import ExpiringModel
from authentik.lib.tests.utils import table_row_counts
from authentik.lib.utils.db import delete_in_batches
from authentik.tasks.models import Task


class TestTasks(APITestCase):
    """Test token API"""

    def setUp(self) -> None:
        super().setUp()
        self.user = User.objects.create(username="testuser")
        self.admin = create_test_admin_user()
        self.client.force_login(self.user)

    def test_token_expire(self):
        """Test Token expire task"""
        token: Token = Token.objects.create(
            expires=now(), user=get_anonymous_user(), intent=TokenIntents.INTENT_API
        )
        key = token.key
        clean_expired_models.send()
        token.refresh_from_db()
        self.assertNotEqual(key, token.key)

    def test_token_expire_without_date(self):
        """Test Token expire task expires tokens that are expiring without a date"""
        token: Token = Token.objects.create(
            user=get_anonymous_user(), intent=TokenIntents.INTENT_API
        )
        # save() fills in a default expiry
        Token.objects.filter(pk=token.pk).update(expires=None)
        key = token.key
        clean_expired_models.send()
        token.refresh_from_db()
        self.assertNotEqual(key, token.key)

    def test_token_expire_actor(self):
        """Test Token expire task deletes (rather than rotates) an actor's token"""
        actor = Actor.for_user(None, ActorPolicyInheritance.NONE)
        token: Token = Token.objects.create(
            expires=now(), user=actor, intent=TokenIntents.INTENT_API
        )
        clean_expired_models.send()
        self.assertFalse(Token.objects.filter(pk=token.pk).exists())

    def test_clean_expired_storage(self):
        """The task deletes expired storage records while retaining live records."""
        for model, fields in (
            (CacheEntry, {"cache_key": "cleanup-test", "value": "value"}),
            (Message, {"channel": "cleanup-test", "message": b"message"}),
            (GroupChannel, {"channel": "cleanup-test", "group_key": "cleanup-test"}),
        ):
            with self.subTest(model=model):
                expired = model.objects.create(expires=now() - timedelta(hours=1), **fields)
                live_fields = {**fields}
                if model is CacheEntry:
                    live_fields["cache_key"] = "cleanup-test-live"
                live = model.objects.create(expires=now() + timedelta(hours=1), **live_fields)
                clean_expired_models.send()
                self.assertFalse(model.objects.filter(pk=expired.pk).exists())
                self.assertTrue(model.objects.filter(pk=live.pk).exists())

    def test_clean_user_switching_sessions(self):
        """Test switching sessions without logins are removed"""
        orphan = UserSwitchingSession.objects.create(token=generate_id())
        live = create_test_session(create_test_admin_user(), user_switching_token=generate_id())
        clean_expired_models.send()
        self.assertFalse(UserSwitchingSession.objects.filter(pk=orphan.pk).exists())
        self.assertTrue(
            UserSwitchingSession.objects.filter(pk=live.user_switching_session_id).exists()
        )

    def test_expire_bulk(self):
        """Test that many expired objects are deleted in batches, not one query per object"""
        Event.objects.all().delete()
        Event.objects.bulk_create(
            Event(action=EventAction.CUSTOM_PREFIX, app="test", expires=now()) for _ in range(2_500)
        )
        with CaptureQueriesContext(connection) as ctx:
            clean_expired_models.send()
        self.assertFalse(Event.objects.including_expired().exists())
        # Only count event queries, other expiring models add their own
        event_queries = [q for q in ctx.captured_queries if Event._meta.db_table in q["sql"]]
        # 3 batches and an empty probe, measured at 32
        self.assertLessEqual(len(event_queries), 40)

    def test_expire_scan_stops_at_cutoff(self):
        """Cleanup batches must not scan live events. If they do, every batch once fewer
        than a batch's worth have expired reads the whole table, and cleanup of large
        installs falls behind as new events keep expiring."""
        Event.objects.all().delete()
        Event.objects.bulk_create(
            Event(action=EventAction.CUSTOM_PREFIX, app="test", expires=now() + timedelta(days=1))
            for _ in range(5_000)
        )
        Event.objects.bulk_create(
            Event(action=EventAction.CUSTOM_PREFIX, app="test", expires=now() - timedelta(days=1))
            for _ in range(10)
        )
        with table_row_counts(Event) as rows:
            clean_expired_models.send()
        self.assertEqual(rows.deleted, 10)
        self.assertEqual(Event.objects.including_expired().count(), 5_000)
        # Finding and deleting a row reads it about 3 times (measured 30 for 10 rows).
        # The old exclude() predicate, an unsorted select and sorting by pk each read all
        # 5,000 live events, twice (measured 10,030).
        self.assertLessEqual(rows.read, rows.deleted * 4)

    def test_expire_failure_is_isolated(self):
        """A failure to expire one kind of object does not prevent expiring the others"""
        Event.objects.all().delete()
        Event.objects.create(action=EventAction.CUSTOM_PREFIX, app="test", expires=now())
        cache_entry = CacheEntry.objects.create(
            cache_key="cleanup-test", value="value", expires=now() - timedelta(hours=1)
        )

        def fail_sessions(queryset, *args, **kwargs):
            if queryset.model is Session:
                raise RuntimeError("Failed to expire sessions")
            return delete_in_batches(queryset, *args, **kwargs)

        with patch("authentik.core.tasks.delete_in_batches", side_effect=fail_sessions):
            clean_expired_models.send()
        # Events are expired after sessions
        self.assertFalse(Event.objects.including_expired().filter(app="test").exists())
        self.assertFalse(CacheEntry.objects.filter(pk=cache_entry.pk).exists())
        task = Task.objects.filter(actor_name=clean_expired_models.actor_name).latest("mtime")
        self.assertTrue(task.tasklogs.filter(event__icontains="Failed to expire").exists())
        # The task itself still fails once everything has been attempted
        self.assertTrue(task.tasklogs.filter(log_level="error").exists())

    def test_expiring_models_keep_indexes(self):
        """Models that override Meta.indexes must keep ExpiringModel's, or cleanup, which
        orders by expires, scans the whole table"""
        expected = {tuple(index.fields) for index in ExpiringModel.Meta.indexes}
        for model in apps.get_models():
            # Under multi-table inheritance the fields and their indexes live on the parent
            if (
                not issubclass(model, ExpiringModel)
                or model._meta.get_field("expires").model != model
            ):
                continue
            with self.subTest(model=model._meta.label):
                indexes = {tuple(index.fields) for index in model._meta.indexes}
                self.assertLessEqual(expected, indexes)

    def test_clean_temporary_users(self):
        """Test clean_temporary_users task"""
        username = generate_id
        User.objects.create(
            username=username,
            attributes={
                USER_ATTRIBUTE_GENERATED: True,
                USER_ATTRIBUTE_EXPIRES: mktime(now().timetuple()),
            },
        )
        clean_temporary_users.send()
        self.assertFalse(User.objects.filter(username=username))
