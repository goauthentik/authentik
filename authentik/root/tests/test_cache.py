"""in_memory_cache tests"""

from threading import Event, current_thread
from unittest.mock import patch

from django.test import SimpleTestCase

from authentik.root.cache import in_memory_cache


class TestInMemoryCache(SimpleTestCase):
    def test_stale_while_revalidate(self):
        """Fresh values are cached, stale values are served while refreshed in the background"""
        calls = []
        cache = in_memory_cache(key=lambda x: x, timeout=10)

        @cache
        def counter(x):
            calls.append(x)
            return len(calls)

        with patch("authentik.root.cache.monotonic", return_value=0):
            self.assertEqual(counter(1), 1)
            self.assertEqual(counter(1), 1)
        with patch("authentik.root.cache.monotonic", return_value=100):
            # stale value returned immediately, refreshed once in the background
            self.assertEqual(counter(1), 1)
            counter(1)
            # single worker runs tasks in order, so this waits for queued refreshes
            cache._executor.submit(lambda: None).result()
            self.assertEqual(counter(1), 2)
            self.assertEqual(len(calls), 2)
        counter.cache_clear()
        self.assertEqual(counter(1), 3)

    def test_atomic_block_refreshes_synchronously(self):
        """Inside an atomic block, stale entries refresh on the caller's thread"""
        threads = []
        cache = in_memory_cache(key=lambda x: x, timeout=10)

        @cache
        def counter(x):
            threads.append(current_thread())
            return len(threads)

        with (
            patch("authentik.root.cache.connection.in_atomic_block", True),
            patch("authentik.root.cache.monotonic", return_value=0),
        ):
            self.assertEqual(counter(1), 1)
        with (
            patch("authentik.root.cache.connection.in_atomic_block", True),
            patch("authentik.root.cache.monotonic", return_value=100),
        ):
            self.assertEqual(counter(1), 2)
        self.assertEqual(threads, [current_thread(), current_thread()])

    def test_cache_clear_discards_in_flight_refresh(self):
        """A background refresh that started before cache_clear() does not repopulate the cache"""
        started = Event()
        proceed = Event()
        calls = 0
        cache = in_memory_cache(key=lambda x: x, timeout=10)

        @cache
        def counter(x):
            nonlocal calls
            calls += 1
            if calls > 1 and not started.is_set():
                started.set()
                proceed.wait(timeout=5)
            return calls

        with patch("authentik.root.cache.monotonic", return_value=0):
            self.assertEqual(counter(1), 1)
        with patch("authentik.root.cache.monotonic", return_value=100):
            self.assertEqual(counter(1), 1)
            self.assertTrue(started.wait(timeout=5))
            counter.cache_clear()
            proceed.set()
            cache._executor.submit(lambda: None).result()
            # In-flight refresh result (2) was discarded; next call fetches fresh value (3)
            self.assertEqual(counter(1), 3)
