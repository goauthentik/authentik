"""Base Controller"""

from dataclasses import dataclass

from structlog.stdlib import get_logger

from authentik import authentik_build_hash, authentik_version
from authentik.events.logs import LogEvent, capture_logs
from authentik.lib.config import CONFIG
from authentik.lib.tracing.exceptions import TracingIgnoredException
from authentik.outposts.models import (
    Outpost,
    OutpostServiceConnection,
    OutpostServiceConnectionState,
)

FIELD_MANAGER = "goauthentik.io"


class ControllerException(TracingIgnoredException):
    """Exception raised when anything fails during controller run"""


@dataclass
class DeploymentPort:
    """Info about deployment's single port."""

    port: int
    name: str
    protocol: str
    inner_port: int | None = None


# GID the outpost images run as
OUTPOST_GID = 1000


@dataclass
class DeploymentVolume:
    """A persistent volume mounted into the outpost container.

    Controllers create it on deploy but never delete it on teardown, since it holds state
    that can't be recreated (for example a Kerberos realm's principal database)."""

    name: str
    mount_path: str
    size: str = "1Gi"


class BaseClient:
    """Base class for custom clients"""

    def fetch_state(self) -> OutpostServiceConnectionState:
        """Get state, version info"""
        raise NotImplementedError

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        """Cleanup after usage"""


class BaseController:
    """Base Outpost deployment controller"""

    deployment_ports: list[DeploymentPort]
    # Class attribute, not just an instance attribute, so the volume can be checked on the
    # controller class before it's instantiated (e.g. to refuse namespace changes).
    deployment_volume: DeploymentVolume | None = None
    client: BaseClient
    outpost: Outpost
    connection: OutpostServiceConnection

    def __init__(self, outpost: Outpost, connection: OutpostServiceConnection):
        self.outpost = outpost
        self.connection = connection
        self.logger = get_logger()
        self.deployment_ports = []
        self.metrics_ports = [
            DeploymentPort(9300, "http-metrics", "tcp"),
        ]

    @property
    def volume_name(self) -> str:
        """Name of the persistent volume (Docker volume or PVC). Based on the outpost UUID
        rather than its name, so renaming the outpost doesn't orphan the volume."""
        if not self.deployment_volume:
            raise ValueError("Outpost has no persistent volume")
        return f"ak-outpost-{self.outpost.uuid.hex}-{self.deployment_volume.name}"

    def up(self):
        """Called by scheduled task to reconcile deployment/service/etc"""
        raise NotImplementedError

    def up_with_logs(self) -> list[LogEvent]:
        """Call .up() but capture all log output and return it."""
        with capture_logs() as logs:
            self.up()
        return logs

    def down(self):
        """Handler to delete everything we've created"""
        raise NotImplementedError

    def down_with_logs(self) -> list[LogEvent]:
        """Call .down() but capture all log output and return it."""
        with capture_logs() as logs:
            self.down()
        return logs

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        """Cleanup after usage"""
        if hasattr(self, "client"):
            self.client.__exit__(exc_type, exc_value, traceback)

    def get_static_deployment(self) -> str:
        """Return a static deployment configuration"""
        raise NotImplementedError

    def get_container_image(self) -> str:
        """Get container image to use for this outpost"""
        if self.outpost.config.container_image is not None:
            return self.outpost.config.container_image

        image_name_template: str = CONFIG.get("outposts.container_image_base")
        return image_name_template % {
            "type": self.outpost.type,
            "version": authentik_version(),
            "build_hash": authentik_build_hash(),
        }
