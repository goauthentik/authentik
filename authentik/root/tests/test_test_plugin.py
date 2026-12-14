from types import SimpleNamespace
from typing import cast

from django.test import SimpleTestCase, TestCase, TransactionTestCase
from pytest import Item

from authentik.root.test_plugin import _select_shard_items


class _DummyUnitA(TestCase):
    pass


class _DummyUnitB(TestCase):
    pass


class _DummyTxA(TransactionTestCase):
    pass


class _DummyTxB(TransactionTestCase):
    pass


def _make_item(cls: type | None, name: str) -> Item:
    return cast(Item, SimpleNamespace(cls=cls, nodeid=name))


class TestPluginSharding(SimpleTestCase):
    """Verify CI shard selection partitions tests completely and balances TransactionTestCase."""

    def test_partition_completeness_and_tx_balance(self) -> None:
        items: list[Item] = []
        # Mirror pytest-django order: fast TestCase classes first, TransactionTestCase last.
        for i in range(12):
            items.append(_make_item(_DummyUnitA, f"unit_a_{i}"))
        for i in range(8):
            items.append(_make_item(_DummyUnitB, f"unit_b_{i}"))
        items.append(_make_item(None, "plain_func_0"))
        for i in range(15):
            items.append(_make_item(_DummyTxA, f"tx_a_{i}"))
        for i in range(5):
            items.append(_make_item(_DummyTxB, f"tx_b_{i}"))

        total_shards = 5
        seen_ids: list[str] = []
        tx_counts: list[int] = []
        for shard in range(total_shards):
            selected, deselected = _select_shard_items(items, shard, total_shards)
            self.assertEqual(len(selected) + len(deselected), len(items))
            seen_ids.extend(item.nodeid for item in selected)
            tx_counts.append(sum(1 for item in selected if item.nodeid.startswith("tx_")))

        # Every item executes in exactly one shard.
        self.assertEqual(sorted(seen_ids), sorted(item.nodeid for item in items))
        # All 20 TransactionTestCase items spread evenly (4 per shard), never piled into the last.
        self.assertEqual(tx_counts, [4, 4, 4, 4, 4])

    def test_testcase_class_stays_grouped(self) -> None:
        items = [_make_item(_DummyUnitA, f"unit_a_{i}") for i in range(6)]
        counts = [len(_select_shard_items(items, shard, 3)[0]) for shard in range(3)]
        self.assertEqual(sorted(counts), [0, 0, 6])
