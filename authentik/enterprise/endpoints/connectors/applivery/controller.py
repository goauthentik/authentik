from collections.abc import Iterator
from typing import Any

from django.db import transaction
from requests import RequestException
from rest_framework.exceptions import ValidationError

from authentik.core.models import User
from authentik.endpoints.controller import BaseController, Capabilities, ConnectorSyncException
from authentik.endpoints.facts import DeviceFacts, OSFamily
from authentik.endpoints.models import (
    Device,
    DeviceAccessGroup,
    DeviceConnection,
    DeviceUserBinding,
)
from authentik.enterprise.endpoints.connectors.applivery.models import AppliveryConnector as DBC
from authentik.events.utils import sanitize_item
from authentik.lib.utils.http import get_http_session
from authentik.policies.utils import delete_none_values

PAGE_SIZE = 100
SEGMENT_ID_ATTRIBUTE = "io.goauthentik.endpoints.connectors.applivery.segment_id"

_OS_FAMILY_MAP: dict[str, OSFamily] = {
    "android": OSFamily.android,
    "aosp": OSFamily.android,
    "ios": OSFamily.iOS,
    "ipados": OSFamily.iOS,
    "macos": OSFamily.macOS,
    "mac os": OSFamily.macOS,
    "mac os x": OSFamily.macOS,
    "windows": OSFamily.windows,
    "linux": OSFamily.linux,
}

# Policy fields are per-platform; exactly one platform's set is populated per device.
# The `applied`/`device` variants carry what is actually on the device, which can lag
# the assigned policy.
_POLICY_FIELDS = (
    "emmPolicy",
    "admPolicy",
    "aosPolicy",
    "winPolicy",
    "appliedEmmPolicy",
    "deviceEmmPolicy",
    "deviceAdmPolicy",
    "deviceAosPolicy",
    "deviceWinPolicy",
)


