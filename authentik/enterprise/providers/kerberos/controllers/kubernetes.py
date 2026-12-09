"""Kerberos Provider Kubernetes Controller"""

from authentik.enterprise.providers.kerberos.controllers import KDC_PORTS, KDC_VOLUME
from authentik.outposts.controllers.kubernetes import KubernetesClient, KubernetesController
from authentik.outposts.models import KubernetesServiceConnection, Outpost


class KerberosKubernetesController(KubernetesController):
    """Kerberos Provider Kubernetes Controller"""

    # Class attribute so the volume is visible without instantiating (see BaseController)
    deployment_volume = KDC_VOLUME

    def __init__(
        self,
        outpost: Outpost,
        connection: KubernetesServiceConnection,
        client: KubernetesClient | None = None,
    ):
        super().__init__(outpost, connection, client)
        self.deployment_ports = list(KDC_PORTS)
