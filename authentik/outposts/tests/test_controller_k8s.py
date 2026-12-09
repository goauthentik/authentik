"""Kubernetes controller tests"""

from unittest.mock import MagicMock, patch

from django.test import TestCase
from kubernetes.client import ApiClient, V1DeploymentStrategy, V1PodSecurityContext
from yaml import SafeLoader, load_all

from authentik.blueprints.tests import reconcile_app
from authentik.lib.generators import generate_id
from authentik.outposts.apps import MANAGED_OUTPOST
from authentik.outposts.controllers.base import DeploymentPort
from authentik.outposts.controllers.k8s.deployment import DeploymentReconciler
from authentik.outposts.controllers.k8s.service_monitor import PrometheusServiceMonitorReconciler
from authentik.outposts.controllers.k8s.triggers import NeedsUpdate
from authentik.outposts.controllers.kubernetes import KubernetesController
from authentik.outposts.models import KubernetesServiceConnection, Outpost, OutpostType


class KubernetesControllerTests(TestCase):
    """Kubernetes controller tests"""

    @reconcile_app("authentik_outposts")
    def setUp(self) -> None:
        self.outpost = Outpost.objects.create(
            name="test",
            type=OutpostType.PROXY,
        )
        self.integration = KubernetesServiceConnection(name="test")

    def test_gen_name(self):
        """Ensure the generated name is valid"""
        controller = KubernetesController(
            Outpost.objects.filter(managed=MANAGED_OUTPOST).first(),
            self.integration,
            # Pass something not-none as client so we don't
            # attempt to connect to K8s as that's not needed
            client=ApiClient(),
        )
        rec = DeploymentReconciler(controller)
        self.assertEqual(rec.name, "ak-outpost-authentik-embedded-outpost")

        controller.outpost.name = generate_id()
        self.assertLess(len(rec.name), 64)

        # Test custom naming template
        _cfg = controller.outpost.config
        _cfg.object_naming_template = ""
        controller.outpost.config = _cfg
        self.assertEqual(rec.name, f"outpost-{controller.outpost.uuid.hex}")
        self.assertLess(len(rec.name), 64)

    def test_deployment_server_defaults_up_to_date(self):
        """A deployment without a volume isn't outdated because the API server filled in
        the default strategy and left the pod security context without fsGroup"""
        controller = KubernetesController(self.outpost, self.integration, client=ApiClient())
        # Same ports as the proxy controller, which can't be built without a cluster
        controller.deployment_ports = [DeploymentPort(9000, "http", "tcp")]
        reconciler = DeploymentReconciler(controller)
        reference = reconciler.get_reference_object()
        current = reconciler.get_reference_object()
        current.spec.strategy = V1DeploymentStrategy(type="RollingUpdate")
        current.spec.template.spec.security_context = V1PodSecurityContext()
        try:
            reconciler.reconcile(current, reference)
        except NeedsUpdate:
            self.fail("Deployment without a volume needs an update after server defaults")

    def test_static(self):
        self.controller = KubernetesController(
            self.outpost,
            self.integration,
            # Pass something not-none as client so we don't
            # attempt to connect to K8s as that's not needed
            client=ApiClient(),
        )
        with patch.object(
            PrometheusServiceMonitorReconciler, "_crd_exists", MagicMock(return_value=True)
        ):
            manifest = self.controller.get_static_deployment()
        manifests = list(load_all(manifest, Loader=SafeLoader))
        self.assertEqual(len(manifests), 5)