class AppliveryController(BaseController[DBC]):
    def __init__(self, connector: DBC) -> None:
        super().__init__(connector)
        self._base_url = self.connector.url.rstrip("/")
        self._session = get_http_session()
        self._session.headers["Authorization"] = f"Bearer {self.connector.token}"
        self._session.headers["Accept"] = "application/json"
        if self.connector.headers_mapping:
            self._session.headers.update(
                sanitize_item(
                    self.connector.headers_mapping.evaluate(
                        user=None,
                        request=None,
                        connector=self.connector,
                    )
                )
            )

    @staticmethod
    def vendor_identifier() -> str:
        return "applivery.io"

    def capabilities(self) -> list[Capabilities]:
        return [Capabilities.ENROLL_AUTOMATIC_API, Capabilities.STAGE_ENDPOINTS]

    def _url(self, path: str) -> str:
        return f"{self._base_url}/organizations/{self.connector.organization_id}{path}"

    # --- fetching ---------------------------------------------------------------

    def _paginate_devices(self) -> Iterator[dict[str, Any]]:
        """Yield device records across the segment tree.

        Applivery pages 1-based and requires `expandTo=children` to include devices in
        child segments. `GET /mdm/devices` returns `{"items": [...], "totalDocs": N}`
        without `hasNextPage`/`nextPage`, though we also support `hasNextPage` if present.
        """
        page = 1
        fetched = 0
        try:
            while True:
                res = self._session.get(
                    self._url("/mdm/devices"),
                    params={
                        "page": page,
                        "limit": PAGE_SIZE,
                        "sort": "createdAt:asc",
                        "subType": "device",
                        "expandTo": "children",
                    },
                )
                res.raise_for_status()
                payload = res.json()
                if not isinstance(payload, dict) or payload.get("status") is False:
                    raise ConnectorSyncException(
                        f"Applivery API returned an error payload on page {page}"
                    )
                body = payload.get("data") or {}
                items = body.get("items") or []
                if page == 1 and not items:
                    self.logger.warning(
                        "Applivery returned no devices. Check that the service account holds "
                        "mdm.global.device.list and has been granted a Segment permission on "
                        "the Global segment.",
                    )
                self.logger.info("Got devices", page=page, count=len(items))
                yield from items
                fetched += len(items)
                if not items:
                    break
                if "hasNextPage" in body:
                    if not body.get("hasNextPage"):
                        break
                    next_page = body.get("nextPage") or page + 1
                    if not isinstance(next_page, int) or next_page <= page:
                        self.logger.warning(
                            "Applivery pagination did not advance, stopping",
                            page=page,
                            next_page=next_page,
                        )
                        break
                    page = next_page
                else:
                    total_docs = body.get("totalDocs")
                    if (isinstance(total_docs, int) and fetched >= total_docs) or len(
                        items
                    ) < PAGE_SIZE:
                        break
                    page += 1
        except RequestException as exc:
            raise ConnectorSyncException(exc) from exc

    def _segment_paths(self) -> dict[int, list[str]] | None:
        """Map segment ID to its path of names from the root.

        Segments come back as one unpaginated tree; IDs are integers and there is no
        parent field, so the hierarchy is only in the nesting. Returns `None` on
        failure so callers skip access-group assignment rather than creating numeric
        fallback groups.
        """
        try:
            res = self._session.get(self._url("/segments"))
            res.raise_for_status()
            payload = res.json()
            if not isinstance(payload, dict) or payload.get("status") is False:
                self.logger.warning("Applivery segments endpoint returned error payload")
                return None
        except RequestException as exc:
            # Inventory is worth more than grouping; carry on without it.
            self.logger.warning("Failed to fetch segments", exc=exc)
            return None

        paths: dict[int, list[str]] = {}

        def walk(nodes: list[dict[str, Any]] | None, prefix: list[str]) -> None:
            for node in nodes or []:
                path = [*prefix, node["name"]]
                paths[node["id"]] = path
                walk(node.get("children"), path)

        walk((payload.get("data") or {}).get("children"), [])
        return paths

    # --- sync -------------------------------------------------------------------

    def sync_endpoints(self) -> None:
        segment_paths: dict[int, list[str]] | None = (
            self._segment_paths() if self.connector.map_segments_access_group else None
        )
        for raw in self._paginate_devices():
            # `enrollment` records are pending enrollment tokens, not hardware.
            if raw.get("subType") == "enrollment":
                continue
            identifier = self.device_identifier(raw)
            if not identifier:
                self.logger.warning(
                    "Device has no serial, UDID or ID, skipping", device_id=raw.get("id")
                )
                continue
            try:
                with transaction.atomic():
                    self.sync_device(raw, identifier, segment_paths)
            except ValidationError as exc:
                self.logger.warning(
                    "Failed to create snapshot for device", identifier=identifier, exc=exc
                )

    def sync_device(
        self,
        raw: dict[str, Any],
        identifier: str,
        segment_paths: dict[int, list[str]] | None,
    ) -> None:
        device = Device.get_or_create(
            identifier=identifier,
            name=self.device_name(raw, identifier),
            defaults={"expiring": False},
        )
        connection, _ = DeviceConnection.objects.update_or_create(
            device=device,
            connector=self.connector,
        )
        if self.connector.map_users:
            self.map_users(raw, device)
        if self.connector.map_segments_access_group and segment_paths is not None:
            self.map_access_group(raw, device, segment_paths)
        connection.create_snapshot(self.convert_device_data(raw, segment_paths))

    # --- identity ---------------------------------------------------------------

    def device_identifier(self, raw: dict[str, Any]) -> str | None:
        """Serial first, so the device merges with Agent/Chrome/Fleet/Intune records for
        the same hardware. Android and BYOD enrollments often omit it."""
        summary = raw.get("summary") or {}
        for candidate in (summary.get("serialNumber"), summary.get("udid"), raw.get("id")):
            if candidate:
                return str(candidate)
        return None

    def device_name(self, raw: dict[str, Any], identifier: str) -> str:
        summary = raw.get("summary") or {}
        name = str(
            raw.get("displayName") or summary.get("name") or summary.get("hostname") or identifier
        )
        # Device.get_or_create matches Q(identifier) | Q(name) and only *prefers* the
        # identifier match, so two devices both named "iPhone" would collapse onto one row.
        if Device.objects.filter(name=name).exclude(identifier=identifier).exists():
            name = f"{name} ({identifier})"
        return name

    # --- mapping ----------------------------------------------------------------

    def map_users(self, raw: dict[str, Any], device: Device) -> None:
        """Bind the assigned Applivery user and prune stale bindings created by this
        connector. Manual bindings (`connector=None`) and bindings from other connectors
        are left untouched."""
        email = (raw.get("mdmUser") or {}).get("email")
        user = User.objects.filter(email__iexact=email).first() if email else None
        if not user:
            DeviceUserBinding.objects.filter(target=device, connector=self.connector).delete()
            return
        DeviceUserBinding.objects.filter(target=device, connector=self.connector).exclude(
            user=user
        ).delete()
        DeviceUserBinding.objects.update_or_create(
            target=device,
            user=user,
            connector=self.connector,
            create_defaults={"is_primary": True, "order": 0},
        )

    def map_access_group(
        self, raw: dict[str, Any], device: Device, segment_paths: dict[int, list[str]]
    ) -> None:
        segment_id = raw.get("segmentId")
        if segment_id is None:
            return
        # DeviceAccessGroup.name is globally unique but segment names are unique only
        # among siblings, so use the full path. Look up by segment ID first so renames
        # in Applivery reuse the existing group rather than creating duplicates.
        path = segment_paths.get(segment_id)
        name = " / ".join(path) if path else str(segment_id)
        group = DeviceAccessGroup.objects.filter(
            attributes__contains={SEGMENT_ID_ATTRIBUTE: segment_id}
        ).first()
        if not group:
            group, _ = DeviceAccessGroup.objects.get_or_create(name=name)
            if group.attributes.get(SEGMENT_ID_ATTRIBUTE) != segment_id:
                group.attributes[SEGMENT_ID_ATTRIBUTE] = segment_id
                group.save(update_fields=["attributes"])
        if device.access_group:
            return
        device.access_group = group
        device.save(update_fields=["access_group"])

    # --- facts ------------------------------------------------------------------

    @staticmethod
    def os_family(summary: dict[str, Any]) -> OSFamily:
        return _OS_FAMILY_MAP.get(str(summary.get("os") or "").lower(), OSFamily.other)

    def map_os(self, summary: dict[str, Any]) -> dict[str, Any]:
        return delete_none_values(
            {
                "family": self.os_family(summary),
                "name": summary.get("os") or None,
                "version": summary.get("osVersion") or None,
            }
        )

    def map_network(self, raw: dict[str, Any], summary: dict[str, Any]) -> dict[str, Any] | None:
        hostname = summary.get("hostname") or summary.get("name") or raw.get("displayName")
        if not hostname:
            # hostname is required when the network block is present
            return None
        interfaces = []
        mac = summary.get("macAddress")
        if mac:
            # hardware_address is required on an interface
            interfaces.append(
                delete_none_values(
                    {
                        "name": "primary",
                        "hardware_address": mac,
                        "ip_addresses": [ip] if (ip := summary.get("ipAddress")) else None,
                    }
                )
            )
        return {"hostname": hostname, "interfaces": interfaces}

    def map_hardware(self, summary: dict[str, Any]) -> dict[str, Any] | None:
        serial = summary.get("serialNumber")
        if not serial:
            # serial is required when the hardware block is present
            return None
        return delete_none_values(
            {
                "serial": serial,
                "model": summary.get("model") or None,
                "manufacturer": summary.get("manufacturer") or None,
            }
        )

    def map_policies(self, raw: dict[str, Any]) -> list[dict[str, Any]]:
        policies = []
        for field in _POLICY_FIELDS:
            policy = raw.get(field)
            if not policy:
                continue
            policies.append(
                delete_none_values(
                    {
                        "field": field,
                        "id": policy.get("id"),
                        "name": policy.get("name"),
                        "version": policy.get("version"),
                    }
                )
            )
        return policies

    def map_vendor(
        self, raw: dict[str, Any], segment_paths: dict[int, list[str]] | None
    ) -> dict[str, Any]:
        summary = raw.get("summary") or {}
        segment_id = raw.get("segmentId")
        path = (segment_paths or {}).get(segment_id) if segment_id is not None else None
        raw_id = raw.get("id")
        compliance = summary.get("compliance")
        is_compliant = (
            compliance.get("isCompliance")
            if isinstance(compliance, dict) and isinstance(compliance.get("isCompliance"), bool)
            else None
        )
        return delete_none_values(
            {
                # Lowercased alongside `udid` so AppliveryStageView lookups are case-consistent.
                "id": str(raw_id).lower() if raw_id else None,
                "type": raw.get("type") or None,
                "udid": (summary.get("udid") or "").lower() or None,
                "imei": summary.get("imei") or None,
                # Applivery defines no values for `state`; stored verbatim, never parsed.
                "state": raw.get("state"),
                # `summary.compliance` shape:
                # {"isCompliance": bool, "details": [...], "security": str, "securityDetails": []}
                "is_compliant": is_compliant,
                "compliance": compliance,
                "supervised": summary.get("supervised"),
                "management_mode": summary.get("managementMode"),
                "tags": raw.get("tags") or [],
                "segment_id": segment_id,
                "segment_name": path[-1] if path else None,
                "segment_path": " / ".join(path) if path else None,
                "policies": self.map_policies(raw) or None,
                "policy_pushed": (raw.get("devicePolicyStatus") or {}).get("pushed"),
                "last_status_report_time": raw.get("lastStatusReportTime"),
                "enrolled_date": raw.get("enrolledDate"),
                "raw": raw.get("_base") if self.connector.include_raw_payload else None,
            }
        )

    def convert_device_data(
        self, raw: dict[str, Any], segment_paths: dict[int, list[str]] | None
    ) -> dict[str, Any]:
        summary = raw.get("summary") or {}
        data = delete_none_values(
            {
                "os": self.map_os(summary) or None,
                "network": self.map_network(raw, summary),
                "hardware": self.map_hardware(summary),
                # Applivery evaluates no disk, firewall or software facts at all.
                "disks": [],
                "software": [],
                "vendor": {self.vendor_identifier(): self.map_vendor(raw, segment_paths)},
            }
        )
        facts = DeviceFacts(data=data)
        facts.is_valid(raise_exception=True)
        return facts.validated_data
