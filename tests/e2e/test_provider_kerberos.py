"""Kerberos KDC outpost e2e tests"""

from base64 import b64encode
from dataclasses import asdict
from unittest.mock import patch

from docker.errors import NotFound
from docker.models.containers import Container
from docker.models.volumes import Volume

from authentik.enterprise.providers.kerberos.controllers.docker import KerberosDockerController
from authentik.enterprise.providers.kerberos.models import KERBEROS_ENCTYPES, KerberosProvider
from authentik.lib.config import CONFIG
from authentik.lib.generators import generate_id
from authentik.outposts.models import (
    DockerServiceConnection,
    Outpost,
    OutpostConfig,
    OutpostType,
)
from authentik.root.test_runner import get_docker_tag
from tests.live import E2ETestCase

REALM = "AUTHENTIK.TEST"
KDC_PORT = 8888
KDC_UID = "1000"

# Client-side enctype lists. The KDC must accept the first and refuse the other two.
CLIENT_AES_SHA2 = " ".join(KERBEROS_ENCTYPES)
CLIENT_RC4 = "rc4-hmac"
CLIENT_AES_SHA1 = "aes256-cts-hmac-sha1-96 aes128-cts-hmac-sha1-96"
ETYPE_REFUSED = "KDC has no support for encryption type"


def client_krb5_conf(kdc: str, enctypes: str, tcp: bool = False) -> str:
    """krb5.conf for the client container. The weak-crypto switches are on so the client
    really offers RC4 and AES-SHA1 when asked to, and any refusal comes from the KDC.
    With `tcp`, the client skips UDP."""
    # 1 byte: every request is over the limit, so the client only uses TCP
    udp_limit = "udp_preference_limit = 1" if tcp else ""
    return f"""[libdefaults]
    default_realm = {REALM}
    dns_lookup_kdc = false
    dns_lookup_realm = false
    rdns = false
    allow_weak_crypto = true
    allow_rc4 = true
    permitted_enctypes = {enctypes}
    default_tkt_enctypes = {enctypes}
    default_tgs_enctypes = {enctypes}
    {udp_limit}

[realms]
    {REALM} = {{
        kdc = {kdc}:{KDC_PORT}
    }}
"""


