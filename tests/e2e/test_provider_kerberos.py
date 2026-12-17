"""Kerberos KDC outpost e2e tests"""

from base64 import b64encode
from dataclasses import asdict
from datetime import timedelta
from json import loads
from time import monotonic, sleep
from unittest.mock import patch

from django.utils.timezone import now
from docker.errors import NotFound
from docker.models.containers import Container
from docker.models.volumes import Volume

from authentik.core.models import Group, User
from authentik.enterprise.providers.kerberos.controllers.docker import KerberosDockerController
from authentik.enterprise.providers.kerberos.models import (
    KERBEROS_ENCTYPES,
    KerberosPolicySnapshot,
    KerberosProvider,
    KerberosService,
)
from authentik.enterprise.providers.kerberos.tasks import kerberos_policy_compute_all
from authentik.lib.config import CONFIG
from authentik.lib.generators import generate_id
from authentik.outposts.models import (
    DockerServiceConnection,
    Outpost,
    OutpostConfig,
    OutpostType,
)
from authentik.policies.models import PolicyBinding
from authentik.root.test_runner import get_docker_tag
from tests.live import ChannelsE2ETestCase, E2ETestCase

REALM = "AUTHENTIK.TEST"
KDC_PORT = 8888
KDC_UID = "1000"

# Client-side enctype lists. The KDC must accept the first and refuse the other two.
CLIENT_AES_SHA2 = " ".join(KERBEROS_ENCTYPES)
CLIENT_RC4 = "rc4-hmac"
CLIENT_AES_SHA1 = "aes256-cts-hmac-sha1-96 aes128-cts-hmac-sha1-96"
ETYPE_REFUSED = "KDC has no support for encryption type"

# The outpost renders kdc.conf and krb5.conf where the image points KRB5_KDC_PROFILE and
# KRB5_CONFIG (lifecycle/container/kerberos.Dockerfile); krb5kdc and kadmin.local read the
# same files.
KDC_CONF = "/dev/shm/authentik-kerberos/kdc.conf"
KRB5_CONF = "/dev/shm/authentik-kerberos/krb5.conf"
# Where the outpost answers the kdcpolicy plugin (TMPDIR/authentik-kerberos)
KDCPOLICY_SOCKET = "/dev/shm/authentik-kerberos/kdcpolicy.sock"

NFS = f"nfs/nfs.authentik.test@{REALM}"
MACHINE = "host/client.authentik.test"
ROGUE = "host/rogue.authentik.test"
# MIT krb5 1.21 client output for each verdict (see the kdcpolicy plugin in
# src/outpost/kerberos/kdcpolicy/authentik.c). Verdicts 2 (service denied) and 3 (decisions
# unavailable) print the same; only the KDC log, which carries the plugin's status string,
# tells them apart.
KVNO_ALLOWED = f"{NFS}: kvno = 1"
KVNO_REVOKED = f"kvno: Client's credentials have been revoked while getting credentials for {NFS}"
KVNO_REJECTED = f"kvno: KDC policy rejects request while getting credentials for {NFS}"
KINIT_REVOKED = "kinit: Client's credentials have been revoked while getting initial credentials"
KINIT_REJECTED = "kinit: KDC policy rejects request while getting initial credentials"
RENEW_REVOKED = "kinit: Client's credentials have been revoked while renewing credentials"
STATUS_NOT_ELIGIBLE = "AUTHENTIK_CLIENT_NOT_ELIGIBLE"
STATUS_DENIED = "AUTHENTIK_SERVICE_DENIED"
STATUS_UNAVAILABLE = "AUTHENTIK_POLICY_UNAVAILABLE"
# How long a binding change may take to change what the KDC issues. Expected: the compute runs
# eagerly on commit (test broker), the outpost waits its fixed random reload offset (0-9s) after
# the websocket update and then fetches. 30s is the outline's target for watched changes and
# leaves 3x slack over the worst expected case for a loaded CI runner.
PROPAGATION_BOUND = 30
POLL_INTERVAL = 0.25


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


