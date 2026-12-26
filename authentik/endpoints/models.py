from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from django.core.cache import cache
from django.db import models, transaction
from django.db.models import Case, OuterRef, Q, Subquery, When
from django.utils.timezone import now
from django.utils.translation import gettext_lazy as _
from model_utils.managers import InheritanceManager
from rest_framework.serializers import Serializer
from structlog.stdlib import get_logger

from authentik.admin.files.backends.static import source_icon_url
from authentik.core.models import AttributesMixin
from authentik.flows.models import Stage
from authentik.flows.stage import StageView
from authentik.lib.merge import MERGE_LIST_UNIQUE
from authentik.lib.models import (
    ExpiringModel,
    InheritanceForeignKey,
    InternallyManagedMixin,
    SerializerModel,
)
from authentik.lib.utils.time import timedelta_from_string, timedelta_string_validator
from authentik.policies.models import PolicyBinding, PolicyBindingModel
from authentik.tasks.schedules.common import ScheduleSpec
from authentik.tasks.schedules.models import ScheduledModel
lazy from authentik.endpoints.api.device_access_group import DeviceAccessGroupSerializer
lazy from authentik.endpoints.api.device_connections import DeviceConnectionSerializer
lazy from authentik.endpoints.api.device_fact_snapshots import DeviceFactSnapshotSerializer
lazy from authentik.endpoints.api.stages import EndpointStageSerializer
lazy from authentik.endpoints.controller import BaseController, Capabilities, ConnectorSyncException
lazy from authentik.endpoints.stage import EndpointStageView
lazy from authentik.endpoints.tasks import endpoints_sync

LOGGER = get_logger()
DEVICE_FACTS_CACHE_TIMEOUT = 3600
# Addresses which are never usable to reach a device from the outside
LOCAL_ADDRESS_PREFIXES = ("127.", "::1", "169.254.", "fe80:")


class Device(InternallyManagedMixin, ExpiringModel, AttributesMixin, PolicyBindingModel):
    device_uuid = models.UUIDField(default=uuid4, primary_key=True)

    name = models.TextField(unique=True)
    identifier = models.TextField(unique=True)
    connections = models.ManyToManyField("Connector", through="DeviceConnection")
    access_group = models.ForeignKey(
        "DeviceAccessGroup", null=True, on_delete=models.SET_DEFAULT, default=None
    )

    @staticmethod
    @transaction.atomic
    def get_or_create(identifier: str, name: str, defaults: dict[str, Any] | None = None) -> Device:
        defaults = defaults or {}
        query = Q()
        if identifier:
            query |= Q(identifier=identifier)
        if name:
            query |= Q(name=name)
        if query:
            # Identifier and name can match different devices; the identifier match wins
            device = (
                Device.objects.filter(query)
                .order_by(Case(When(identifier=identifier, then=0), default=1))
                .first()
            )
            if device:
                return device
        return Device.objects.create(name=name, identifier=identifier, **defaults)

    @property
    def cache_key_facts(self):
        return f"goauthentik.io/endpoints/devices/{self.device_uuid}/facts"

    @property
    def cached_facts(self) -> DeviceFactSnapshot:
        if cached := cache.get(self.cache_key_facts):
            return cached
        facts = self.facts
        cache.set(self.cache_key_facts, facts, timeout=DEVICE_FACTS_CACHE_TIMEOUT)
        return facts

    @property
    def facts(self) -> DeviceFactSnapshot:
        data = {}
        last_updated = datetime.fromtimestamp(0, UTC)
        for snapshot_data, snapshort_created in DeviceFactSnapshot.objects.filter(
            snapshot_id__in=Subquery(
                DeviceFactSnapshot.objects.filter(
                    connection__connector=OuterRef("connection__connector"), connection__device=self
                )
                .order_by("-created")
                .values("snapshot_id")[:1]
            )
        ).values_list("data", "created"):
            MERGE_LIST_UNIQUE.merge(data, snapshot_data)
            last_updated = max(last_updated, snapshort_created)
        return DeviceFactSnapshot(data=data, created=last_updated)

    @property
    def facts_data(self) -> dict[str, Any]:
        """Facts of this device, or an empty dict when there are none (yet)"""
        try:
            return self.cached_facts.data or {}
        except KeyError, AttributeError:
            return {}

    @property
    def address(self) -> str | None:
        """Best-effort address to reach this device on, from its most recent facts.
        The reported hostname is preferred over an interface address."""
        network = self.facts_data.get("network") or {}
        if hostname := network.get("hostname"):
            return hostname
        for interface in network.get("interfaces") or []:
            for raw_address in interface.get("ip_addresses") or []:
                # Interface addresses may carry a prefix length
                address = raw_address.partition("/")[0]
                if address.startswith(LOCAL_ADDRESS_PREFIXES):
                    continue
                return address
        return None

    @property
    def primary_user_binding(self) -> DeviceUserBinding | None:
        if hasattr(self, "user_bindings"):
            return next((b for b in self.user_bindings if b.is_primary), None)
        return DeviceUserBinding.objects.filter(target=self, is_primary=True).first()

    def __str__(self):
        return f"Device {self.name} {self.identifier} ({self.pk})"

    class Meta(ExpiringModel.Meta):
        verbose_name = _("Device")
        verbose_name_plural = _("Devices")


