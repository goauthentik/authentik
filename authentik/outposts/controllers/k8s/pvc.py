"""Kubernetes PersistentVolumeClaim Reconciler"""

from typing import TYPE_CHECKING

from kubernetes.client import (
    CoreV1Api,
    V1PersistentVolumeClaim,
    V1PersistentVolumeClaimSpec,
    V1VolumeResourceRequirements,
)

from authentik.outposts.controllers.base import FIELD_MANAGER, ControllerException
from authentik.outposts.controllers.k8s.base import KubernetesObjectReconciler

if TYPE_CHECKING:
    from authentik.outposts.controllers.kubernetes import KubernetesController


class PersistentVolumeClaimReconciler(KubernetesObjectReconciler[V1PersistentVolumeClaim]):
    """Kubernetes PersistentVolumeClaim Reconciler, for outposts with a persistent volume.

    The claim is created but never deleted: it holds state that can't be recreated, such as a
    Kerberos realm's principal database and master key stash."""

    def __init__(self, controller: KubernetesController) -> None:
        super().__init__(controller)
        self.api = CoreV1Api(controller.client)

    @property
    def noop(self) -> bool:
        return self.is_embedded or self.controller.deployment_volume is None

    @staticmethod
    def reconciler_name() -> str:
        return "persistentvolumeclaim"

    @property
    def name(self) -> str:
        return self.controller.volume_name

    def get_reference_object(self) -> V1PersistentVolumeClaim:
        volume = self.controller.deployment_volume
        return V1PersistentVolumeClaim(
            metadata=self.get_object_meta(name=self.name),
            spec=V1PersistentVolumeClaimSpec(
                access_modes=["ReadWriteOnce"],
                resources=V1VolumeResourceRequirements(requests={"storage": volume.size}),
            ),
        )

    def down(self):
        """Keep the claim, and tell the administrator how to remove it"""
        if self.noop:
            return
        self.logger.warning(
            "Keeping the outpost's PersistentVolumeClaim. It holds the outpost's persistent "
            "state, such as a Kerberos realm's principal database and master key stash. "
            "Remove it manually once it's no longer needed.",
            pvc=self.name,
            namespace=self.namespace,
            remove_command=f"kubectl delete pvc --namespace {self.namespace} {self.name}",
        )

    def create(self, reference: V1PersistentVolumeClaim):
        return self.api.create_namespaced_persistent_volume_claim(
            self.namespace, reference, field_manager=FIELD_MANAGER
        )

    def delete(self, reference: V1PersistentVolumeClaim):
        # Only reached when a JSON patch or label change can't be applied in place. Deleting
        # the claim would delete its data, so refuse instead.
        raise ControllerException(
            f"Refusing to delete PersistentVolumeClaim {reference.metadata.name}, since it "
            "holds the outpost's persistent state"
        )

    def retrieve(self) -> V1PersistentVolumeClaim:
        return self.api.read_namespaced_persistent_volume_claim(self.name, self.namespace)

    def update(self, current: V1PersistentVolumeClaim, reference: V1PersistentVolumeClaim):
        # Most of a claim's spec is immutable, so only patch its metadata
        return self.api.patch_namespaced_persistent_volume_claim(
            current.metadata.name,
            self.namespace,
            {"metadata": {"labels": reference.metadata.labels}},
            field_manager=FIELD_MANAGER,
        )
