"""authentik Sentry integration"""

from contextlib import contextmanager
from logging import ERROR, INFO
from typing import Any

import sentry_sdk
from django.conf import settings
from sentry_sdk import HttpTransport, get_current_scope
from sentry_sdk.integrations.argv import ArgvIntegration
from sentry_sdk.integrations.django import DjangoIntegration
from sentry_sdk.integrations.dramatiq import DramatiqIntegration
from sentry_sdk.integrations.logging import LoggingIntegration
from sentry_sdk.integrations.socket import SocketIntegration
from sentry_sdk.integrations.stdlib import StdlibIntegration
from sentry_sdk.integrations.threading import ThreadingIntegration
from sentry_sdk.traces import BAGGAGE_HEADER_NAME, SENTRY_TRACE_HEADER_NAME
from structlog.stdlib import get_logger

from authentik import authentik_build_hash, authentik_version
from authentik.lib.config import CONFIG
from authentik.lib.tracing.common import AttributeSpan, Tracer
from authentik.lib.tracing.exceptions import should_ignore_exception
from authentik.lib.utils.http import authentik_user_agent
from authentik.lib.utils.reflection import get_env

LOGGER = get_logger()
_root_path = CONFIG.get("web.path", "/")
# Roughly what Sentry SDK 2.x collected with send_default_pii=False
_DATA_COLLECTION_NO_PII = {
    "user_info": False,
    "http_bodies": [],
    "cookies": {"mode": "off"},
    "http_headers": {
        "request": {"mode": "denylist", "terms": ["forwarded", "-ip", "remote-", "via", "-user"]}
    },
    "database_query_data": False,
}


class _SentryTransport(HttpTransport):
    """Custom sentry transport with custom user-agent"""

    def __init__(self, options: dict[str, Any]) -> None:
        super().__init__(options)
        self._auth = self.parsed_dsn.to_auth(authentik_user_agent())


def _traces_sampler(sampling_context: dict) -> float:
    """Custom sampler to ignore certain routes"""
    path = sampling_context.get("asgi_scope", {}).get("path", "")
    _type = sampling_context.get("asgi_scope", {}).get("type", "")
    # Ignore all healthcheck routes
    if path.startswith(f"{_root_path}-/health") or path.startswith(f"{_root_path}-/metrics"):
        return 0
    if _type == "websocket":
        return 0
    if CONFIG.get_bool("debug"):
        return 1
    return float(CONFIG.get("error_reporting.sample_rate", 0.1))


def _before_send(event: dict, hint: dict) -> dict | None:
    """Check if error is one this branch of authentik ignores, and drop it if so"""
    exc_value = None
    if "exc_info" in hint:
        _, exc_value, _ = hint["exc_info"]
        if should_ignore_exception(exc_value):
            LOGGER.debug("dropping exception", exc=exc_value)
            return None
    if event.get("logger") in [
        "asyncio",
        "multiprocessing",
        "django.security.DisallowedHost",
        "paramiko.transport",
    ]:
        return None
    LOGGER.debug("sending event to sentry", exc=exc_value, source_logger=event.get("logger", None))
    if settings.DEBUG:
        return None
    return event


class SentryTracer(Tracer):
    """Tracer backed by the Sentry SDK, reporting crashes to error_reporting.sentry_dsn.
    With `tracing=False` Sentry only reports errors, leaving tracing to another backend"""

    def __init__(self, tracing: bool = True) -> None:
        self.tracing = tracing

    def setup_pre_fork(self) -> None:
        """Configure and initialize the Sentry SDK"""
        init_args: dict[str, Any] = {}
        if self.tracing:
            init_args = {
                "traces_sampler": _traces_sampler,
                "profile_session_sample_rate": float(
                    CONFIG.get("error_reporting.sample_rate", 0.1)
                ),
                "profile_lifecycle": "trace",
            }
        if not CONFIG.get_bool("error_reporting.send_pii", False):
            init_args["data_collection"] = _DATA_COLLECTION_NO_PII
        sentry_sdk.init(
            dsn=CONFIG.get("error_reporting.sentry_dsn"),
            environment=CONFIG.get("error_reporting.environment", "customer"),
            integrations=[
                ArgvIntegration(),
                DjangoIntegration(
                    cache_spans=self.tracing,
                    middleware_spans=self.tracing,
                    signals_spans=self.tracing,
                ),
                DramatiqIntegration(),
                # No longer enabled by default; keep the 2.x behavior of
                # error events from log records, without Sentry logs
                LoggingIntegration(level=None, event_level=ERROR, breadcrumb_level=INFO),
                SocketIntegration(),
                StdlibIntegration(),
                ThreadingIntegration(),
            ],
            before_send=_before_send,
            release=f"authentik@{authentik_version()}",
            transport=_SentryTransport,
            **init_args,
            **CONFIG.get_dict_from_b64_json("error_reporting.extra_args", {}),
        )
        sentry_sdk.set_tag("authentik.build_hash", authentik_build_hash("tagged"))
        sentry_sdk.set_tag("authentik.env", get_env())
        sentry_sdk.set_tag("authentik.component", "backend")

    def record_exception(self, exc: Exception) -> None:
        sentry_sdk.capture_exception(exc)

    def get_http_meta(self) -> dict[str, str]:
        scope = get_current_scope()
        meta = {SENTRY_TRACE_HEADER_NAME: scope.get_traceparent() or ""}
        if bag := scope.get_baggage():
            meta[BAGGAGE_HEADER_NAME] = bag.serialize()
        return meta

    def set_tag(self, key: str, value: Any) -> None:
        sentry_sdk.set_tag(key, value)

    @contextmanager
    def start_span(self, op: str, name: str | None = None):
        with sentry_sdk.start_span(name=name or op, attributes={"sentry.op": op}) as span:
            yield AttributeSpan(span)