class KerberosE2EMixin:
    """Realm, outpost, KDC and client helpers shared by the Kerberos e2e tests. Mixed into an
    E2ETestCase or ChannelsE2ETestCase"""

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
        """Start the KDC on the test network, with `volume` as its `/data`, and wait until it
        holds authentik's current ticket decisions. Until then it denies every ticket."""
        kdc = self.run_container(
            image=self.get_container_image("ghcr.io/goauthentik/dev-kerberos"),
            name=f"kdc-{generate_id(12).lower()}",
            environment={"AUTHENTIK_TOKEN": self.outpost.token.key},
            volumes={volume.name: {"bind": "/data", "mode": "rw"}},
        )
        self.wait_for_decisions(kdc)
        return kdc

    def snapshot(self) -> KerberosPolicySnapshot:
        return KerberosPolicySnapshot.objects.get(provider=self.provider)

    def wait_for_log(self, container: Container, *needles: str, timeout: float = 30) -> str:
        """Wait for a container log line containing all of `needles`, and return it"""
        deadline = monotonic() + timeout
        while True:
            for line in container.logs().decode().splitlines():
                if all(needle in line for needle in needles):
                    return line
            if monotonic() > deadline:
                self.output_container_logs(container)
                self.fail(f"no log line with {needles} after {timeout}s")
            sleep(0.25)

    def log_count(self, container: Container, needle: str) -> int:
        return container.logs().decode().count(needle)

    def wait_for_decisions(self, kdc: Container):
        """The outpost loaded the snapshot authentik currently holds. The health check only
        covers krb5kdc listening; the decisions are fetched in the same refresh as the
        config, so they usually arrive first, but nothing orders the two."""
        self.wait_for_log(kdc, "loaded ticket decisions", self.snapshot().version)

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
        """Owner and mode of /data, the realm directory and everything in it"""
        exit_code, output = self.exec(
            kdc, f"stat -c '%n %u %a' /data /data/{REALM} /data/{REALM}/*"
        )
        self.assertEqual(exit_code, 0, output)
        modes = {}
        for line in output.splitlines():
            path, uid, mode = line.rsplit(" ", 2)
            modes[path] = (uid, mode)
        return modes

    def assert_private(self, kdc: Container):
        modes = self.file_modes(kdc)
        # /data itself is seeded from the image (uid 1000, mode 0700) the first time a fresh
        # named volume is mounted there; the Dockerfile sets that up before declaring VOLUME
        self.assertEqual(modes.pop("/data"), (KDC_UID, "700"))
        realm_dir = f"/data/{REALM}"
        self.assertEqual(modes.pop(realm_dir), (KDC_UID, "700"))
        self.assertIn(f"{realm_dir}/stash", modes)
        self.assertIn(f"{realm_dir}/principal", modes)
        for path, owner_mode in modes.items():
            self.assertEqual(owner_mode, (KDC_UID, "600"), path)

    def assert_rendered_config(self, kdc: Container):
        """The rendered config restricts the KDC to the AES-SHA2 enctypes and disables weak
        crypto. Without this, the refusal cases below could pass on the principal keyrings
        alone"""
        exit_code, output = self.exec(kdc, f"cat {KDC_CONF}")
        self.assertEqual(exit_code, 0, output)
        self.assertIn(
            "supported_enctypes = aes256-cts-hmac-sha384-192:normal "
            "aes128-cts-hmac-sha256-128:normal",
            output,
        )
        exit_code, output = self.exec(kdc, f"cat {KRB5_CONF}")
        self.assertEqual(exit_code, 0, output)
        for line in ("allow_weak_crypto = false", "allow_rc4 = false", "allow_des3 = false"):
            self.assertIn(line, output)

    def assert_fips_provider(self, kdc: Container):
        """The base image's OpenSSL runs with its FIPS provider active"""
        exit_code, output = self.exec(kdc, "openssl list -providers")
        self.assertEqual(exit_code, 0, output)
        # One two-space-indented block per provider, e.g.:
        #   Providers:
        #     fips
        #       name: OpenSSL FIPS Provider
        #       version: 3.1.2
        #       status: active
        providers: dict[str, dict[str, str]] = {}
        name = ""
        for line in output.splitlines():
            if line.startswith("  ") and not line.startswith("    "):
                name = line.strip()
                providers[name] = {}
            elif name and ": " in line:
                key, _, value = line.strip().partition(": ")
                providers[name][key] = value
        self.assertEqual(providers.get("fips", {}).get("status"), "active", output)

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

    def write_client_conf(self, client: Container, conf: str) -> str:
        """Write `conf` to the client container and return its path"""
        conf_path = f"/tmp/krb5-{generate_id(8)}.conf"  # nosec
        encoded = b64encode(conf.encode()).decode()
        exit_code, output = self.exec(client, f"echo {encoded} | base64 -d > {conf_path}")
        self.assertEqual(exit_code, 0, output)
        return conf_path

    def kinit(self, client: Container, conf: str, principal: str = "alice") -> tuple[int, str]:
        """Write `conf` to the client and run kinit as `principal` with it, with tracing on"""
        conf_path = self.write_client_conf(client, conf)
        return self.exec(
            client,
            f"kdestroy -A >/dev/null 2>&1; echo '{self.password}' | kinit {principal}@{REALM} 2>&1"
            " && klist -e",
            environment={"KRB5_CONFIG": conf_path, "KRB5_TRACE": "/dev/stdout"},
        )

    def assert_ticket_enctype(self, klist_output: str, service: str):
        """The `klist -e` ticket for `service` uses one of the allowed enctypes"""
        lines = klist_output.splitlines()
        for i, line in enumerate(lines):
            # Ticket lines start with the start date; the enctype is on the line below
            if service in line and not line.startswith((" ", "\t")):
                enctype = lines[i + 1] if i + 1 < len(lines) else ""
                self.assertIn("Etype (skey, tkt):", enctype)
                self.assertTrue(
                    any(allowed in enctype for allowed in KERBEROS_ENCTYPES),
                    f"ticket for {service}: {enctype}",
                )
                return
        self.fail(f"no ticket for {service} in klist output:\n{klist_output}")


