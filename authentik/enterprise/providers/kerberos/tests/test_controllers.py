"""Kerberos outpost controller tests"""

from unittest.mock import MagicMock, patch

from django.test import TestCase
from docker.errors import NotFound
from docker.models.containers import Container
from kubernetes.client import ApiClient
from kubernetes.client.exceptions import ApiException
from structlog.testing import capture_logs
from yaml import SafeLoader, load_all, safe_load

from authentik import authentik_version
from authentik.blueprints.tests import reconcile_app
from authentik.enterprise.providers.kerberos.controllers.docker import KerberosDockerController
from authentik.enterprise.providers.kerberos.controllers.kubernetes import (
    KerberosKubernetesController,
)
from authentik.enterprise.providers.kerberos.models import KerberosProvider
from authentik.lib.config import CONFIG
from authentik.lib.generators import generate_id
from authentik.outposts.controllers.base import ControllerException
from authentik.outposts.controllers.k8s.deployment import DeploymentReconciler
from authentik.outposts.controllers.k8s.pvc import PersistentVolumeClaimReconciler
from authentik.outposts.controllers.k8s.service import ServiceReconciler
from authentik.outposts.controllers.k8s.service_monitor import PrometheusServiceMonitorReconciler
from authentik.outposts.controllers.k8s.triggers import NeedsUpdate
from authentik.outposts.controllers.kubernetes import KubernetesController
from authentik.outposts.models import (
    DockerServiceConnection,
    KubernetesServiceConnection,
    Outpost,
    OutpostType,
)
from authentik.outposts.tasks import controller_for_outpost
from authentik.providers.proxy.controllers.docker import ProxyDockerController