class DeviceUserBinding(PolicyBinding):
    is_primary = models.BooleanField(default=False)
    # Used for storing a reference to the connector if this user/group binding was created
    # by a connector and not manually
    connector = models.ForeignKey("Connector", on_delete=models.CASCADE, null=True)

    class Meta:
        verbose_name = _("Device User binding")
        verbose_name_plural = _("Device User bindings")


class DeviceConnection(InternallyManagedMixin, SerializerModel):
    device_connection_uuid = models.UUIDField(default=uuid4, primary_key=True)
    device = models.ForeignKey("Device", on_delete=models.CASCADE)
    connector = models.ForeignKey("Connector", on_delete=models.CASCADE)

    @transaction.atomic
    def create_snapshot(self, data: dict[str, Any]):
        # If this is the first snapshot for this connection, purge the cache
        if not DeviceFactSnapshot.objects.filter(connection=self).exists():
            LOGGER.debug("Purging facts cache for device", device=self.device)
            cache.delete(self.device.cache_key_facts)
        # The latest snapshot of a connection never expires, so a device keeps its facts
        # even when the connector stops reporting. Superseded snapshots start expiring now.
        DeviceFactSnapshot.objects.filter(connection=self, expiring=False).update(
            expiring=True,
            expires=now() + timedelta_from_string(self.connector.snapshot_expiry),
        )
        return DeviceFactSnapshot.objects.create(
            connection=self,
            data=data,
            expiring=False,
        )

    @property
    def serializer(self) -> type[Serializer]:
        return DeviceConnectionSerializer

    class Meta:
        verbose_name = _("Device connection")
        verbose_name_plural = _("Device connections")


class DeviceFactSnapshot(InternallyManagedMixin, ExpiringModel, SerializerModel):
    snapshot_id = models.UUIDField(primary_key=True, default=uuid4)
    connection = models.ForeignKey(DeviceConnection, on_delete=models.CASCADE)
    data = models.JSONField(default=dict)
    created = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Device fact snapshot {self.snapshot_id} from {self.created}"

    @property
    def serializer(self) -> type[Serializer]:
        return DeviceFactSnapshotSerializer

    class Meta(ExpiringModel.Meta):
        verbose_name = _("Device fact snapshot")
        verbose_name_plural = _("Device fact snapshots")


class Connector(ScheduledModel, SerializerModel):
    connector_uuid = models.UUIDField(default=uuid4, primary_key=True)

    name = models.TextField()
    enabled = models.BooleanField(default=True)

    snapshot_expiry = models.TextField(
        default="hours=24",
        validators=[timedelta_string_validator],
    )

    objects = InheritanceManager()

    icon_name: str | None = None

    @property
    def icon_url(self) -> str | None:
        if not self.icon_name:
            return None
        return source_icon_url(self.icon_name)

    @property
    def stage(self) -> type[StageView] | None:
        return None

    @property
    def component(self) -> str:
        raise NotImplementedError

    @property
    def controller(self) -> type[BaseController[Connector]]:
        raise NotImplementedError

    @property
    def schedule_specs(self) -> list[ScheduleSpec]:
        try:
            if Capabilities.ENROLL_AUTOMATIC_API not in self.controller(self).capabilities():
                return []
        except ConnectorSyncException:
            return []
        return [
            ScheduleSpec(
                actor=endpoints_sync,
                uid=self.name,
                args=(self.pk,),
                crontab="3-59/15 * * * *",
                send_on_save=True,
            ),
        ]


class DeviceAccessGroup(AttributesMixin, SerializerModel, PolicyBindingModel):
    name = models.TextField(unique=True)

    @property
    def serializer(self) -> type[Serializer]:
        return DeviceAccessGroupSerializer

    class Meta:
        verbose_name = _("Device access group")
        verbose_name_plural = _("Device access groups")


class StageMode(models.TextChoices):
    """Modes the Stage can operate in"""

    OPTIONAL = "optional"
    REQUIRED = "required"


class EndpointStage(Stage):
    """Stage which associates the currently used device with the current session."""

    connector = InheritanceForeignKey(Connector, on_delete=models.CASCADE)

    mode = models.TextField(choices=StageMode.choices, default=StageMode.OPTIONAL)

    @property
    def view(self) -> type[StageView]:
        return EndpointStageView

    @property
    def serializer(self) -> type[Serializer]:
        return EndpointStageSerializer

    @property
    def component(self) -> str:
        return "ak-endpoints-stage-form"

    class Meta:
        verbose_name = _("Endpoint Stage")
        verbose_name_plural = _("Endpoint Stages")
