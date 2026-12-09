"""Outposts work without the enterprise package"""

from importlib import reload
from unittest.mock import patch

from django.test import TestCase

from authentik.outposts.api import outposts as outposts_api
from authentik.outposts.models import (
    DockerServiceConnection,
    KubernetesServiceConnection,
    Outpost,
    OutpostType,
)
from authentik.outposts.tasks import controller_for_outpost
from authentik.providers.proxy.controllers.docker import ProxyDockerController
from authentik.providers.proxy.controllers.kubernetes import ProxyKubernetesController
from authentik.providers.proxy.models import ProxyProvider

# Setting a module to None in sys.modules makes importing it raise ImportError, as if the
# enterprise package wasn't installed.
WITHOUT_KERBEROS = {
    "authentik.enterprise.providers.kerberos.models": None,
    "authentik.enterprise.providers.kerberos.controllers.docker": None,
    "authentik.enterprise.providers.kerberos.controllers.kubernetes": None,
}


class TestOutpostsWithoutEnterprise(TestCase):
    """Outposts work without the enterprise package"""

    def test_controllers(self):
        """Other outpost types still get their controllers; Kerberos gets none"""
        docker = DockerServiceConnection.objects.create(name="docker", url="unix://")
        k8s = KubernetesServiceConnection.objects.create(name="k8s", kubeconfig={})
        proxy = Outpost(name="proxy", type=OutpostType.PROXY)
        kerberos = Outpost(name="kerberos", type=OutpostType.KERBEROS)
        with patch.dict("sys.modules", WITHOUT_KERBEROS):
            for connection, proxy_controller in [
                (docker, ProxyDockerController),
                (k8s, ProxyKubernetesController),
            ]:
                proxy.service_connection = connection
                kerberos.service_connection = connection
                with self.subTest(connection=connection.name):
                    self.assertIs(controller_for_outpost(proxy), proxy_controller)
                    self.assertIsNone(controller_for_outpost(kerberos))

    def test_provider_types(self):
        """The outpost API loads, and Kerberos outposts serve no provider type"""
        try:
            with patch.dict("sys.modules", WITHOUT_KERBEROS):
                module = reload(outposts_api)
                self.assertIsNone(module.KerberosProvider)
                types = module.outpost_provider_types()
                self.assertNotIn(OutpostType.KERBEROS, types)
                self.assertIs(types[OutpostType.PROXY], ProxyProvider)
        finally:
            reload(outposts_api)
        self.assertIn(OutpostType.KERBEROS, outposts_api.outpost_provider_types())
