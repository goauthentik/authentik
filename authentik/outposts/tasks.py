"""outpost tasks"""

from hashlib import sha256
from os import R_OK, access
from pathlib import Path
from socket import gethostname
from typing import Any
from urllib.parse import urlparse

from channels.layers import get_channel_layer
from django.core.cache import cache
from django.utils.translation import gettext_lazy as _
from dramatiq.actor import actor
from structlog.stdlib import get_logger
from yaml import safe_load

from authentik.lib.config import CONFIG
from authentik.outposts.consumer import build_outpost_group
from authentik.outposts.controllers.base import BaseController, ControllerException
from authentik.outposts.models import (
    DockerServiceConnection,
    KubernetesServiceConnection,
    Outpost,
    OutpostServiceConnection,
    OutpostType,
    ServiceConnectionInvalid,
)
from authentik.tasks.middleware import CurrentTask

LOGGER = get_logger()
CACHE_KEY_OUTPOST_DOWN = "goauthentik.io/outposts/teardown/%s"


def hash_session_key(session_key: str) -> str:
    """Hash the session key for sending session end signals"""
    return sha256(session_key.encode("ascii")).hexdigest()


def controller_for_outpost(outpost: Outpost) -> type[BaseController] | None:
    """Get a controller for the outpost, when a service connection is defined"""
    if not outpost.service_connection:
        return None
    service_connection = outpost.service_connection
    # Controllers pull in the docker or kubernetes client, only import the one in use
    if isinstance(service_connection, DockerServiceConnection):
        from authentik.providers.ldap.controllers.docker import LDAPDockerController
        from authentik.providers.proxy.controllers.docker import ProxyDockerController
        from authentik.providers.rac.controllers.docker import RACDockerController
        from authentik.providers.radius.controllers.docker import RadiusDockerController

        docker_controllers: dict[str, type[BaseController]] = {
            OutpostType.PROXY: ProxyDockerController,
            OutpostType.LDAP: LDAPDockerController,
            OutpostType.RADIUS: RadiusDockerController,
            OutpostType.RAC: RACDockerController,
        }
        # Only available with the enterprise package
        try:
            from authentik.enterprise.providers.kerberos.controllers.docker import (
                KerberosDockerController,
            )

            docker_controllers[OutpostType.KERBEROS] = KerberosDockerController
        except ImportError:
            pass
        return docker_controllers.get(outpost.type)
    if isinstance(service_connection, KubernetesServiceConnection):
        from authentik.providers.ldap.controllers.kubernetes import LDAPKubernetesController
        from authentik.providers.proxy.controllers.kubernetes import ProxyKubernetesController
        from authentik.providers.rac.controllers.kubernetes import RACKubernetesController
        from authentik.providers.radius.controllers.kubernetes import RadiusKubernetesController

        k8s_controllers: dict[str, type[BaseController]] = {
            OutpostType.PROXY: ProxyKubernetesController,
            OutpostType.LDAP: LDAPKubernetesController,
            OutpostType.RADIUS: RadiusKubernetesController,
            OutpostType.RAC: RACKubernetesController,
        }
        # Only available with the enterprise package
        try:
            from authentik.enterprise.providers.kerberos.controllers.kubernetes import (
                KerberosKubernetesController,
            )

            k8s_controllers[OutpostType.KERBEROS] = KerberosKubernetesController
        except ImportError:
            pass
        return k8s_controllers.get(outpost.type)
    return None


def controller_uses_persistent_volume(outpost: Outpost) -> bool:
    """Whether the outpost's controller declares a persistent volume.

    The volume holds state that can't be recreated (for example a Kerberos realm's
    principal database) and is never deleted with the outpost, so it must not be left
    behind by a re-deployment in a different Kubernetes namespace."""
    controller_type = controller_for_outpost(outpost)
    return bool(controller_type) and bool(getattr(controller_type, "deployment_volume", None))


@actor(description=_("Update cached state of service connection."))
def outpost_service_connection_monitor(connection_pk: Any):
    """Update cached state of a service connection"""
    connection: OutpostServiceConnection = (
        OutpostServiceConnection.objects.filter(pk=connection_pk).select_subclasses().first()
    )
    if not connection:
        return
    cls = None
    if isinstance(connection, DockerServiceConnection):
        from authentik.outposts.controllers.docker import DockerClient

        cls = DockerClient
    if isinstance(connection, KubernetesServiceConnection):
        from authentik.outposts.controllers.kubernetes import KubernetesClient

        cls = KubernetesClient
    if not cls:
        LOGGER.warning("No class found for service connection", connection=connection)
        return
    try:
        with cls(connection) as client:
            state = client.fetch_state()
    except ServiceConnectionInvalid as exc:
        LOGGER.warning("Failed to get client status", exc=exc)
        return
    cache.set(connection.state_key, state, timeout=None)