class TestKerberosDockerController(TestCase):
    """Kerberos outpost Docker controller tests"""

    @reconcile_app("authentik_outposts")
    def setUp(self):
        self.provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        self.outpost.providers.add(self.provider)

    def test_controller_selected(self):
        self.outpost.service_connection = DockerServiceConnection.objects.create(
            name=generate_id(), local=True
        )
        self.assertEqual(controller_for_outpost(self.outpost), KerberosDockerController)
        self.outpost.service_connection = KubernetesServiceConnection.objects.create(
            name=generate_id(), local=True, kubeconfig={}
        )
        self.assertEqual(controller_for_outpost(self.outpost), KerberosKubernetesController)

    @patch("authentik.outposts.controllers.docker.DockerClient")
    def test_create_container(self, client_cls: MagicMock):
        client = client_cls.return_value
        client.containers.get.side_effect = NotFound("not found")
        client.volumes.get.side_effect = NotFound("not found")
        controller = KerberosDockerController(self.outpost, DockerServiceConnection(name="test"))
        volume = f"ak-outpost-{self.outpost.uuid.hex}-data"

        with (
            self.settings(TEST=False),
            CONFIG.patch(
                "outposts.container_image_base", "ghcr.io/goauthentik/%(type)s:%(version)s"
            ),
        ):
            controller._get_container()

        client.volumes.create.assert_called_once_with(name=volume, labels=controller._get_labels())
        args = client.containers.create.call_args.kwargs
        self.assertEqual(args["image"], f"ghcr.io/goauthentik/kerberos:{authentik_version()}")
        self.assertEqual(args["ports"], {"8888/tcp": "88", "8888/udp": "88"})
        self.assertEqual(args["volumes"], {volume: {"bind": "/data", "mode": "rw"}})
        self.assertEqual(
            args["healthcheck"]["test"], ["CMD", "/authentik", "healthcheck", "kerberos"]
        )
        self.assertEqual(args["environment"]["AUTHENTIK_TOKEN"], self.outpost.token.key)
        self.assertIn("AUTHENTIK_HOST", args["environment"])

    @patch("authentik.outposts.controllers.docker.DockerClient")
    def test_existing_volume_reused(self, client_cls: MagicMock):
        client = client_cls.return_value
        client.containers.get.side_effect = NotFound("not found")
        controller = KerberosDockerController(self.outpost, DockerServiceConnection(name="test"))
        controller._get_container()
        client.volumes.create.assert_not_called()

    @patch("authentik.outposts.controllers.docker.DockerClient")
    def test_image_override(self, client_cls: MagicMock):
        config = self.outpost.config
        config.container_image = "registry.example.com/kerberos:custom"
        self.outpost.config = config
        controller = KerberosDockerController(self.outpost, DockerServiceConnection(name="test"))
        self.assertEqual(controller.get_container_image(), "registry.example.com/kerberos:custom")

    @patch("authentik.outposts.controllers.docker.DockerClient")
    def test_comp_ports(self, client_cls: MagicMock):
        controller = KerberosDockerController(self.outpost, DockerServiceConnection(name="test"))
        published = [{"HostIp": "0.0.0.0", "HostPort": "88"}]  # nosec
        container = MagicMock(
            status="running", ports={"8888/tcp": published, "8888/udp": published}
        )
        with self.settings(TEST=False):
            self.assertFalse(controller._comp_ports(container))
            container.ports = {"8888/tcp": published}
            self.assertTrue(controller._comp_ports(container))

    @patch("authentik.outposts.controllers.docker.DockerClient")
    def test_comp_volume(self, client_cls: MagicMock):
        controller = KerberosDockerController(self.outpost, DockerServiceConnection(name="test"))
        mounted = Container(
            attrs={
                "Mounts": [
                    {
                        "Type": "volume",
                        "Name": f"ak-outpost-{self.outpost.uuid.hex}-data",
                        "Destination": "/data",
                    }
                ]
            }
        )
        self.assertFalse(controller._comp_volume(mounted))
        self.assertTrue(controller._comp_volume(Container(attrs={"Mounts": []})))
        wrong_path = Container(
            attrs={
                "Mounts": [
                    {
                        "Type": "volume",
                        "Name": f"ak-outpost-{self.outpost.uuid.hex}-data",
                        "Destination": "/var/lib/krb5kdc",
                    }
                ]
            }
        )
        self.assertTrue(controller._comp_volume(wrong_path))

    @patch("authentik.outposts.controllers.docker.DockerClient")
    def test_down_keeps_volume(self, client_cls: MagicMock):
        client = client_cls.return_value
        container = client.containers.get.return_value
        container.status = "running"
        controller = KerberosDockerController(self.outpost, DockerServiceConnection(name="test"))
        volume = f"ak-outpost-{self.outpost.uuid.hex}-data"
        with capture_logs() as logs:
            controller.down()
        container.remove.assert_called_once_with(force=True)
        client.volumes.get.return_value.remove.assert_not_called()
        warnings = [log for log in logs if log["log_level"] == "warning"]
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["volume"], volume)
        self.assertEqual(warnings[0]["remove_command"], f"docker volume rm {volume}")
        self.assertIn("principal database and master key stash", warnings[0]["event"])

    @patch("authentik.outposts.controllers.docker.DockerClient")
    def test_static_deployment(self, client_cls: MagicMock):
        controller = KerberosDockerController(self.outpost, DockerServiceConnection(name="test"))
        compose = safe_load(controller.get_static_deployment())
        volume = f"ak-outpost-{self.outpost.uuid.hex}-data"
        service = compose["services"]["authentik_kerberos"]
        self.assertEqual(service["ports"], ["88:8888/tcp", "88:8888/udp"])
        self.assertEqual(service["volumes"], [f"{volume}:/data"])
        self.assertEqual(compose["volumes"], {volume: {}})

    @patch("authentik.outposts.controllers.docker.DockerClient")
    def test_other_types_have_no_volume(self, client_cls: MagicMock):
        proxy = Outpost.objects.create(name=generate_id(), type=OutpostType.PROXY)
        controller = ProxyDockerController(proxy, DockerServiceConnection(name="test"))
        self.assertIsNone(controller.deployment_volume)
        compose = safe_load(controller.get_static_deployment())
        self.assertNotIn("volumes", compose)
        self.assertFalse(controller._comp_volume(Container(attrs={"Mounts": []})))


