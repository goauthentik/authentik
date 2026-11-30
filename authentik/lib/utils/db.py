"""authentik database utilities"""

import gc
from collections.abc import Generator

from django.db import reset_queries, transaction
from django.db.models import Model, QuerySet
from django.db.models.deletion import Collector


def chunked_queryset[T: Model](queryset: QuerySet[T], chunk_size: int = 1_000) -> Generator[T]:
    if not queryset.exists():
        return

    def get_chunks(qs: QuerySet) -> Generator[QuerySet[T]]:
        qs = qs.order_by("pk")
        pks = qs.values_list("pk", flat=True)
        # The outer queryset.exists() guard can race with a concurrent
        # transaction that deletes the last matching row (or with a
        # different isolation-level snapshot), so by the time this
        # generator starts iterating the queryset may be empty and
        # pks[0] would raise IndexError and crash the caller. Using
        # .first() returns None on an empty queryset, which we bail
        # out on cleanly. See goauthentik/authentik#21643.
        start_pk = pks.first()
        if start_pk is None:
            return
        while True:
            try:
                end_pk = pks.filter(pk__gte=start_pk)[chunk_size]
            except IndexError:
                break
            yield qs.filter(pk__gte=start_pk, pk__lt=end_pk)
            start_pk = end_pk
        yield qs.filter(pk__gte=start_pk)

    for chunk in get_chunks(queryset):
        reset_queries()
        gc.collect()
        yield from chunk.iterator(chunk_size=chunk_size)


def _is_index_leading(model: type[Model], field_name: str) -> bool:
    """Whether a full (not partial) index starts with `field_name`, so Postgres can read rows in
    that order instead of sorting every match"""
    field = model._meta.get_field(field_name) if field_name != "pk" else model._meta.pk
    if field.primary_key or field.unique or field.db_index:
        return True
    return any(
        index.fields and index.fields[0].lstrip("-") == field.name and index.condition is None
        for index in model._meta.indexes
    )


class LockingCollector(Collector):
    """Collector that locks the rows it cascades to before collecting what references them.

    Django collects the rows referencing a deleted row before it deletes it. A row that starts
    referencing it in between is not collected, and the deferred foreign key check then fails
    the deleting transaction on commit. With the referenced row locked first, the transaction
    adding the reference either committed before and is collected, or waits for the deletion
    and fails its own foreign key check instead."""

    def collect(self, objs, *args, **kwargs):
        if isinstance(objs, QuerySet) and not self.can_fast_delete(objs):
            objs = objs.select_for_update(of=("self",))
        return super().collect(objs, *args, **kwargs)


def delete_in_batches[T: Model](
    queryset: QuerySet[T], batch_size: int = 1_000, order_by: str = "pk"
) -> int:
    """Delete matching rows in short transactions, returning the target model's count.

    Call outside an enclosing transaction to release locks after each batch. Use only
    for models that do not require instance-level delete/expiration hooks; Django's
    deletion signals and cascades still run. Rows locked by another transaction are
    skipped and may need a later cleanup run.
    """
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    if not _is_index_leading(queryset.model, order_by):
        raise ValueError(f"{queryset.model._meta.label} has no index starting with {order_by}")

    # SELECT FOR UPDATE also selects the write database when routers are configured.
    queryset = queryset.select_for_update(skip_locked=True, of=("self",))
    database = queryset.db
    queryset = queryset.using(database)
    deleted_total = 0
    while True:
        with transaction.atomic(using=database):
            # Order by the column the filter ranges over, so Postgres scans just that index
            # range. Without an order, Postgres may pick a sequential scan that reads most of
            # the table when matching rows aren't spread evenly through it.
            pks = list(queryset.order_by(order_by).values_list("pk", flat=True)[:batch_size])
            if not pks:
                return deleted_total
<<<<<<< HEAD
            # Hold the locks through Django's collector and DELETE so that a cache
            # refresh cannot race with deletion after the expiration check.
            _, counts = queryset.filter(pk__in=pks).delete()
            deleted_total += counts.get(queryset.model._meta.label, 0)
=======
            # Hold the locks through the collector and DELETE so that a cache refresh
            # cannot race with deletion after the expiration check.
            collector = LockingCollector(using=database, origin=queryset)
            collector.collect(queryset.model._base_manager.using(database).filter(pk__in=pks))
            _, counts = collector.delete()
            deleted = counts.get(queryset.model._meta.label, 0)
            # Locked rows that don't get deleted (a trigger, an inconsistent index) would be
            # selected again forever. Raise to roll back this batch instead of looping.
            if deleted == 0:
                raise RuntimeError(
                    f"Locked {len(pks)} {queryset.model._meta.label} rows but deleted none"
                )
            deleted_total += deleted


def distinct_values(queryset: QuerySet, field: str) -> list:
    """Return the distinct non-null values of `field` in `queryset` as the database returns
    them, in ascending order.

    `SELECT DISTINCT` reads every row. When `field` is indexed and has few distinct values,
    stepping from each value to the next through the index reads one index entry per value
    instead, which is far cheaper on large tables such as events. This is the recursive query
    from https://wiki.postgresql.org/wiki/Loose_indexscan, with the queryset's filters applied
    at each step. Those filters may only use the queryset's own table."""
    if len(queryset.query.alias_map) > 1:
        raise ValueError("distinct_values cannot filter through a join")
    db = connections[queryset.db]
    table = db.ops.quote_name(queryset.model._meta.db_table)
    column = f"{table}.{db.ops.quote_name(queryset.model._meta.get_field(field).column)}"
    try:
        where, params = queryset.query.get_compiler(using=queryset.db).compile(queryset.query.where)
    except EmptyResultSet:
        return []
    except FullResultSet:
        where, params = "", ()
    where = f"AND {where}" if where else ""
    with db.cursor() as cursor:
        cursor.execute(
            f"""
            WITH RECURSIVE distinct_values(value) AS (
                SELECT MIN({column}) FROM {table} WHERE TRUE {where}
                UNION ALL
                SELECT (
                    SELECT MIN({column}) FROM {table}
                    WHERE {column} > distinct_values.value {where}
                )
                FROM distinct_values WHERE value IS NOT NULL
            )
            SELECT value FROM distinct_values WHERE value IS NOT NULL
            """,  # nosec: identifiers come from the model and values are in params
            (*params, *params),
        )
        return [value for (value,) in cursor.fetchall()]


def distinct_values_containing(queryset: QuerySet, field: str, needle: str) -> list[str]:
    """Return distinct strings containing the substring, ignoring case."""
    needle = needle.casefold()
    return [value for value in distinct_values(queryset, field) if needle in value.casefold()]
>>>>>>> 08dbc2b31 (core: optimize deletion of expired objects (#28174))