class TestProviderKerberos(KerberosE2EMixin, E2ETestCase):
    """Kerberos KDC outpost e2e tests. The outpost has no websocket here, so everything authentik
    decides must be in place before the KDC starts and fetches it."""

    def setUp(self):
        super().setUp()
        # Without an authentik user to map to, the KDC refuses initial tickets
        self.alice = User.objects.create(username="alice", name="alice")
        User.objects.create(username="weakuser", name="weakuser")

    def test_kinit_enctypes(self):
        """kinit works with AES-SHA2 over UDP and TCP; RC4-only and AES-SHA1-only clients are
        refused, including a principal that holds an rc4 key"""
        kdc = self.start_kdc(self.create_volume())
        self.assert_rendered_config(kdc)
        self.assert_fips_provider(kdc)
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

        # A principal that HOLDS an rc4 key is refused too: the refusal comes from the KDC's
        # enctype restriction, not from the principal's keyring
        self.kadmin(kdc, f"addprinc -e {CLIENT_RC4} -pw {self.password} weakuser")
        weak_keys = self.key_enctypes(kdc, "weakuser")
        self.assertEqual(len(weak_keys), 1)
        self.assertIn("arcfour-hmac", next(iter(weak_keys)))
        exit_code, output = self.kinit(
            client, client_krb5_conf(kdc.name, CLIENT_RC4), principal="weakuser"
        )
        self.assertNotEqual(exit_code, 0, output)
        self.assertIn(ETYPE_REFUSED, output)

    def test_tgs_enctypes(self):
        """A TGS-REQ for a service principal succeeds and the obtained ticket uses one of the
        AES-SHA2 enctypes. The other tests are all AS-REQ; the design's first workload (NFS)
        is all TGS. The service is registered in authentik and alice is bound to it, so the
        KDC's policy allows the ticket"""
        service = f"nfs/{generate_id(12).lower()}"
        registered = KerberosService.objects.create(
            provider=self.provider, name=service, principal=service
        )
        PolicyBinding.objects.create(target=registered, user=self.alice, order=0)
        kdc = self.start_kdc(self.create_volume())
        self.kadmin(kdc, f"addprinc -pw {self.password} alice")
        self.kadmin(kdc, f"addprinc -randkey {service}")

        client = self.start_client()
        conf_path = self.write_client_conf(client, client_krb5_conf(kdc.name, CLIENT_AES_SHA2))
        exit_code, output = self.exec(
            client,
            f"kdestroy -A >/dev/null 2>&1; echo '{self.password}' | kinit alice@{REALM} 2>&1",
            environment={"KRB5_CONFIG": conf_path},
        )
        self.assertEqual(exit_code, 0, output)

        # kvno exercises the TGS path: it requests a service ticket for the principal
        exit_code, output = self.exec(
            client, f"kvno {service}@{REALM} 2>&1", environment={"KRB5_CONFIG": conf_path}
        )
        self.assertEqual(exit_code, 0, output)
        self.assertIn(service, output)

        # kvno stores the ticket in the cache; its enctype must be one of the two AES-SHA2
        # types
        exit_code, output = self.exec(client, "klist -e", environment={"KRB5_CONFIG": conf_path})
        self.assertEqual(exit_code, 0, output)
        self.assert_ticket_enctype(output, service)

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
        # The realm works end-to-end after the recreate: the kept stash decrypts the kept
        # database under the freshly rendered config
        client = self.start_client()
        exit_code, output = self.kinit(client, client_krb5_conf(kdc.name, CLIENT_AES_SHA2))
        self.assertEqual(exit_code, 0, output)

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
                # Under settings.TEST the controller runs the container with host networking
                # and no published ports; deploy with TEST off so the 88 -> 8888 mappings are
                # real and can be asserted
                with self.settings(TEST=False):
                    controller.up()
                kdc = self.wait_for_container(self.docker_client.containers.get(controller.name))
                principals = self.kadmin(kdc, "listprincs").splitlines()
                self.assertIn(f"krbtgt/{REALM}@{REALM}", principals)
                self.assertEqual(self.key_enctypes(kdc, f"krbtgt/{REALM}"), set(KERBEROS_ENCTYPES))
                self.assert_private(kdc)
                # The KDC is published on the standard Kerberos port, over TCP and UDP
                for protocol in ("tcp", "udp"):
                    with self.subTest(protocol=protocol):
                        bindings = kdc.ports.get(f"8888/{protocol}")
                        self.assertTrue(bindings, f"no ports published: {kdc.ports}")
                        self.assertEqual({b["HostPort"] for b in bindings}, {"88"})
            finally:
                controller.down()
                volume = self.docker_client.volumes.get(controller.volume_name)
                self.volumes.append(volume)
        with self.assertRaises(NotFound):
            self.docker_client.containers.get(controller.name)
        self.assertEqual(volume.name, controller.volume_name)


