from datetime import UTC, datetime
from os import environ
from ssl import OPENSSL_VERSION
from time import monotonic
from types import LazyImportType, ModuleType
from typing import Any, TextIO
from unittest.mock import patch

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
_WORKER_BROKER_KEY = pytest.StashKey[Any]()
_WORKER_PATCH_KEY = pytest.StashKey[Any]()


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


def _is_transaction_test(item: Item) -> bool:
    from django.test import TestCase, TransactionTestCase

    cls = getattr(item, "cls", None)
    return (
        isinstance(cls, type)
        and issubclass(cls, TransactionTestCase)
        and not issubclass(cls, TestCase)
    )


def _select_shard_items(
    items: list[Item], current_id: int, total_ids: int
) -> tuple[list[Item], list[Item]]:
    """Partition pytest items across shards while balancing TransactionTestCase tests.

    pytest-django orders TransactionTestCase and LiveServerTestCase items at the end of the suite.
    Contiguous slicing dumps all database-flushing tests into the final shard. Round-robin
    distribution for TransactionTestCase items plus least-loaded class grouping for remaining tests
    keeps shards balanced while preserving setUpTestData grouping and randomized order per shard.
    """
    shard_by_item: dict[int, int] = {}

    tx_index = 0
    non_tx_groups: dict[object, list[Item]] = {}
    for item in items:
        if _is_transaction_test(item):
            shard_by_item[id(item)] = tx_index % total_ids
            tx_index += 1
        else:
            cls = getattr(item, "cls", None)
            group_key: object = cls if cls is not None else item.nodeid
            non_tx_groups.setdefault(group_key, []).append(item)

    shard_loads = [0] * total_ids
    for group in non_tx_groups.values():
        target_shard = min(range(total_ids), key=lambda idx: shard_loads[idx])
        shard_loads[target_shard] += len(group)
        for item in group:
            shard_by_item[id(item)] = target_shard

    selected: list[Item] = []
    deselected: list[Item] = []
    for item in items:
        if shard_by_item[id(item)] == current_id:
            selected.append(item)
        else:
            deselected.append(item)
    return selected, deselected


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: Config, items: list[Item]) -> None:
    current_id = int(environ.get("CI_RUN_ID", "0")) - 1
    total_ids = int(environ.get("CI_TOTAL_RUNS", "0"))

    if total_ids:
        total_tests = len(items)
        selected, deselected = _select_shard_items(items, current_id, total_ids)
        config.hook.pytest_deselected(items=deselected)
        items[:] = selected
        print(
            f" Executing {len(selected)} / {total_tests} tests"
            f" (shard {current_id + 1}/{total_ids})"
        )


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests(*_, **__):
    """Run authentik process setup in xdist workers before Django/tests load."""
    if environ.get("PYTEST_XDIST_WORKER"):
        from authentik.root.setup import setup

        setup()


@pytest.hookimpl(trylast=True)
def pytest_configure(config: Config):
    if environ.get("PYTEST_XDIST_WORKER"):
        from pytest_django.plugin import blocking_manager_key

        from authentik.root.test_runner import patched__get_ct_cached, setup_test_environment

        blocker = config.stash.get(blocking_manager_key, None)
        if blocker is not None:
            with blocker.unblock():
                task_broker = setup_test_environment(config)
        else:
            task_broker = setup_test_environment(config)
        if task_broker is not None:
            config.stash[_WORKER_BROKER_KEY] = task_broker
        guardian_patch = patch("guardian.shortcuts._get_ct_cached", patched__get_ct_cached)
        guardian_patch.start()
        config.stash[_WORKER_PATCH_KEY] = guardian_patch

    # Replace the default terminal reporter
    reporter = config.pluginmanager.get_plugin("terminalreporter")
    if reporter:
        config.pluginmanager.unregister(reporter)
        config.pluginmanager.register(
            RelativeTimeTerminalReporter(config),
            "terminalreporter",
        )


def pytest_unconfigure(config: Config) -> None:
    guardian_patch = config.stash.get(_WORKER_PATCH_KEY, None)
    if guardian_patch is not None:
        guardian_patch.stop()
    task_broker = config.stash.get(_WORKER_BROKER_KEY, None)
    if task_broker is not None:
        task_broker.close()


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
