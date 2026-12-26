import math
from datetime import UTC, datetime
from os import environ
from ssl import OPENSSL_VERSION
from time import monotonic
from types import LazyImportType, ModuleType
from typing import Any, TextIO

import freezegun.api
import pytest
from cryptography.hazmat.backends.openssl.backend import backend
from pytest import Config, Item, TerminalReporter
lazy from cryptography.x509.verification import PolicyBuilder
lazy from django.utils import translation

from authentik import authentik_full_version
from tests.decorators import get_local_ip
lazy from authentik.admin.utils import get_system_settings
lazy from authentik.brands.utils import get_brand_for_request
lazy from authentik.enterprise.license import LicenseKey

IS_CI = "CI" in environ


# This is a fork of freezegun's `_get_module_attributes`
def module_attributes_without_lazy_imports(module: ModuleType) -> list[tuple[str, Any]]:
    attributes: list[tuple[str, Any]] = []
    try:
        names = dir(module)
        namespace = getattr(module, "__dict__", {})
    except ImportError, TypeError:
        return attributes
    for name in names:
        if type(namespace.get(name)) is LazyImportType:
            continue
        try:
            attributes.append((name, getattr(module, name)))
        except ImportError, AttributeError, TypeError:
            continue
    return attributes


@pytest.hookimpl(hookwrapper=True)
def pytest_sessionstart(*_, **__):
    """Clear the console ahead of the pytest output starting"""
    if not IS_CI:
        print("\x1b[2J\x1b[H")
    freezegun.api._get_module_attributes = module_attributes_without_lazy_imports
    # Pre-warm cryptography's PyO3 PyDateTime type cache with the real
    # datetime class. If the first extraction happens under @freeze_time
    # (e.g. in MTLSStageTests), PyO3 caches freezegun's FakeDatetime,
    # which breaks every later test that passes a real datetime into
    # cryptography ("TypeError: 'datetime' object is not an instance
    # of 'FakeDatetime'"). The discard is intentional — only side
    # effect needed is the type-cache initialization.
    PolicyBuilder().time(datetime.now(tz=UTC))
    yield


@pytest.hookimpl(trylast=True)
def pytest_report_header(*_, **__):
    """Add authentik version to pytest output"""
    return [
        f"authentik version: {authentik_full_version()}",
        f"OpenSSL version: {OPENSSL_VERSION}, FIPS: {backend._fips_enabled}",
        f"Local IP: {get_local_ip()} (Detected as {get_local_ip(override=False)})",
    ]


@pytest.hookimpl(trylast=True)
def pytest_runtest_setup(item: Item):
    """In-memory caches and active translations outlive each test's transaction rollback, so start
    every test clean. This runs after fixture setup."""
    get_brand_for_request.cache_clear()
    get_system_settings.cache_clear()
    LicenseKey.cached_summary.cache_clear()
    translation.deactivate()


def pytest_collection_modifyitems(config: Config, items: list[Item]) -> None:
    current_id = int(environ.get("CI_RUN_ID", "0")) - 1
    total_ids = int(environ.get("CI_TOTAL_RUNS", "0"))

    if total_ids:
        num_tests = len(items)
        matrix_size = math.ceil(num_tests / total_ids)

        start = current_id * matrix_size
        end = (current_id + 1) * matrix_size

        deselected_items = items[:start] + items[end:]
        config.hook.pytest_deselected(items=deselected_items)
        items[:] = items[start:end]
        print(f" Executing {start} - {end} tests")


@pytest.hookimpl(trylast=True)
def pytest_configure(config: Config):
    # Replace the default terminal reporter
    reporter = config.pluginmanager.get_plugin("terminalreporter")
    if reporter:
        config.pluginmanager.unregister(reporter)
        config.pluginmanager.register(
            RelativeTimeTerminalReporter(config),
            "terminalreporter",
        )


class RelativeTimeTerminalReporter(TerminalReporter):
    _start_time: None | float

    def __init__(self, config: Config, file: TextIO | None = None):
        super().__init__(config, file)
        self._start_time = None

    def pytest_runtest_logstart(self, nodeid, location):
        # Set start time on the first test
        if self._start_time is None:
            self._start_time = monotonic()
        super().pytest_runtest_logstart(nodeid, location)

    def _locationline(self, nodeid, fspath, lineno, domain):
        original = super()._locationline(nodeid, fspath, lineno, domain)
        if self._start_time is None:
            return original
        elapsed = monotonic() - self._start_time
        minutes, seconds = divmod(elapsed, 60)
        timestamp = f"{int(minutes):02d}:{seconds:06.3f}"
        return f"[+{timestamp}] {original}"
