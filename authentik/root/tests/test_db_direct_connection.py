"""Tests for the recovery of the direct database alias's connections."""

from copy import deepcopy

from django.db import DEFAULT_DB_ALIAS, OperationalError, connections
from django.db.utils import load_backend
from django.test import TransactionTestCase

from authentik.lib.config import CONFIG, DIRECT_DB_ALIAS, django_db_config


class TestDirectConnectionRecovery(TransactionTestCase):
    """A thread's direct connection that the server closed, as a restart or failover does,
    is replaced at its next use instead of failing it."""

    def _direct_wrapper(self, **overrides):
        """A connection like connections[DIRECT_DB_ALIAS], to the test database. It takes
        the connection lifetime settings from django_db_config()'s direct alias, so the
        test checks what's deployed."""
        with CONFIG.patch("postgresql.direct.port", CONFIG.get("postgresql.port")):
            direct = django_db_config()[DIRECT_DB_ALIAS]
        settings_dict = deepcopy(connections[DEFAULT_DB_ALIAS].settings_dict)
        for key in ("CONN_MAX_AGE", "CONN_HEALTH_CHECKS"):
            settings_dict[key] = direct[key]
        settings_dict.update(overrides)
        # Its own connection, under the default alias: the tests have no direct alias,
        # and contrib.postgres's connection_created handler looks the alias up
        wrapper = load_backend(settings_dict["ENGINE"]).DatabaseWrapper(
            settings_dict, DEFAULT_DB_ALIAS
        )
        self.addCleanup(wrapper.close)
        return wrapper

    def _backend_pid(self, wrapper) -> int:
        with wrapper.cursor() as cursor:
            cursor.execute("SELECT pg_backend_pid()")
            return cursor.fetchone()[0]

    def _terminate(self, pid: int):
        with connections[DEFAULT_DB_ALIAS].cursor() as cursor:
            cursor.execute("SELECT pg_terminate_backend(%s, 5000)", [pid])

    def test_closed_connection_replaced(self):
        """The connection the server closed is replaced at the next request or task."""
        wrapper = self._direct_wrapper()
        pid = self._backend_pid(wrapper)
        self._terminate(pid)
        # What close_old_connections() does between requests and tasks
        wrapper.close_if_unusable_or_obsolete()
        self.assertNotEqual(self._backend_pid(wrapper), pid)

    def test_closed_connection_without_health_checks(self):
        """Without health checks, the next request or task gets the closed connection."""
        wrapper = self._direct_wrapper(CONN_HEALTH_CHECKS=False)
        self._terminate(self._backend_pid(wrapper))
        wrapper.close_if_unusable_or_obsolete()
        with self.assertRaises(OperationalError):
            self._backend_pid(wrapper)
