import contextvars
from typing import Any

from django.db import DatabaseError, close_old_connections, connections
from dramatiq.actor import Actor
from dramatiq.broker import Broker, MessageProxy
from dramatiq.message import Message
from dramatiq.middleware.middleware import Middleware
from psycopg.pq import TransactionStatus
from structlog.stdlib import get_logger

from django_dramatiq_postgres.broker import PostgresBroker
from django_dramatiq_postgres.conf import Conf
from django_dramatiq_postgres.models import TaskBase, TaskState


class DbConnectionMiddleware(Middleware):
    def _close_old_connections(self, *args: Any, **kwargs: Any) -> None:
        if Conf().test:
            return
        close_old_connections()

    before_process_message = _close_old_connections
    after_ack = _close_old_connections
    after_nack = _close_old_connections

    def after_process_message(
        self,
        broker: Broker,
        message: MessageProxy,
        *,
        result: Any | None = None,
        exception: BaseException | None = None,
    ) -> None:
        # The ack runs next on this thread and would reopen a connection closed here, so keep
        # it until after_ack, unless the task failed or left it in a transaction or broken.
        if exception is not None or any(
            conn.connection is not None
            and (
                conn.in_atomic_block
                or conn.errors_occurred
                or not conn.get_autocommit()
                or conn.connection.info.transaction_status != TransactionStatus.IDLE
            )
            for conn in connections.all(initialized_only=True)
        ):
            self._close_old_connections()

    def _close_connections(self, *args: Any, **kwargs: Any) -> None:
        connections.close_all()

    before_consumer_thread_shutdown = _close_connections
    before_worker_thread_shutdown = _close_connections
    before_worker_shutdown = _close_connections


class TaskStateBeforeMiddleware(Middleware):
    def before_process_message(self, broker: PostgresBroker, message: Message[Any]) -> None:  # type: ignore[override]
        broker.query_set.filter(
            message_id=message.message_id,
            queue_name=message.queue_name,
            state=TaskState.CONSUMED,
        ).update(
            state=TaskState.PREPROCESS,
        )


class TaskStateAfterMiddleware(Middleware):
    def before_process_message(self, broker: PostgresBroker, message: MessageProxy) -> None:  # type: ignore[override]
        broker.query_set.filter(
            message_id=message.message_id,
            queue_name=message.queue_name,
            state=TaskState.PREPROCESS,
        ).update(
            state=TaskState.RUNNING,
        )

    def after_skip_message(self, broker: PostgresBroker, message: MessageProxy) -> None:  # type: ignore[override]
        broker.query_set.filter(
            message_id=message.message_id,
            queue_name=message.queue_name,
            state=TaskState.RUNNING,
        ).update(
            state=TaskState.POSTPROCESS,
        )

    def after_process_message(
        self,
        broker: PostgresBroker,  # type: ignore[override]
        message: MessageProxy,
        *,
        result: Any | None = None,
        exception: BaseException | None = None,
    ) -> None:
        self.after_skip_message(broker, message)


class FullyQualifiedActorName(Middleware):
    def before_declare_actor(self, broker: Broker, actor: Actor[Any, Any]) -> None:
        actor.actor_name = f"{actor.fn.__module__}.{actor.fn.__name__}"


class CurrentTaskNotFound(Exception):
    """
    Not current task found. Did you call get_task outside a running task?
    """


class CurrentTask(Middleware):
    def __init__(self) -> None:
        self.logger = get_logger(__name__, type(self))

    # This is a list of tasks, so that in tests, when a task calls another task, this acts as a pile
    _TASKS: contextvars.ContextVar[list[TaskBase] | None] = contextvars.ContextVar(
        "_TASKS",
        default=None,
    )

    @classmethod
    def get_task(cls) -> TaskBase:
        task = cls._TASKS.get()
        if not task:
            raise CurrentTaskNotFound()
        return task[-1]

    def before_process_message(self, broker: Broker, message: MessageProxy) -> None:
        tasks = self._TASKS.get()
        if tasks is None:
            tasks = []
        tasks.append(message.options["task"])
        self._TASKS.set(tasks)

    def after_process_message(
        self,
        broker: Broker,
        message: MessageProxy,
        *,
        result: Any | None = None,
        exception: BaseException | None = None,
    ) -> None:
        tasks: list[TaskBase] | None = self._TASKS.get()
        if tasks is None or len(tasks) == 0:
            return

        task = tasks[-1]
        fields_to_exclude = {
            "message_id",
            "queue_name",
            "actor_name",
            "message",
            "state",
            "mtime",
            "retries",
            "eta",
            "result",
            "result_expiry",
        }
        fields_to_update = [
            f.name
            for f in task._meta.get_fields()
            if f.name not in fields_to_exclude
            and f.concrete
            and not f.auto_created
            and not f.many_to_many
        ]
        if fields_to_update:
            try:
                task.save(update_fields=fields_to_update)
            except DatabaseError:
                pass
        self._TASKS.set(tasks[:-1])

    def after_skip_message(self, broker: Broker, message: MessageProxy) -> None:
        self.after_process_message(broker, message)
