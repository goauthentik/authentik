"""Kerberos Provider Docker Controller"""

from authentik.enterprise.providers.kerberos.controllers import KDC_PORTS, KDC_VOLUME
from authentik.outposts.controllers.docker import DockerController
from authentik.outposts.models import DockerServiceConnection, Outpost


class KerberosDockerController(DockerController):
    """Kerberos Provider Docker Controller"""

    # Class attribute so the volume is visible without instantiating (see BaseController)
    deployment_volume = KDC_VOLUME

    def __init__(self, outpost: Outpost, connection: DockerServiceConnection):
        super().__init__(outpost, connection)
        self.deployment_ports = list(KDC_PORTS)
