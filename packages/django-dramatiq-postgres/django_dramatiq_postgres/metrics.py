import os
import socket
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler
from http.server import HTTPServer as BaseHTTPServer
from importlib import import_module
from ipaddress import IPv6Address, ip_address
from signal import pause
from threading import Thread, current_thread
from typing import Any, cast

from dramatiq.broker import Broker, MessageProxy
from dramatiq.common import current_millis
from dramatiq.message import Message
from dramatiq.middleware.middleware import Middleware
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
    multiprocess,
)
from structlog.stdlib import get_logger

from django_dramatiq_postgres.conf import Conf


class HTTPServerThread(Thread):
    """Base class for a thread which runs an HTTP Server. Mainly used for typing
    the `server` instance variable."""

    server: HTTPServer | None = None


class HTTPServer(BaseHTTPServer):
    def server_bind(self) -> None:
        self.socket.close()

        host, port = self.server_address[:2]
        host = cast(str, host)
        if host == "0.0.0.0" and socket.has_dualstack_ipv6():  # nosec
            host = "::"  # nosec

        # Strip IPv6 brackets
        if host.startswith("[") and host.endswith("]"):
            host = host[1:-1]

        self.server_address = (host, port)

        self.address_family = (
            socket.AF_INET6
            if socket.has_dualstack_ipv6() and isinstance(ip_address(host), IPv6Address)
            else socket.AF_INET
        )

        self.socket = socket.create_server(
            self.server_address,
            family=self.address_family,
            dualstack_ipv6=self.address_family == socket.AF_INET6,
        )

        self.server_name = socket.getfqdn(host)
        self.server_port = port


class _MetricsHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        registry = CollectorRegistry()
        multiprocess.MultiProcessCollector(registry)  # type: ignore[no-untyped-call]
        output = generate_latest(registry)
        self.send_response(200)
        self.send_header("Content-Type", CONTENT_TYPE_LATEST)
        self.end_headers()
        self.wfile.write(output)

    def log_message(self, format: str, *args: Any) -> None:
        logger = get_logger(__name__, type(self))
        logger.debug(format, *args)


class MetricsMiddleware(Middleware):
    handler_class: type[BaseHTTPRequestHandler] = _MetricsHandler

    def __init__(
        self,
        prefix: str,
        labels: list[str] | None = None,
    ) -> None:
        super().__init__()
        self.prefix = prefix
        self.labels: list[str] = labels if labels is not None else ["queue_name", "actor_name"]

        self.delayed_messages: set[str] = set()
        self.message_start_times: dict[str, int] = {}

    @property
    def forks(self) -> list[Callable[[], int]]:
        return [worker_metrics]

    @property
    def registry(self) -> CollectorRegistry | None:
        return REGISTRY

    def before_worker_boot(self, broker: Broker, worker: Any) -> None:
        self.total_messages = Counter(
            f"{self.prefix}_tasks_total",
            "The total number of tasks processed.",
            self.labels,
            registry=self.registry,
        )
        self.total_errored_messages = Counter(
            f"{self.prefix}_tasks_errors_total",
            "The total number of errored tasks.",
            self.labels,
            registry=self.registry,
        )
        self.total_retried_messages = Counter(
            f"{self.prefix}_tasks_retries_total",
            "The total number of retried tasks.",
            self.labels,
            registry=self.registry,
        )
        self.total_rejected_messages = Counter(
            f"{self.prefix}_tasks_rejected_total",
            "The total number of dead-lettered tasks.",
            self.labels,
            registry=self.registry,
        )
        self.in_progress_messages = Gauge(
            f"{self.prefix}_tasks_in_progress",
            "The number of tasks in progress.",
            self.labels,
            registry=self.registry,
            multiprocess_mode="livesum",
        )
        self.in_progress_delayed_messages = Gauge(
            f"{self.prefix}_tasks_delayed_in_progress",
            "The number of delayed tasks in memory.",
            self.labels,
            registry=self.registry,
            multiprocess_mode="livesum",
        )
        self.messages_durations = Histogram(
            f"{self.prefix}_tasks_duration_milliseconds",
            "The time spent processing tasks.",
            self.labels,
            registry=self.registry,
            buckets=(
                5,
                10,
                25,
                50,
                75,
                100,
                250,
                500,
                750,
                1_000,
                2_500,
                5_000,
                7_500,
                10_000,
                30_000,
                60_000,
                600_000,
                900_000,
                1_800_000,
                3_600_000,
                float("inf"),
            ),
        )

    def after_worker_shutdown(self, broker: Broker, worker: Any) -> None:
        # TODO: worker_id
        multiprocess.mark_process_dead(os.getpid())  # type: ignore[no-untyped-call]

    def _make_labels(self, message: MessageProxy | Message[Any]) -> list[str]:
        return [message.queue_name, message.actor_name]

    def after_nack(self, broker: Broker, message: MessageProxy) -> None:
        self.total_rejected_messages.labels(*self._make_labels(message)).inc()

    def after_enqueue(self, broker: Broker, message: Message[Any], delay: int) -> None:
        if "retries" in message.options:
            self.total_retried_messages.labels(*self._make_labels(message)).inc()

    def before_delay_message(self, broker: Broker, message: MessageProxy) -> None:
        self.delayed_messages.add(message.message_id)
        self.in_progress_delayed_messages.labels(*self._make_labels(message)).inc()

    def before_process_message(self, broker: Broker, message: MessageProxy) -> None:
        labels = self._make_labels(message)
        if message.message_id in self.delayed_messages:
            self.delayed_messages.remove(message.message_id)
            self.in_progress_delayed_messages.labels(*labels).dec()

        self.in_progress_messages.labels(*labels).inc()
        self.message_start_times[message.message_id] = current_millis()

    def after_process_message(
        self,
        broker: Broker,
        message: MessageProxy,
        *,
        result: Any | None = None,
        exception: BaseException | None = None,
    ) -> None:
        labels = self._make_labels(message)

        message_start_time = self.message_start_times.pop(message.message_id, current_millis())
        message_duration = current_millis() - message_start_time
        self.messages_durations.labels(*labels).observe(message_duration)

        self.in_progress_messages.labels(*labels).dec()
        self.total_messages.labels(*labels).inc()
        if exception is not None:
            self.total_errored_messages.labels(*labels).inc()

    after_skip_message = after_process_message

    @classmethod
    def run(cls, addr: str, port: int) -> None:
        try:
            server = HTTPServer((addr, port), cls.handler_class)
            thread = cast(HTTPServerThread, current_thread())
            thread.server = server
            server.serve_forever()
        except OSError:
            get_logger(__name__, type(MetricsMiddleware)).warning(
                "Port is already in use, not starting metrics server"
            )


def worker_metrics() -> int:
    import_module(Conf().autodiscovery["setup_module"])
    MetricsMiddleware.run(
        os.getenv("dramatiq_prom_host", "0.0.0.0"),  # nosec
        int(os.getenv("dramatiq_prom_port", "9191")),
    )
    pause()
    return 0
