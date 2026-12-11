from unittest.mock import Mock, patch

from django.conf import settings
from django.db import connection
from django.db.backends.signals import connection_created
from django.test import TestCase, TransactionTestCase, override_settings
from django_dramatiq_postgres.middleware import DbConnectionMiddleware
from dramatiq import actor, get_broker

from authentik.tasks.middleware import CurrentTask, MetricsMiddleware
from authentik.tasks.models import Task, TaskLog


class TestWorkerMiddleware(TestCase):

    def test_metrics_multiple_brokers(self):
        """Booting metrics more than once (as e2e tests do per test) must not fail"""
        for _ in range(2):
            metrics = MetricsMiddleware(prefix="authentik")
            metrics.before_worker_boot(get_broker(), None)
            self.assertTrue(hasattr(metrics, "in_progress_messages"))

    def test_task_log(self):
        @actor
        def test_task():
            self = CurrentTask.get_task()
            self.info("foo")

        test_task.send()
        task = Task.objects.filter(actor_name=test_task.actor_name).first()
        logs = list(
            TaskLog.objects.filter(task=task).order_by("timestamp").values_list("event", flat=True)
        )
        self.assertEqual(
            logs,
            [
                "Task has been queued",
                "Task is being processed",
                "foo",
                "Task finished processing without errors",
            ],
        )
        broker = get_broker()
        del broker.actors[test_task.actor_name]

    def test_task_exceptions(self):
        @actor(description="test-helper-exception")
        def test_task():
            raise ValueError("foo")

        test_task.send()
        task = Task.objects.filter(actor_name=test_task.actor_name).first()
        logs = list(
            TaskLog.objects.filter(task=task).order_by("timestamp").values_list("event", flat=True)
        )
        self.assertEqual(
            logs,
            [
                "Task has been queued",
                "Task is being processed",
                "Task has encountered an error: foo",
            ],
        )
        broker = get_broker()
        del broker.actors[test_task.actor_name]


@override_settings(DRAMATIQ={**settings.DRAMATIQ, "test": False})
class TestDbConnectionMiddleware(TransactionTestCase):

    def setUp(self):
        self.middleware = DbConnectionMiddleware()
        self.broker = get_broker()
        # The default, where connections are closed as soon as they're no longer needed
        conn_max_age = patch.dict(connection.settings_dict, {"CONN_MAX_AGE": 0})
        conn_max_age.start()
        self.addCleanup(conn_max_age.stop)
        connection.close()
        connection.ensure_connection()

    def test_task_and_ack_share_connection(self):
        """A task and its ack use one connection, which is closed after the ack"""

        @actor
        def test_task():
            pass

        self.addCleanup(self.broker.actors.pop, test_task.actor_name)
        created = Mock()
        connection_created.connect(created)
        self.addCleanup(connection_created.disconnect, created)
        test_task.send()
        self.assertEqual(created.call_count, 1)
        self.assertIsNone(connection.connection)

    def test_dirty_connection_closed_before_ack(self):
        """A connection a task left outside autocommit is closed before the ack"""
        connection.set_autocommit(False)
        self.middleware.after_process_message(self.broker, None)
        self.assertIsNone(connection.connection)

    def test_open_transaction_closed_before_ack(self):
        """A connection a task left in a transaction Django can't see is closed before the ack"""
        with connection.cursor() as cursor:
            cursor.execute("BEGIN")
        self.middleware.after_process_message(self.broker, None)
        self.assertIsNone(connection.connection)

    def test_failed_task_closed_before_ack(self):
        """The connection of a task that raised is closed before the ack"""
        self.middleware.after_process_message(self.broker, None, exception=ValueError())
        self.assertIsNone(connection.connection)