class TestKerberosKubernetesController(TestCase):
    """Kerberos outpost Kubernetes controller tests"""

    @reconcile_app("authentik_outposts")
    def setUp(self):
        self.provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        self.outpost.providers.add(self.provider)
        self.connection = KubernetesServiceConnection(name="test")

    @CONFIG.patch("outposts.container_image_base", "ghcr.io/goauthentik/%(type)s:%(version)s")
    def test_static_deployment(self):
        controller = KerberosKubernetesController(self.outpost, self.connection, ApiClient())
        with patch.object(
            PrometheusServiceMonitorReconciler, "_crd_exists", MagicMock(return_value=True)
        ):
            manifests = list(load_all(controller.get_static_deployment(), Loader=SafeLoader))
        # Static manifests carry no kind; they follow the reconcile order:
        # secret, persistentvolumeclaim, deployment, service, service-metrics, servicemonitor
        self.assertEqual(len(manifests), 6)
        _, pvc, deployment, service, _, _ = manifests
        claim = f"ak-outpost-{self.outpost.uuid.hex}-data"

        self.assertEqual(pvc["metadata"]["name"], claim)
        self.assertEqual(pvc["spec"]["access_modes"], ["ReadWriteOnce"])
        self.assertEqual(pvc["spec"]["resources"]["requests"], {"storage": "1Gi"})

        self.assertEqual(deployment["spec"]["replicas"], 1)
        self.assertEqual(deployment["spec"]["strategy"]["type"], "Recreate")
        pod = deployment["spec"]["template"]["spec"]
        self.assertEqual(pod["security_context"]["fs_group"], 1000)
        self.assertEqual(pod["security_context"]["fs_group_change_policy"], "OnRootMismatch")
        self.assertEqual(
            [(vol["name"], vol["persistent_volume_claim"]["claim_name"]) for vol in pod["volumes"]],
            [("data", claim)],
        )
        container = pod["containers"][0]
        self.assertEqual(container["image"], f"ghcr.io/goauthentik/kerberos:{authentik_version()}")
        self.assertEqual(
            [(mount["name"], mount["mount_path"]) for mount in container["volume_mounts"]],
            [("data", "/data")],
        )
        self.assertEqual(
            [
                (port["name"], port["container_port"], port["protocol"])
                for port in container["ports"]
            ],
            [("kerberos-tcp", 8888, "TCP"), ("kerberos-udp", 8888, "UDP")],
        )
        for port in container["ports"]:
            self.assertLessEqual(len(port["name"]), 15)
        self.assertTrue(container["security_context"]["run_as_non_root"])

        self.assertEqual(
            [
                (port["name"], port["port"], port["protocol"], port["target_port"])
                for port in service["spec"]["ports"]
            ],
            [("kerberos-tcp", 88, "TCP", 8888), ("kerberos-udp", 88, "UDP", 8888)],
        )

    def test_replicas_forced_to_one(self):
        config = self.outpost.config
        config.kubernetes_replicas = 3
        self.outpost.config = config
        controller = KerberosKubernetesController(self.outpost, self.connection, ApiClient())
        reconciler = DeploymentReconciler(controller)
        with patch.object(reconciler, "logger") as logger:
            deployment = reconciler.get_reference_object()
        self.assertEqual(deployment.spec.replicas, 1)
        logger.warning.assert_called_once_with(
            "Outpost has a persistent volume, ignoring kubernetes_replicas",
            kubernetes_replicas=3,
        )

    def test_default_replicas_no_warning(self):
        controller = KerberosKubernetesController(self.outpost, self.connection, ApiClient())
        reconciler = DeploymentReconciler(controller)
        with patch.object(reconciler, "logger") as logger:
            reconciler.get_reference_object()
        logger.warning.assert_not_called()

    def test_deployment_reconcile_detects_missing_volume(self):
        controller = KerberosKubernetesController(self.outpost, self.connection, ApiClient())
        reconciler = DeploymentReconciler(controller)
        reference = reconciler.get_reference_object()
        current = reconciler.get_reference_object()
        current.spec.template.spec.volumes = None
        current.spec.template.spec.containers[0].volume_mounts = None
        with self.assertRaises(NeedsUpdate):
            reconciler.reconcile(current, reference)
        current = reconciler.get_reference_object()
        current.spec.template.spec.security_context.fs_group_change_policy = "Always"
        with self.assertRaises(NeedsUpdate):
            reconciler.reconcile(current, reference)

    def test_pvc_reconciler_create(self):
        controller = KerberosKubernetesController(self.outpost, self.connection, ApiClient())
        reconciler = PersistentVolumeClaimReconciler(controller)
        reconciler.api = MagicMock()
        reconciler.api.read_namespaced_persistent_volume_claim.side_effect = ApiException(
            status=404
        )
        reconciler.up()
        reconciler.api.create_namespaced_persistent_volume_claim.assert_called_once()
        created = reconciler.api.create_namespaced_persistent_volume_claim.call_args.args[1]
        self.assertEqual(created.metadata.name, f"ak-outpost-{self.outpost.uuid.hex}-data")

    def test_pvc_reconciler_up_to_date(self):
        controller = KerberosKubernetesController(self.outpost, self.connection, ApiClient())
        reconciler = PersistentVolumeClaimReconciler(controller)
        reconciler.api = MagicMock()
        reconciler.api.read_namespaced_persistent_volume_claim.return_value = (
            reconciler.get_reference_object()
        )
        reconciler.up()
        reconciler.api.create_namespaced_persistent_volume_claim.assert_not_called()
        reconciler.api.patch_namespaced_persistent_volume_claim.assert_not_called()
        reconciler.api.delete_namespaced_persistent_volume_claim.assert_not_called()

    def test_pvc_reconciler_label_update(self):
        controller = KerberosKubernetesController(self.outpost, self.connection, ApiClient())
        reconciler = PersistentVolumeClaimReconciler(controller)
        reconciler.api = MagicMock()
        current = reconciler.get_reference_object()
        current.metadata.labels = {}
        reconciler.api.read_namespaced_persistent_volume_claim.return_value = current
        reconciler.up()
        reconciler.api.patch_namespaced_persistent_volume_claim.assert_called_once()
        reconciler.api.delete_namespaced_persistent_volume_claim.assert_not_called()

    def test_pvc_reconciler_never_deletes(self):
        controller = KerberosKubernetesController(self.outpost, self.connection, ApiClient())
        reconciler = PersistentVolumeClaimReconciler(controller)
        reconciler.api = MagicMock()
        claim = f"ak-outpost-{self.outpost.uuid.hex}-data"
        with capture_logs() as logs:
            reconciler.down()
        reconciler.api.delete_namespaced_persistent_volume_claim.assert_not_called()
        warnings = [log for log in logs if log["log_level"] == "warning"]
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["pvc"], claim)
        self.assertEqual(
            warnings[0]["remove_command"],
            f"kubectl delete pvc --namespace {reconciler.namespace} {claim}",
        )
        with self.assertRaises(ControllerException):
            reconciler.delete(reconciler.get_reference_object())

    def test_down_keeps_pvc(self):
        controller = KerberosKubernetesController(self.outpost, self.connection, ApiClient())
        with (
            patch("authentik.outposts.controllers.k8s.pvc.CoreV1Api") as core,
            patch("authentik.outposts.controllers.k8s.deployment.AppsV1Api"),
            patch("authentik.outposts.controllers.k8s.service.CoreV1Api"),
            patch("authentik.outposts.controllers.k8s.secret.CoreV1Api"),
            patch.object(
                PrometheusServiceMonitorReconciler, "_crd_exists", MagicMock(return_value=False)
            ),
        ):
            controller.down()
        core.return_value.delete_namespaced_persistent_volume_claim.assert_not_called()

    def test_other_types_have_no_pvc(self):
        proxy = Outpost.objects.create(name=generate_id(), type=OutpostType.PROXY)
        controller = KubernetesController(proxy, self.connection, ApiClient())
        self.assertTrue(PersistentVolumeClaimReconciler(controller).noop)
        deployment = DeploymentReconciler(controller).get_reference_object()
        pod = deployment.spec.template.spec
        self.assertIsNone(pod.volumes)
        self.assertIsNone(pod.security_context.fs_group)
        self.assertIsNone(deployment.spec.strategy)
        service = ServiceReconciler(controller).get_reference_object()
        self.assertTrue(all(port.protocol == "TCP" for port in service.spec.ports))
