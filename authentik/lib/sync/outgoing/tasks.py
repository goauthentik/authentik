from django.core.paginator import Paginator
from django.db.models import Model, QuerySet
from django.db.models.query import Q
from dramatiq.actor import Actor
from dramatiq.composition import group
from dramatiq.errors import Retry
from structlog.stdlib import BoundLogger, get_logger

from authentik.core.expression.exceptions import SkipObjectException
from authentik.core.models import Group, User
from authentik.events.utils import sanitize_item
from authentik.lib.sync.outgoing.base import Direction
from authentik.lib.sync.outgoing.exceptions import (
    BadRequestSyncException,
    BaseSyncException,
    DryRunRejected,
    NotFoundSyncException,
    ObjectLockTimeout,
    StopSync,
    TransientSyncException,
)
from authentik.lib.sync.outgoing.models import OutgoingSyncProvider
from authentik.lib.utils.errors import exception_to_dict
from authentik.lib.utils.reflection import class_to_path, path_to_class
from authentik.lib.utils.time import timedelta_from_string
from authentik.tasks.middleware import CurrentTask
from authentik.tasks.models import Task


class SyncTasks:
    """Container for all sync 'tasks' (this class doesn't actually contain
    tasks due to dramatiq's magic, however exposes a number of functions to be called from tasks)"""

    logger: BoundLogger

    def __init__(self, provider_model: type[OutgoingSyncProvider]) -> None:
        super().__init__()
        self._provider_model = provider_model

    def sync_paginator(
        self,
        current_task: Task,
        provider: OutgoingSyncProvider,
        sync_objects: Actor[[str, int, int, bool], None],
        paginator: Paginator,
        object_type: type[User | Group],
        **options,
    ):
        tasks = []
        time_limit = timedelta_from_string(provider.sync_page_timeout).total_seconds() * 1000
        # List the in-scope primary keys once, then dispatch one message per chunk with a
        # primary key range filter. Each page task only reads its own range, instead of
        # re-running COUNT(*) and an OFFSET page over the full (policy-filtered) queryset.
        pks = list(paginator.object_list.values_list("pk", flat=True))
        page_size = paginator.per_page
        # Without objects, still dispatch a single (empty) page like `paginator.page_range`
        # does, so the page task behaves as before (e.g. it still sets up the client)
        chunks = [pks[start : start + page_size] for start in range(0, len(pks), page_size)]
        for page, chunk in enumerate(chunks or [[]], start=1):
            range_filter = {"pk__gte": chunk[0], "pk__lte": chunk[-1]} if chunk else {}
            page_sync = sync_objects.message_with_options(
                args=(class_to_path(object_type), 1, provider.pk),
                kwargs=range_filter,
                time_limit=time_limit,
                # Assign tasks to the same schedule as the current one
                rel_obj=current_task.rel_obj,
                uid=f"{provider.name}:{object_type._meta.model_name}:{page}",
                **options,
            )
            tasks.append(page_sync)
        return tasks

    def sync(
        self,
        provider_pk: int,
        sync_objects: Actor[[str, int, int, bool], None],
    ):
        """Run full provider sync"""
        task = CurrentTask.get_task()
        self.logger = get_logger().bind(
            provider_type=class_to_path(self._provider_model),
            provider_pk=provider_pk,
        )
        provider: OutgoingSyncProvider = self._provider_model.objects.filter(
            Q(backchannel_application__isnull=False) | Q(application__isnull=False),
            pk=provider_pk,
        ).first()
        if not provider:
            task.warning("No provider found. Is it assigned to an application?")
            return
        task.info("Starting full provider sync")
        self.logger.debug("Starting provider sync")
        with provider.sync_lock as lock_acquired:
            if not lock_acquired:
                task.info("Synchronization is already running. Skipping.")
                self.logger.debug("Failed to acquire sync lock, skipping", provider=provider.name)
                return
            try:
                self._discover(provider, User)
                self._discover(provider, Group)
                users_tasks = group(
                    self.sync_paginator(
                        current_task=task,
                        provider=provider,
                        sync_objects=sync_objects,
                        paginator=provider.get_paginator(User),
                        object_type=User,
                    )
                )
                group_tasks = group(
                    self.sync_paginator(
                        current_task=task,
                        provider=provider,
                        sync_objects=sync_objects,
                        paginator=provider.get_paginator(Group),
                        object_type=Group,
                    )
                )
                users_tasks.run().wait(timeout=provider.get_object_sync_time_limit_ms(User))
                group_tasks.run().wait(timeout=provider.get_object_sync_time_limit_ms(Group))
                self._sync_cleanup(provider, task)
            except TransientSyncException as exc:
                self.logger.warning("transient sync exception", exc=exc)
                task.warning("Sync encountered a transient exception. Retrying", exc=exc)
                raise Retry() from exc
            except BaseSyncException as exc:
                task.error(exc)
                return

    def _discover(self, provider: OutgoingSyncProvider, object_type: type[User | Group]):
        if not provider.discovery_enabled:
            self.logger.info("Discover disbled for provider, skipping")
            return
        client = provider.client_for_model(object_type)
        if not client.can_discover:
            return
        self.logger.debug("starting discover", object_type=object_type._meta.model_name)
        client.discover()

    def _sync_cleanup(self, provider: OutgoingSyncProvider, task: Task):
        """Delete remote objects that are no longer in scope"""
        for object_type in (User, Group):
            try:
                client = provider.client_for_model(object_type)
            except TransientSyncException:
                continue
            # Pass the in-scope queryset as a subquery rather than materializing every
            # PK into a Python set, which scales better and produces a single SQL
            # statement rather than a NOT IN (...) clause with thousands of params.
            in_scope_qs = provider.get_object_qs(object_type).values("pk")
            stale = client.connection_type.objects.filter(provider=provider).exclude(
                **{f"{client.connection_type_query}__pk__in": in_scope_qs}
            )
            for connection in stale:
                try:
                    client.delete(connection.scim_id)
                    task.info(
                        f"Deleted out-of-scope {object_type._meta.verbose_name}",
                        scim_id=connection.scim_id,
                    )
                except NotFoundSyncException:
                    pass
                except TransientSyncException as exc:
                    self.logger.warning("transient error during cleanup", exc=exc)
                    self.logger.warning(
                        "Cleanup encountered a transient exception. Retrying", exc=exc
                    )
                    raise Retry() from exc
                except DryRunRejected as exc:
                    self.logger.info("Rejected dry-run cleanup event", exc=exc)

    def sync_objects(
        self,
        object_type: str,
        page: int,
        provider_pk: int,
        override_dry_run=False,
        **filter,
    ):
        """Sync a single page of a given object type"""
        task = CurrentTask.get_task()
        _object_type: type[Model] = path_to_class(object_type)
        self.logger = get_logger().bind(
            provider_type=class_to_path(self._provider_model),
            provider_pk=provider_pk,
            object_type=object_type,
        )
        provider: OutgoingSyncProvider | None = self._provider_model.objects.filter(
            Q(backchannel_application__isnull=False) | Q(application__isnull=False),
            pk=provider_pk,
        ).first()
        if not provider:
            task.warning("No provider found. Is it assigned to an application?")
            return
        # Override dry run mode if requested, however don't save the provider
        # so that scheduled sync tasks still run in dry_run mode
        if override_dry_run:
            provider.dry_run = False
        try:
            client = provider.client_for_model(_object_type)
        except TransientSyncException:
            return
        queryset = provider.get_object_qs(_object_type, **filter)
        if "pk__gte" in filter or "pk__lte" in filter:
            # Range page from sync_paginator(): the range already bounds the page, so iterate
            # it directly (no COUNT, no OFFSET, and objects that entered the range after it
            # was listed aren't cut off by the page size)
            object_list = queryset
            self.logger.debug(
                "starting sync for range",
                pk_gte=filter.get("pk__gte"),
                pk_lte=filter.get("pk__lte"),
            )
            task.info(
                f"Syncing {_object_type._meta.verbose_name_plural} "
                f"from {filter.get('pk__gte')} to {filter.get('pk__lte')}"
            )
        else:
            paginator = Paginator(queryset, provider.sync_page_size)
            self.logger.debug("starting sync for page", page=page)
            task.info(f"Syncing page {page} of {_object_type._meta.verbose_name_plural}")
            object_list = paginator.page(page).object_list
        for obj in object_list:
            obj: Model
            try:
                client.write_locked(obj)
            except SkipObjectException:
                self.logger.debug("skipping object due to SkipObject", obj=obj)
                continue
            except DryRunRejected as exc:
                task.info(
                    "Dropping mutating request due to dry run",
                    obj=sanitize_item(obj),
                    method=exc.method,
                    url=exc.url,
                    body=exc.body,
                )
            except BadRequestSyncException as exc:
                self.logger.warning("failed to sync object", exc=exc, obj=obj)
                task.warning(
                    f"Failed to sync {str(obj)} due to error: {str(exc)}",
                    obj=sanitize_item(obj),
                    exception=exception_to_dict(exc),
                )
            except ObjectLockTimeout as exc:
                raise Retry() from exc
            except TransientSyncException as exc:
                self.logger.warning("failed to sync object", exc=exc, user=obj)
                task.warning(
                    f"Failed to sync {str(obj)} due to transient error: {str(exc)}",
                    obj=sanitize_item(obj),
                    exception=exception_to_dict(exc),
                )
            except StopSync as exc:
                self.logger.warning("Stopping sync", exc=exc)
                task.warning(
                    f"Stopping sync due to error: {exc.detail()}",
                    obj=sanitize_item(obj),
                )
                break
            except BaseSyncException as exc:
                self.logger.warning("failed to sync object", exc=exc, obj=obj)
                task.warning(
                    f"Failed to sync {str(obj)}: {exc.detail()}",
                    obj=sanitize_item(obj),
                    exception=exception_to_dict(exc),
                )

    def sync_signal_direct_dispatch(
        self,
        task_sync_signal_direct: Actor[[str, str | int, int], None],
        model: str,
        pk: str | int,
    ):
        model_class: type[Model] = path_to_class(model)
        for provider in self._provider_model.objects.filter(
            Q(backchannel_application__isnull=False) | Q(application__isnull=False)
        ):
            task_sync_signal_direct.send_with_options(
                args=(model, pk, provider.pk),
                rel_obj=provider,
                uid=f"{provider.name}:{model_class._meta.model_name}:{pk}:direct",
            )

    def sync_signal_direct(
        self,
        model: str,
        pk: str | int,
        provider_pk: int,
    ):
        task = CurrentTask.get_task()
        self.logger = get_logger().bind(
            provider_type=class_to_path(self._provider_model),
        )
        model_class: type[Model] = path_to_class(model)
        instance = model_class.objects.filter(pk=pk).first()
        if not instance:
            return
        provider: OutgoingSyncProvider | None = self._provider_model.objects.filter(
            Q(backchannel_application__isnull=False) | Q(application__isnull=False),
            pk=provider_pk,
        ).first()
        if not provider:
            task.warning("No provider found. Is it assigned to an application?")
            return
        client = provider.client_for_model(instance.__class__)
        # Check if the object is allowed within the provider's restrictions.
        # The queryset we get from the provider must include the instance we've got given
        # otherwise ignore this provider. We use .exists() rather than `not queryset`
        # because `bool(queryset)` materializes the entire queryset (calls _fetch_all),
        # which is wasteful when we only need to know whether any row matches.
        queryset = provider.get_object_qs(instance.__class__, pk=instance.pk)
        if not queryset.exists():
            return

        try:
            client.write_locked(instance)
        except TransientSyncException as exc:
            raise Retry() from exc
        except SkipObjectException:
            return
        except DryRunRejected as exc:
            self.logger.info("Rejected dry-run event", exc=exc)
        except BaseSyncException as exc:
            self.logger.warning("failed to sync object", exc=exc, obj=instance)
            task.warning(
                f"Failed to sync {str(instance)}: {exc.detail()}",
                obj=sanitize_item(instance),
                exception=exception_to_dict(exc),
            )

    def sync_signal_delete_dispatch(
        self,
        task_sync_signal_delete: Actor[[str, int, str], None],
        model: str,
        mappings: list[tuple[str, str]],
    ):
        model_class: type[Model] = path_to_class(model)
        for provider_pk, identifier in mappings:
            provider: OutgoingSyncProvider | None = self._provider_model.objects.filter(
                pk=provider_pk
            ).first()
            if not provider:
                continue
            task_sync_signal_delete.send_with_options(
                args=(model, identifier, provider_pk),
                rel_obj=provider,
                uid=f"{provider.name}:{model_class._meta.model_name}:{identifier}:delete",
            )

    def sync_signal_delete(
        self,
        model: str,
        identifier: str,
        provider_pk: int,
    ):
        task = CurrentTask.get_task()
        self.logger = get_logger().bind(
            provider_type=class_to_path(self._provider_model),
        )
        model_class: type[Model] = path_to_class(model)
        provider: OutgoingSyncProvider | None = self._provider_model.objects.filter(
            Q(backchannel_application__isnull=False) | Q(application__isnull=False),
            pk=provider_pk,
        ).first()
        if not provider:
            task.warning("No provider found. Is it assigned to an application?")
            return
        client = provider.client_for_model(model_class)

        try:
            client.delete(identifier)
        except NotFoundSyncException as exc:
            self.logger.info(
                "Object not found in remote provider",
                model_name=model_class._meta.model_name,
                identifier=identifier,
                exc=exc,
                provider_pk=provider.pk,
            )
        except TransientSyncException as exc:
            raise Retry() from exc
        except DryRunRejected as exc:
            self.logger.info("Rejected dry-run event", exc=exc)
        except BaseSyncException as exc:
            self.logger.warning("failed to delete object", exc=exc, identifier=identifier)
            task.warning(
                f"Failed to delete {model_class._meta.verbose_name} {identifier}: {exc.detail()}",
                exception=exception_to_dict(exc),
            )

    def sync_signal_m2m_dispatch(
        self,
        task_sync_signal_m2m: Actor[[str, int, str, list[int]], None],
        instance_pk: str,
        action: str,
        pk_set: list[int],
        reverse: bool,
    ):
        for provider in self._provider_model.objects.filter(
            Q(backchannel_application__isnull=False) | Q(application__isnull=False)
        ):
            # reverse: instance is a Group, pk_set is a list of user pks
            # non-reverse: instance is a User, pk_set is a list of groups
            if reverse:
                task_sync_signal_m2m.send_with_options(
                    args=(instance_pk, provider.pk, action, list(pk_set)),
                    rel_obj=provider,
                    uid=f"{provider.name}:group:{instance_pk}:m2m",
                )
            else:
                for pk in pk_set:
                    task_sync_signal_m2m.send_with_options(
                        args=(pk, provider.pk, action, [instance_pk]),
                        rel_obj=provider,
                        uid=f"{provider.name}:group:{pk}:m2m",
                    )

    def sync_signal_m2m(
        self,
        group_pk: str,
        provider_pk: int,
        action: str,
        pk_set: list[int],
    ):
        task = CurrentTask.get_task()
        self.logger = get_logger().bind(
            provider_type=class_to_path(self._provider_model),
        )
        group = Group.objects.filter(pk=group_pk).first()
        if not group:
            return
        provider: OutgoingSyncProvider = self._provider_model.objects.filter(
            Q(backchannel_application__isnull=False) | Q(application__isnull=False),
            pk=provider_pk,
        ).first()
        if not provider:
            task.warning("No provider found. Is it assigned to an application?")
            return

        # Check if the object is allowed within the provider's restrictions.
        # The queryset we get from the provider must include the instance we've got given
        # otherwise ignore this provider. We use .exists() rather than `not queryset`
        # because `bool(queryset)` materializes the entire queryset (calls _fetch_all),
        # which is wasteful when we only need to know whether any row matches.
        queryset: QuerySet = provider.get_object_qs(Group, pk=group_pk)
        if not queryset.exists():
            return

        client = provider.client_for_model(Group)
        try:
            if action == "post_add":
                operation = Direction.add
            elif action == "post_remove":
                operation = Direction.remove
            else:
                self.logger.warning("Unknown group membership action", action=action)
                return
            client.sync_group_membership(group, operation, pk_set)
        except TransientSyncException as exc:
            raise Retry() from exc
        except SkipObjectException:
            return
        except DryRunRejected as exc:
            self.logger.info("Rejected dry-run event", exc=exc)
        except BaseSyncException as exc:
            self.logger.warning("failed to sync object", exc=exc, obj=group)
            task.warning(
                f"Failed to sync {str(group)}: {exc.detail()}",
                obj=sanitize_item(group),
                exception=exception_to_dict(exc),
            )
