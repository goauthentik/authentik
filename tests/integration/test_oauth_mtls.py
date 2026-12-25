"""RFC 8705 through a real TLS terminator and the Django token and UserInfo endpoints."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import requests
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from django.test import LiveServerTestCase
from django.urls import reverse
from docker.types import Healthcheck

from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Application
from authentik.core.tests.utils import create_test_cert, create_test_flow
from authentik.crypto.models import CertificateKeyPair
from authentik.enterprise.providers.oauth2.mtls import PROXY_SECRET_HEADER
from authentik.providers.oauth2.models import GrantType, OAuth2Provider, ScopeMapping
from authentik.providers.oauth2.tests.mtls import (
    PROXY_SECRET,
    as_jwks,
    header_source,
    issue_certificate,
    proxy_headers,
)
from tests.docker import DockerTestCase


class TestMutualTLSProxy(DockerTestCase, LiveServerTestCase):
    # Docker Desktop forwards host.docker.internal to the host loopback interface.
    host = "localhost" if sys.platform == "darwin" else "0.0.0.0"  # nosec B104

    @apply_blueprint("system/providers-oauth2.yaml")
    @header_source()
    def test_client_authentication_and_resource_access(self):
        ca = issue_certificate("authority", authority=True)
        server = issue_certificate("localhost", ca, names=[x509.DNSName("localhost")])
        pki_client = issue_certificate("workload", ca)
        self_signed = issue_certificate("workload")
        directory = Path(self.enterContext(TemporaryDirectory()))
        (directory / "ca.pem").write_bytes(ca[1].public_bytes(Encoding.PEM))

        def write_pair(name, pair):
            key, cert = pair
            cert_path, key_path = directory / f"{name}.crt", directory / f"{name}.key"
            cert_path.write_bytes(cert.public_bytes(Encoding.PEM))
            key_path.touch(mode=0o600)
            key_path.write_bytes(
                key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
            )
            return str(cert_path), str(key_path)

        write_pair("server", server)
        client_pairs = [write_pair("pki", pki_client), write_pair("self-signed", self_signed)]
        provider = OAuth2Provider.objects.create(
            name="mesh",
            authorization_flow=create_test_flow(),
            signing_key=create_test_cert(),
            tls_client_certificate_bound_access_tokens=True,
            grant_types=[GrantType.CLIENT_CREDENTIALS],
        )
        provider.property_mappings.set(ScopeMapping.objects.all())
        provider.mtls_trusted_cas.add(
            CertificateKeyPair.objects.create(
                name="authority", certificate_data=(directory / "ca.pem").read_text()
            )
        )
        Application.objects.create(name="mesh", slug="mesh", provider=provider)
        config = directory / "nginx.conf"
        config.write_text(f"""events {{}}
http {{
    server {{
        listen 8443 ssl;
        keepalive_timeout 0;
        ssl_certificate /fixture/server.crt;
        ssl_certificate_key /fixture/server.key;
        ssl_client_certificate /fixture/ca.pem;
        ssl_verify_client optional_no_ca;
        location / {{
            proxy_set_header Host localhost;
            proxy_set_header SSL-Client-Cert $ssl_client_escaped_cert;
            proxy_set_header {PROXY_SECRET_HEADER} "{PROXY_SECRET}";
            proxy_pass http://host.docker.internal:{self.server_thread.port};
        }}
    }}
    server {{ listen 8080; location / {{ return 200; }} }}
}}""")
        container = self.run_container(
            image=self.pinned_image("nginx", "e2e/compose.yml"),
            command=["nginx", "-c", "/fixture/nginx.conf", "-g", "daemon off;"],
            ports={"8443/tcp": ("127.0.0.1", None)},
            volumes={str(directory): {"bind": "/fixture", "mode": "ro"}},
            extra_hosts=(
                {"host.docker.internal": "host-gateway"} if sys.platform != "darwin" else {}
            ),
            healthcheck=Healthcheck(
                test=["CMD-SHELL", "curl -fsS http://localhost:8080/"],
                interval=1_000_000_000,
                timeout=1_000_000_000,
                retries=10,
            ),
        )
        port = container.attrs["NetworkSettings"]["Ports"]["8443/tcp"][0]["HostPort"]
        base = f"https://localhost:{port}"
        token_url = base + reverse("authentik_providers_oauth2:token")
        userinfo_url = base + reverse("authentik_providers_oauth2:userinfo")
        params = {
            "client_id": provider.client_id,
            "grant_type": "client_credentials",
            "scope": "openid",
        }
        session = self.enterContext(requests.Session())
        session.verify = str(directory / "ca.pem")
        for i, metadata in enumerate(
            [
                {
                    "token_endpoint_auth_method": "tls_client_auth",
                    "tls_client_auth_subject_dn": "CN=workload",
                },
                {
                    "token_endpoint_auth_method": "self_signed_tls_client_auth",
                    "jwks": as_jwks(self_signed[1]),
                },
            ]
        ):
            with self.subTest(method=metadata["token_endpoint_auth_method"]):
                provider.mtls_client_metadata = metadata
                provider.save()
                response = session.post(token_url, data=params, cert=client_pairs[i], timeout=10)
                self.assertEqual(response.status_code, 200, response.text)
                headers = {"Authorization": "Bearer " + response.json()["access_token"]}
                self.assertEqual(
                    session.get(
                        userinfo_url, headers=headers, cert=client_pairs[i], timeout=10
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    session.get(
                        userinfo_url, headers=headers, cert=client_pairs[1 - i], timeout=10
                    ).status_code,
                    401,
                )
        # A host that reaches authentik directly can set SSL-Client-Cert, but not the secret.
        direct = self.live_server_url + reverse("authentik_providers_oauth2:token")
        for secret in (None, "wrong"):
            response = requests.post(
                direct,
                data=params,
                headers=proxy_headers(self_signed[1], secret=secret),
                timeout=10,
            )
            self.assertEqual(response.json()["error"], "invalid_client")
        response = requests.post(
            direct, data=params, headers=proxy_headers(self_signed[1]), timeout=10
        )
        self.assertEqual(response.status_code, 200, response.text)
