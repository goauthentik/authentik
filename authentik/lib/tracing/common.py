"""Shared tracer protocol and no-op fallback"""

from collections.abc import Callable
from contextlib import contextmanager
from functools import wraps
from typing import Any, ParamSpec, Protocol, TypeVar

# Set by lifecycle/gunicorn.conf.py before the app is preloaded, to tell
# AuthentikCoreConfig.ready() to defer setup_post_fork() to gunicorn's post_fork hook
TRACER_DEFER_POSTFORK_ENV_VAR = "AUTHENTIK_TRACER_DEFER_POSTFORK"

P = ParamSpec("P")
R = TypeVar("R")


class Span(Protocol):
    """Structural interface every tracer's span-like object satisfies"""

    description: str | None

    def set_data(self, key: str, value: Any) -> None:
        pass


class NoOpSpan:
    """Span yielded by the no-op tracer"""

    description: str | None = None

    def set_data(self, key: str, value: Any) -> None:
        pass


class AttributeSpan:
    """Wraps a span that only carries attributes (OpenTelemetry, Sentry SDK 3+)
    to expose the set_data/description API"""

    def __init__(self, span: Any):
        self._span = span
        self._description: str | None = None

    def set_data(self, key: str, value: Any) -> None:
        self._span.set_attribute(key, str(value))

    @property
    def description(self) -> str | None:
        return self._description

    @description.setter
    def description(self, value: str) -> None:
        self._description = value
        self._span.set_attribute("description", str(value))


class Tracer:
    """Base tracer: the protocol every tracer follows, and the no-op fallback used
    when no error-reporting backend is configured"""

    def setup_pre_fork(self) -> None:
        pass

    def setup_post_fork(self) -> None:
        pass

    def record_exception(self, exc: Exception) -> None:
        pass

    def get_http_meta(self) -> dict[str, str]:
        return {}

    def set_tag(self, key: str, value: Any) -> None:
        pass

    @contextmanager
    def start_span(self, op: str, name: str | None = None):
        yield NoOpSpan()

    def instrument(
        self, arg_annotate: list[str] | None = None
    ) -> Callable[[Callable[P, R]], Callable[P, R]]:
        """Decorator to trace a function"""

        def wrapper_outer(func: Callable[P, R]) -> Callable[P, R]:

            @wraps(func)
            def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
                with self.start_span(f"{func.__module__}.{func.__qualname__}") as span:
                    if arg_annotate:
                        for arg in arg_annotate:
                            span.set_data(arg, kwargs.get(arg))
                    return func(*args, **kwargs)

            return wrapper

        return wrapper_outer
