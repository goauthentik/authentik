"""Test clearing the plaintext of refresh tokens"""

from datetime import timedelta
from importlib import import_module
from json import dumps
from threading import Event, Thread
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch

from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase
from django.utils.timezone import now

from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.models import OAuth2Provider, RefreshToken, hash_refresh_token

migration = import_module(
    "authentik.providers.oauth2.migrations.0041_refresh_token_clear_plaintext"
)


class ClearPlaintextMixin:
    """Create refresh tokens as different versions stored them"""

    def setUp(self):
        self.provider = OAuth2Provider.objects.create(
            name=generate_id(), authorization_flow=create_test_flow()
        )
        self.user = create_test_admin_user()

    def _create(self) -> RefreshToken:
        """Create a token as this version does (hash only)"""
        return RefreshToken.objects.create(
            provider=self.provider,
            user=self.user,
            _id_token=dumps({}),
            auth_time=now(),
            _scope="offline_access",
            expires=now() + timedelta(days=30),
        )

    def _create_plaintext(self, hashed: bool) -> tuple[str, RefreshToken]:
        """Create a token as a previous version did: with a plaintext, and either with a hash
        (the version before this one) or without (versions before refresh tokens were hashed)"""
        token = self._create()
        raw = generate_id()
        RefreshToken.objects.filter(pk=token.pk).update(
            legacy_token=raw, token_hash=hash_refresh_token(raw) if hashed else None
        )
        return raw, token

    def _clear_plaintext(self, batch_size: int = 2):
        with patch.object(migration, "BATCH_SIZE", batch_size):
            migration.clear_plaintext(None, SimpleNamespace(connection=connection))


class TestClearRefreshTokenPlaintext(ClearPlaintextMixin, TestCase):
    """Test clearing the plaintext of refresh tokens"""

    def test_clear_plaintext(self):
        """Tokens with only a plaintext are hashed, tokens issued by the previous version keep
        their hash, and every plaintext is cleared, in several batches"""
        unhashed = [self._create_plaintext(hashed=False) for _ in range(3)]
        previous = self._create_plaintext(hashed=True)
        current = self._create()
        current_hash = current.token_hash
        self.assertIsNotNone(current_hash)
        self._clear_plaintext()
        self.assertFalse(RefreshToken.objects.filter(legacy_token__isnull=False).exists())
        for raw, token in [*unhashed, previous]:
            self.assertEqual(RefreshToken.objects.get(RefreshToken.token_query(raw)).pk, token.pk)
        self.assertEqual(RefreshToken.objects.get(pk=current.pk).token_hash, current_hash)


class TestClearRefreshTokenPlaintextConcurrency(ClearPlaintextMixin, TransactionTestCase):
    """Test clearing the plaintext of refresh tokens while they're deleted concurrently"""

    def test_concurrent_delete(self):
        """A token of a batch deleted concurrently (e.g. by expiry cleanup) doesn't end the
        migration early"""
        tokens = [self._create_plaintext(hashed=False) for _ in range(6)]
        deleted = tokens[0][1].pk
        deleting = Event()
        release = Event()

        def delete():
            try:
                with transaction.atomic():
                    RefreshToken.objects.filter(pk=deleted).delete()
                    deleting.set()
                    release.wait(30)
            finally:
                deleting.set()
                connection.close()

        def release_when_blocked():
            # Commit the deletion once the migration waits for the deleted row's lock
            try:
                deadline = monotonic() + 10
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE datname = current_database() AND wait_event_type = 'Lock'"
                        )
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.01)
            finally:
                release.set()
                connection.close()

        delete_thread = Thread(target=delete)
        delete_thread.start()
        self.assertTrue(deleting.wait(30))
        release_thread = Thread(target=release_when_blocked)
        release_thread.start()
        self._clear_plaintext()
        delete_thread.join(30)
        release_thread.join(30)
        self.assertFalse(RefreshToken.objects.filter(pk=deleted).exists())
        self.assertFalse(RefreshToken.objects.filter(legacy_token__isnull=False).exists())
        for raw, token in tokens[1:]:
            self.assertEqual(RefreshToken.objects.get(RefreshToken.token_query(raw)).pk, token.pk)
