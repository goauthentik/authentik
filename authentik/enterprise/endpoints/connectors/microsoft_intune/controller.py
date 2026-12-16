from asyncio import run
from typing import Any

lazy from msgraph.generated.models.managed_device import ManagedDevice
lazy from msgraph.graph_service_client import GraphServiceClient

from authentik.endpoints.controller import BaseController, Capabilities
from authentik.endpoints.facts import OSFamily
from authentik.endpoints.models import Device, DeviceConnection
from authentik.enterprise.endpoints.connectors.microsoft_intune.models import (
    MicrosoftIntuneConnector,
)
from authentik.policies.utils import delete_none_values
lazy from authentik.enterprise.providers.microsoft_entra.clients.base import entity_as_dict

_OS_FAMILY_MAP: dict[str, OSFamily] = {
    "windows": OSFamily.windows,
    "ios": OSFamily.iOS,
    "macos": OSFamily.macOS,
    "mac os x": OSFamily.macOS,
    "android": OSFamily.android,
    "linux": OSFamily.linux,
    "chromeos": OSFamily.linux,
}


class MicrosoftIntuneController(BaseController):

    def __init__(self, connector: MicrosoftIntuneConnector):
        super().__init__(connector)
        self.credentials = connector.microsoft_credentials()

    @staticmethod
    def vendor_identifier() -> str:
        return "intune.microsoft.com"

    def capabilities(self) -> list[Capabilities]:
        return [Capabilities.ENROLL_AUTOMATIC_API, Capabilities.STAGE_ENDPOINTS]

    def client(self):
        return GraphServiceClient(**self.credentials)

    def sync_endpoints(self):
        client = self.client()
        devices = run(client.device_management.managed_devices.get())
        next_link = True
        while next_link:
            for dev in devices.value:
                serial = dev.serial_number or dev.id
                device = Device.get_or_create(
                    identifier=serial, name=dev.device_name, defaults={"expiring": False}
                )
                connection, _ = DeviceConnection.objects.update_or_create(
                    device=device,
                    connector=self.connector,
                )
                connection.create_snapshot(self.map_device_data(dev))
            next_link = devices.odata_next_link
            if not next_link:
                break
            devices = run(client.device_management.managed_devices.with_url(next_link).get())

    @staticmethod
    def _os_family(operating_system: str | None) -> OSFamily:
        if not operating_system:
            return OSFamily.other
        return _OS_FAMILY_MAP.get(operating_system.lower(), OSFamily.other)

    def map_device_data(self, device: ManagedDevice) -> dict[str, Any]:
        os_family = self._os_family(device.operating_system)
        return {
            "os": delete_none_values(
                {
                    "version": device.os_version,
                    "name": device.operating_system,
                    "family": os_family,
                }
            ),
            "disks": [
                # 'virtual' disk, intune doesn't give us per disk info, just a general
                # `is_encrypted` field
                {
                    "name": f"virtual@{self.vendor_identifier()}",
                    "mountpoint": "/",
                    "encryption_enabled": device.is_encrypted,
                },
            ],
            "network": delete_none_values({"hostname": device.device_name, "interfaces": []}),
            "hardware": delete_none_values(
                {
                    "model": device.model,
                    "manufacturer": device.manufacturer,
                    "serial": device.serial_number,
                    "memory_bytes": device.physical_memory_in_bytes,
                }
            ),
            "software": [],
            "vendor": {
                self.vendor_identifier(): entity_as_dict(device),
            },
        }
