"""Kerberos outpost deployment controllers"""

from authentik.outposts.controllers.base import DeploymentPort, DeploymentVolume

# The container runs as an unprivileged user, so krb5kdc listens on 8888 and the
# controllers publish it as the standard Kerberos port 88.
KDC_INNER_PORT = 8888
KDC_PORTS = [
    DeploymentPort(88, "kerberos-tcp", "tcp", KDC_INNER_PORT),
    DeploymentPort(88, "kerberos-udp", "udp", KDC_INNER_PORT),
]
# The realm's principal database and master key stash. Controllers keep this volume when the
# outpost is deleted, because losing it destroys every principal and key in the realm.
KDC_VOLUME = DeploymentVolume(name="data", mount_path="/data")