class TestProviderKerberosPolicy(KerberosE2EMixin, ChannelsE2ETestCase):
    """authentik policy bindings decide who gets Kerberos tickets. The outpost receives
    decisions over the real update path: the websocket tells it to refetch from the live
    server, and the kdcpolicy plugin asks it about every AS and TGS request."""

    def setUp(self):
        super().setUp()
        self.alice = User.objects.create(username="alice", name="alice")
        self.bob = User.objects.create(username="bob", name="bob")
        self.group_alice = Group.objects.create(name=generate_id())
        self.group_alice.users.add(self.alice)
        self.group_bob = Group.objects.create(name=generate_id())
        self.group_bob.users.add(self.bob)
        self.nfs = KerberosService.objects.create(
            provider=self.provider, name="NFS", principal="nfs/nfs.authentik.test"
        )
        self.binding = PolicyBinding.objects.create(
            target=self.nfs, group=self.group_alice, order=0
        )
        # A registered machine: a service principal with no bindings, which may still act as a
        # client (rpc.gssd's host/ -> nfs/ machine credential)
        KerberosService.objects.create(provider=self.provider, name="client", principal=MACHINE)

        self.kdc = self.start_kdc(self.create_volume())
        for user in ("alice", "bob"):
            self.kadmin(self.kdc, f"addprinc -pw {self.password} {user}")
        self.kadmin(self.kdc, "addprinc -randkey nfs/nfs.authentik.test")
        self.client_container = self.start_client()
        self.conf_path = self.write_client_conf(
            self.client_container, client_krb5_conf(self.kdc.name, CLIENT_AES_SHA2)
        )

    def krb(self, cmd: str) -> tuple[int, str]:
        """Run `cmd` on the client with the realm's krb5.conf, stderr included"""
        return self.exec(
            self.client_container, f"{cmd} 2>&1", environment={"KRB5_CONFIG": self.conf_path}
        )

    def kinit_as(self, principal: str, args: str = "", ccache: str = "") -> tuple[int, str]:
        """kinit with the password, renewable so renewal can be checked. Into
        /tmp/<principal>.tgt unless `ccache` is given; checks that expect a denial use their
        own, so they can't touch a TGT a later step uses"""
        ccache = ccache or f"/tmp/{principal}.tgt"  # nosec
        return self.krb(
            f"echo '{self.password}' | kinit -r 1d {args} -c FILE:{ccache} {principal}@{REALM}"
        )

    def tgt(self, principal: str) -> str:
        exit_code, output = self.kinit_as(principal)
        self.assertEqual(exit_code, 0, output)
        return f"/tmp/{principal}.tgt"  # nosec

    def on_copy(self, ccache: str, cmd: str) -> tuple[int, str]:
        """Run `cmd` against a fresh copy of `ccache`, so a service ticket from an earlier
        call can't answer it from the cache, and a renewal doesn't replace the TGT"""
        copy = f"{ccache}.{generate_id(8)}"
        return self.krb(
            f"cp {ccache} {copy} && KRB5CCNAME=FILE:{copy} {cmd}; rc=$?; rm -f {copy}; exit $rc"
        )

    def kvno(self, ccache: str) -> tuple[int, str]:
        return self.on_copy(ccache, f"kvno {NFS}")

    def assert_kvno(self, ccache: str, expected: str):
        exit_code, output = self.kvno(ccache)
        self.assertEqual(exit_code == 0, expected == KVNO_ALLOWED, output)
        self.assertIn(expected, output)

    def outcome(self, ccache: str) -> bool:
        exit_code, output = self.kvno(ccache)
        if exit_code == 0:
            self.assertIn(KVNO_ALLOWED, output)
        return exit_code == 0

    def wait_for_outcomes(self, expected: dict[str, bool], timeout: float) -> float:
        """Poll kvno for each ccache every POLL_INTERVAL until all match `expected`, and return
        the seconds since the call. Fails after `timeout`."""
        start = monotonic()
        while True:
            if all(self.outcome(ccache) == allowed for ccache, allowed in expected.items()):
                return monotonic() - start
            if monotonic() - start > timeout:
                self.output_container_logs(self.kdc)
                self.fail(f"kvno outcomes didn't become {expected} within {timeout}s")
            sleep(POLL_INTERVAL)

    def flip_binding(self, group: Group, alice: bool, bob: bool) -> float:
        """Move the binding to `group` and measure until the KDC issues accordingly"""
        alice_tgt, bob_tgt = "/tmp/alice.tgt", "/tmp/bob.tgt"  # nosec
        start = monotonic()
        self.binding.group = group
        self.binding.save()
        elapsed = monotonic() - start
        elapsed += self.wait_for_outcomes(
            {alice_tgt: alice, bob_tgt: bob}, timeout=PROPAGATION_BOUND - elapsed
        )
        return elapsed

    def policy_status(self) -> dict:
        self.client.force_login(self.user)
        response = self.client.get(f"/api/v3/providers/kerberos/{self.provider.pk}/policy_status/")
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()

    def wait_for_in_sync(self, timeout: float = 30) -> dict:
        """policy_status shows the outpost instance holding authentik's current decisions. The
        instance reports its version in the websocket heartbeat (every 10s), so this also
        proves the websocket is connected and update triggers will reach the outpost."""
        deadline = monotonic() + timeout
        while True:
            status = self.policy_status()
            instances = status["instances"]
            if instances and all(instance["in_sync"] for instance in instances):
                return status
            if monotonic() > deadline:
                self.fail(f"outpost not in sync after {timeout}s: {status}")
            sleep(1)

    def assert_machine_credentials(self):
        """8. A registered machine gets a TGT from its keytab and then a service ticket; an
        unregistered principal with a valid key gets nothing"""
        for principal in (MACHINE, ROGUE):
            self.kadmin(self.kdc, f"addprinc -randkey {principal}")
            keytab = f"/dev/shm/{generate_id(8)}.keytab"  # nosec
            self.kadmin(self.kdc, f"ktadd -k {keytab} {principal}")
            exit_code, encoded = self.exec(self.kdc, f"base64 -w0 {keytab} && rm {keytab}")
            self.assertEqual(exit_code, 0, encoded)
            exit_code, output = self.exec(
                self.client_container,
                f"echo {encoded} | base64 -d > /tmp/{principal.replace('/', '_')}.keytab",
            )
            self.assertEqual(exit_code, 0, output)
        exit_code, output = self.krb(
            f"kinit -k -t /tmp/host_client.authentik.test.keytab -c FILE:/tmp/machine.tgt "
            f"{MACHINE}@{REALM}"
        )
        self.assertEqual(exit_code, 0, output)
        self.assert_kvno("/tmp/machine.tgt", KVNO_ALLOWED)  # nosec
        exit_code, output = self.krb(
            f"kinit -k -t /tmp/host_rogue.authentik.test.keytab -c FILE:/tmp/rogue.tgt "
            f"{ROGUE}@{REALM}"
        )
        self.assertNotEqual(exit_code, 0, output)
        self.assertIn(KINIT_REVOKED, output)
        self.wait_for_log(self.kdc, STATUS_NOT_ELIGIBLE, f"{ROGUE}@{REALM}")

    def assert_deactivation_revokes(self, alice_tgt: str, bob_tgt: str):
        """5. Deactivating alice revokes her: her existing TGT gets no service ticket and can't
        be renewed, and she can't get a new one"""
        # Renewal works while she's active, so the refusal below is the policy and not a
        # non-renewable ticket
        exit_code, output = self.on_copy(alice_tgt, "kinit -R")
        self.assertEqual(exit_code, 0, output)
        self.alice.is_active = False
        self.alice.save()
        elapsed = self.wait_for_outcomes({alice_tgt: False}, timeout=PROPAGATION_BOUND)
        self.logger.info("kerberos policy propagation", deactivate_alice=round(elapsed, 2))
        self.assert_kvno(alice_tgt, KVNO_REVOKED)
        exit_code, output = self.on_copy(alice_tgt, "kinit -R")
        self.assertNotEqual(exit_code, 0, output)
        self.assertIn(RENEW_REVOKED, output)
        exit_code, output = self.kinit_as("alice", ccache="/tmp/alice.new")
        self.assertNotEqual(exit_code, 0, output)
        self.assertIn(KINIT_REVOKED, output)
        # bob is unaffected
        self.assert_kvno(bob_tgt, KVNO_REJECTED)
        self.tgt("bob")

    def test_ticket_policy(self):
        """Bindings decide service tickets for holders of a TGT, binding changes propagate in
        bounded time, deactivation revokes, and machine principals work"""
        status = self.wait_for_in_sync()
        self.assertEqual(len(status["instances"]), 1, status)
        instance = status["instances"][0]
        self.assertEqual(instance["version"], self.snapshot().version)
        self.assertEqual(instance["version"], status["version"])
        self.assertFalse(instance["stale"], status)
        self.assertFalse(status["stale"], status)
        self.assertEqual(status["errors"], [])

        # 1. Both users are eligible for initial tickets
        alice_tgt = self.tgt("alice")
        bob_tgt = self.tgt("bob")

        # 2. Holding a TGT, only the bound user gets the service ticket
        self.assert_kvno(alice_tgt, KVNO_ALLOWED)
        self.assert_kvno(bob_tgt, KVNO_REJECTED)
        self.wait_for_log(self.kdc, STATUS_DENIED, f"bob@{REALM}", NFS)

        # 3. Asking for the service directly in the AS exchange is checked the same way
        exit_code, output = self.kinit_as("bob", args=f"-S {NFS}", ccache="/tmp/bob.nfs")
        self.assertNotEqual(exit_code, 0, output)
        self.assertIn(KINIT_REJECTED, output)
        exit_code, output = self.kinit_as("alice", args=f"-S {NFS}", ccache="/tmp/alice.nfs")
        self.assertEqual(exit_code, 0, output)

        # 4. Moving the binding to bob's group flips both outcomes, and moving it back restores
        # them. The outpost's reload offset is fixed per process, so both samples share it.
        reload_offset = self.wait_for_log(self.kdc, "HA Reload offset")
        to_bob = self.flip_binding(self.group_bob, alice=False, bob=True)
        to_alice = self.flip_binding(self.group_alice, alice=True, bob=False)
        self.logger.info(
            "kerberos policy propagation",
            to_bob=round(to_bob, 2),
            to_alice=round(to_alice, 2),
            bound=PROPAGATION_BOUND,
            reload_offset=loads(reload_offset).get("reload_offset"),
        )
        self.wait_for_in_sync()

        self.assert_machine_credentials()
        self.assert_deactivation_revokes(alice_tgt, bob_tgt)

    def test_fail_closed(self):
        """Stale decisions deny everything until authentik recomputes, and so does a KDC that
        can't reach the outpost's policy socket"""
        self.wait_for_in_sync()
        alice_tgt = self.tgt("alice")
        self.assert_kvno(alice_tgt, KVNO_ALLOWED)

        # 7. Stale decisions. Back-date the stored snapshot past max_age without recomputing
        # (QuerySet.update fires no signals, and the e2e broker runs no scheduler, so nothing
        # recomputes behind the test's back), then make the outpost refetch: SIGUSR1 refreshes
        # it immediately, without the websocket path's reload offset.
        unavailable = self.log_count(self.kdc, STATUS_UNAVAILABLE)
        KerberosPolicySnapshot.objects.filter(provider=self.provider).update(
            computed_at=now() - timedelta(hours=1)
        )
        self.kdc.kill(signal="SIGUSR1")
        self.wait_for_log(self.kdc, "ticket decisions from authentik are already stale")
        self.assert_kvno(alice_tgt, KVNO_REJECTED)
        exit_code, output = self.kinit_as("alice", ccache="/tmp/alice.new")
        self.assertNotEqual(exit_code, 0, output)
        self.assertIn(KINIT_REJECTED, output)
        self.assertGreater(self.log_count(self.kdc, STATUS_UNAVAILABLE), unavailable)
        self.assertEqual(self.log_count(self.kdc, STATUS_DENIED), 0)
        status = self.policy_status()
        self.assertTrue(status["stale"], status)

        # The periodic recompute is what keeps a realm fresh: it pushes unchanged decisions
        # with a new computed_at, and issuance recovers
        kerberos_policy_compute_all.send()
        self.wait_for_outcomes({alice_tgt: True}, timeout=PROPAGATION_BOUND)
        self.assertFalse(self.policy_status()["stale"])

        # 6. Without the policy socket, the plugin denies everything at once
        exit_code, output = self.exec(self.kdc, f"rm {KDCPOLICY_SOCKET}")
        self.assertEqual(exit_code, 0, output)
        unavailable = self.log_count(self.kdc, STATUS_UNAVAILABLE)
        self.assert_kvno(alice_tgt, KVNO_REJECTED)
        exit_code, output = self.kinit_as("alice", ccache="/tmp/alice.new")
        self.assertNotEqual(exit_code, 0, output)
        self.assertIn(KINIT_REJECTED, output)
        exit_code, output = self.on_copy(alice_tgt, "kinit -R")
        self.assertNotEqual(exit_code, 0, output)
        self.assertIn("KDC policy rejects request while renewing credentials", output)
        self.assertGreater(self.log_count(self.kdc, STATUS_UNAVAILABLE), unavailable)
        self.assertEqual(self.log_count(self.kdc, STATUS_DENIED), 0)