@actor(description=_("Create/update/monitor/delete the deployment of an Outpost."))
def outpost_controller(outpost_pk: str, action: str = "up", from_cache: bool = False):
    """Create/update/monitor/delete the deployment of an Outpost"""
    self = CurrentTask.get_task()
    logs = []
    if from_cache:
        outpost: Outpost = cache.get(CACHE_KEY_OUTPOST_DOWN % outpost_pk)
        LOGGER.debug("Getting outpost from cache to delete")
    else:
        outpost: Outpost = Outpost.objects.filter(pk=outpost_pk).first()
        LOGGER.debug("Getting outpost from DB")
    if not outpost:
        LOGGER.warning("No outpost")
        return
    try:
        controller_type = controller_for_outpost(outpost)
        if not controller_type:
            return
        with controller_type(outpost, outpost.service_connection) as controller:
            LOGGER.debug("---------------Outpost Controller logs starting----------------")
            logs = getattr(controller, f"{action}_with_logs")()
            LOGGER.debug("-----------------Outpost Controller logs end-------------------")
    except (ControllerException, ServiceConnectionInvalid) as exc:
        self.error(exc)
    else:
        if from_cache:
            cache.delete(CACHE_KEY_OUTPOST_DOWN % outpost_pk)
        self.logs(logs)


@actor(description=_("Ensure that all Outposts have valid Service Accounts and Tokens."))
def outpost_token_ensurer():
    """
    Periodically ensure that all Outposts have valid Service Accounts and Tokens
    """
    self = CurrentTask.get_task()
    all_outposts = Outpost.objects.all()
    for outpost in all_outposts:
        _ = outpost.token
        outpost.build_user_permissions(outpost.user)
    self.info(f"Successfully checked {len(all_outposts)} Outposts.")


@actor(description=_("Send update to outpost"))
def outpost_send_update(pk: Any):
    """Update outpost instance"""
    outpost = Outpost.objects.filter(pk=pk).first()
    if not outpost:
        return
    # Ensure token again, because this function is called when anything related to an
    # OutpostModel is saved, so we can be sure permissions are right
    _ = outpost.token
    outpost.build_user_permissions(outpost.user)
    layer = get_channel_layer()
    group = build_outpost_group(outpost.pk)
    LOGGER.debug("sending update", channel=group, outpost=outpost)
    layer.group_send_blocking(group, {"type": "event.update"})


@actor(description=_("Checks the local environment and create Service connections."))
def outpost_connection_discovery():
    """Checks the local environment and create Service connections."""
    self = CurrentTask.get_task()
    if not CONFIG.get_bool("outposts.discover"):
        self.info("Outpost integration discovery is disabled")
        return
    from docker.constants import DEFAULT_UNIX_SOCKET
    from kubernetes.config.incluster_config import SERVICE_TOKEN_FILENAME
    from kubernetes.config.kube_config import KUBE_CONFIG_DEFAULT_LOCATION

    # Explicitly check against token filename, as that's
    # only present when the integration is enabled
    if Path(SERVICE_TOKEN_FILENAME).exists():
        self.info("Detected in-cluster Kubernetes Config")
        if not KubernetesServiceConnection.objects.filter(local=True).exists():
            self.info("Created Service Connection for in-cluster")
            KubernetesServiceConnection.objects.create(
                name="Local Kubernetes Cluster", local=True, kubeconfig={}
            )
    # For development, check for the existence of a kubeconfig file
    kubeconfig_path = Path(KUBE_CONFIG_DEFAULT_LOCATION).expanduser()
    if kubeconfig_path.exists():
        self.info("Detected kubeconfig")
        kubeconfig_local_name = f"k8s-{gethostname()}"
        if not KubernetesServiceConnection.objects.filter(name=kubeconfig_local_name).exists():
            self.info("Creating kubeconfig Service Connection")
            with kubeconfig_path.open("r", encoding="utf8") as _kubeconfig:
                KubernetesServiceConnection.objects.create(
                    name=kubeconfig_local_name,
                    kubeconfig=safe_load(_kubeconfig),
                )
    unix_socket_path = urlparse(DEFAULT_UNIX_SOCKET).path
    socket = Path(unix_socket_path)
    if socket.exists() and access(socket, R_OK):
        self.info("Detected local docker socket")
        if len(DockerServiceConnection.objects.filter(local=True)) == 0:
            self.info("Created Service Connection for docker")
            DockerServiceConnection.objects.create(
                name="Local Docker connection",
                local=True,
                url=unix_socket_path,
            )


@actor(description=_("Terminate session on all outposts."))
def outpost_session_end(session_id: str):
    layer = get_channel_layer()
    hashed_session_id = hash_session_key(session_id)
    for outpost in Outpost.objects.all():
        LOGGER.info("Sending session end signal to outpost", outpost=outpost)
        group = build_outpost_group(outpost.pk)
        layer.group_send_blocking(
            group,
            {
                "type": "event.session.end",
                "session_id": hashed_session_id,
            },
        )