class TestProviderKerberos(E2ETestCase):
    """Kerberos KDC outpost e2e tests"""

    def setUp(self):
        super().setUp()
        self.volumes: list[Volume] = []
        self.password = generate_id()
        self.provider = KerberosProvider.objects.create(name=generate_id(), realm=REALM)
        self.outpost = Outpost.objects.create(
            name=generate_id(),
            type=OutpostType.KERBEROS,
            _config=asdict(OutpostConfig(authentik_host=self.live_server_url, log_level="debug")),
        )
        self.outpost.providers.add(self.provider)

    def tearDown(self):
        super().tearDown()
        for volume in self.volumes:
            # The base class only removes running containers. A KDC that exited still holds
            # the volume.
            for container in self.docker_client.containers.list(
                all=True, filters={"volume": volume.name}
            ):
                container.remove(force=True)
            try:
                volume.remove(force=True)
            except NotFound:
                pass

    def create_volume(self) -> Volume:
        volume = self.docker_client.volumes.create(
            name=f"ak-test-kerberos-{generate_id(12).lower()}", labels=self.docker_labels
        )
        self.volumes.append(volume)
        return volume

    def start_kdc(self, volume: Volume) -> Container:
        """Start the KDC on the test network, with `volume` as its `/data`"""
        return self.run_container(
            image=self.get_container_image("ghcr.io/goauthentik/dev-kerberos"),
            name=f"kdc-{generate_id(12).lower()}",
            environment={"AUTHENTIK_TOKEN": self.outpost.token.key},
            volumes={volume.name: {"bind": "/data", "mode": "rw"}},
        )

    def exec(self, container: Container, cmd: str, **kwargs) -> tuple[int, str]:
        exit_code, output = container.exec_run(["sh", "-c", cmd], **kwargs)
        return exit_code, output.decode()

    def kadmin(self, kdc: Container, query: str) -> str:
        exit_code, output = self.exec(kdc, f'kadmin.local -q "{query}"')
        self.assertEqual(exit_code, 0, output)
        return output

    def key_enctypes(self, kdc: Container, principal: str) -> set[str]:
        """Enctypes of the keys `principal` has in the KDC database"""
        output = self.kadmin(kdc, f"getprinc {principal}")
        # Lines look like "Key: vno 1, aes256-cts-hmac-sha384-192"
        return {
            line.split(",", 1)[1].strip()
            for line in output.splitlines()
            if line.startswith("Key: ")
        }

    def file_modes(self, kdc: Container) -> dict[str, tuple[str, str]]:
        """Owner and mode of the realm directory and everything in it"""
        exit_code, output = self.exec(kdc, f"stat -c '%n %u %a' /data/{REALM} /data/{REALM}/*")
        self.assertEqual(exit_code, 0, output)
        modes = {}
        for line in output.splitlines():
            path, uid, mode = line.rsplit(" ", 2)
            modes[path] = (uid, mode)
        return modes

    def assert_private(self, kdc: Container):
        modes = self.file_modes(kdc)
        realm_dir = f"/data/{REALM}"
        self.assertEqual(modes.pop(realm_dir), (KDC_UID, "700"))
        self.assertIn(f"{realm_dir}/stash", modes)
        self.assertIn(f"{realm_dir}/principal", modes)
        for path, owner_mode in modes.items():
            self.assertEqual(owner_mode, (KDC_UID, "600"), path)

    def start_client(self) -> Container:
        """Start a stock Debian container with the MIT client tools installed"""
        client = self.run_container(
            image=self.pinned_image("krb5-client", "e2e/compose.yml"),
            command=["sleep", "infinity"],
            environment={"DEBIAN_FRONTEND": "noninteractive"},
        )
        exit_code, output = self.exec(
            client,
            "apt-get update -qq && apt-get install -qq -y --no-install-recommends krb5-user",
        )
        self.assertEqual(exit_code, 0, output)
        return client

    def kinit(self, client: Container, conf: str) -> tuple[int, str]:
        """Write `conf` to the client and run kinit as alice with it, with tracing on"""
        conf_path = f"/tmp/krb5-{generate_id(8)}.conf"  # nosec
        encoded = b64encode(conf.encode()).decode()
        exit_code, output = self.exec(client, f"echo {encoded} | base64 -d > {conf_path}")
        self.assertEqual(exit_code, 0, output)
        return self.exec(
            client,
            f"kdestroy -A >/dev/null 2>&1; echo '{self.password}' | kinit alice@{REALM} 2>&1"
            " && klist -e",
            environment={"KRB5_CONFIG": conf_path, "KRB5_TRACE": "/dev/stdout"},
        )

    def test_kinit_enctypes(self):
        """kinit works with AES-SHA2 over UDP and TCP; RC4-only and AES-SHA1-only clients
        are refused"""
        kdc = self.start_kdc(self.create_volume())
        self.kadmin(kdc, f"addprinc -pw {self.password} alice")
        self.assertEqual(self.key_enctypes(kdc, "alice"), set(KERBEROS_ENCTYPES))
        self.assertEqual(self.key_enctypes(kdc, f"krbtgt/{REALM}"), set(KERBEROS_ENCTYPES))

        client = self.start_client()

        # No transport prefix: requests this small go over UDP first
        exit_code, output = self.kinit(client, client_krb5_conf(kdc.name, CLIENT_AES_SHA2))
        self.assertEqual(exit_code, 0, output)
        self.assertIn("Sending initial UDP request", output)
        self.assertIn(
            "Etype (skey, tkt): aes256-cts-hmac-sha384-192, aes256-cts-hmac-sha384-192", output
        )

        exit_code, output = self.kinit(
            client, client_krb5_conf(kdc.name, CLIENT_AES_SHA2, tcp=True)
        )
        self.assertEqual(exit_code, 0, output)
        self.assertNotIn("Sending initial UDP request", output)
        self.assertIn("Sending TCP request", output)
        self.assertIn(
            "Etype (skey, tkt): aes256-cts-hmac-sha384-192, aes256-cts-hmac-sha384-192", output
        )

        for enctypes in (CLIENT_RC4, CLIENT_AES_SHA1):
            with self.subTest(enctypes=enctypes):
                exit_code, output = self.kinit(client, client_krb5_conf(kdc.name, enctypes))
                self.assertNotEqual(exit_code, 0, output)
                self.assertIn(ETYPE_REFUSED, output)

    def test_database_permissions_and_persistence(self):
        """The database is private to the outpost user, and survives a recreated container"""
        volume = self.create_volume()
        kdc = self.start_kdc(volume)
        self.assert_private(kdc)
        self.kadmin(kdc, f"addprinc -pw {self.password} alice")
        exit_code, stash_mtime = self.exec(kdc, f"stat -c %Y /data/{REALM}/stash")
        self.assertEqual(exit_code, 0, stash_mtime)

        kdc.remove(force=True)
        kdc = self.start_kdc(volume)

        self.assert_private(kdc)
        self.assertEqual(self.exec(kdc, f"stat -c %Y /data/{REALM}/stash")[1], stash_mtime)
        self.assertEqual(self.key_enctypes(kdc, "alice"), set(KERBEROS_ENCTYPES))

    @CONFIG.patch(
        "outposts.container_image_base", f"ghcr.io/goauthentik/dev-%(type)s:{get_docker_tag()}"
    )
    def test_controller_deploys_realm(self):
        """authentik deploys an empty realm through the Docker controller, and keeps its
        volume when the outpost is taken down"""
        connection = DockerServiceConnection.objects.create(name=generate_id(), local=True)
        self.outpost.service_connection = connection
        self.outpost.save()
        controller = KerberosDockerController(self.outpost, connection)
        # The image under test is local: pulling would replace it with the published one
        with patch.object(
            KerberosDockerController, "try_pull_image", lambda ctrl: ctrl.get_container_image()
        ):
            try:
                controller.up()
                kdc = self.wait_for_container(self.docker_client.containers.get(controller.name))
                principals = self.kadmin(kdc, "listprincs").splitlines()
                self.assertIn(f"krbtgt/{REALM}@{REALM}", principals)
                self.assertEqual(self.key_enctypes(kdc, f"krbtgt/{REALM}"), set(KERBEROS_ENCTYPES))
                self.assert_private(kdc)
            finally:
                controller.down()
                volume = self.docker_client.volumes.get(controller.volume_name)
                self.volumes.append(volume)
        with self.assertRaises(NotFound):
            self.docker_client.containers.get(controller.name)
        self.assertEqual(volume.name, controller.volume_name)
