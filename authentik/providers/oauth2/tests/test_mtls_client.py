"""RFC 8705 client authentication, binding, and refresh through the OAuth endpoints."""

from ipaddress import ip_address
from urllib.parse import quote, quote_plus

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding
from django.urls import reverse
from django.utils import timezone

from authentik.core.models import Application
from authentik.core.tests.utils import create_test_flow, create_test_user
from authentik.crypto.models import CertificateKeyPair
from authentik.providers.oauth2.models import (
    AccessToken,
    AuthorizationCode,
    ClientType,
    GrantType,
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    RefreshToken,
)
from authentik.providers.oauth2.tests.mtls import as_jwks, issue_certificate
from authentik.providers.oauth2.tests.utils import OAuthTestCase
from authentik.sources.oauth.models import OAuthSource


class TestMutualTLSClient(OAuthTestCase):
    def setUp(self):
        super().setUp()
        self.provider = OAuth2Provider.objects.create(
            name="mtls",
            authorization_flow=create_test_flow(),
            signing_key=self.keypair,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "https://example.org/cb")],
            grant_types=[
                GrantType.CLIENT_CREDENTIALS,
                GrantType.AUTHORIZATION_CODE,
                GrantType.REFRESH_TOKEN,
            ],
        )
        self.app = Application.objects.create(name="mtls", slug="mtls", provider=self.provider)
        self.url = reverse("authentik_providers_oauth2:token")

    def post(self, cert=None, endpoint=None, **params):
        headers = {"SSL-Client-Cert": quote(cert.public_bytes(Encoding.PEM))} if cert else {}
        return self.client.post(
            endpoint or self.url, {"client_id": self.provider.client_id, **params}, headers=headers
        )

    def issue(self, cert=None, **params):
        return self.post(cert, grant_type="client_credentials", **params)

    def test_pki_subjects_and_renewal(self):
        """§2.1: enforce the configured trust anchor and exactly one registered identity."""
        root = issue_certificate("root", authority=True)
        ca = CertificateKeyPair.objects.create(
            name="root", certificate_data=root[1].public_bytes(Encoding.PEM).decode()
        )
        self.provider.mtls_trusted_cas.add(ca)
        names = [
            x509.DNSName("CLIENT.EXAMPLE"),
            x509.UniformResourceIdentifier("spiffe://example/app"),
            x509.IPAddress(ip_address("2001:db8::1")),
            x509.RFC822Name("test@example.org"),
        ]
        _, leaf = issue_certificate("app", root, names=names)
        _, other = issue_certificate("app", names=names)
        for field, value in [
            ("subject_dn", "CN=app"),
            ("san_dns", "client.example"),
            ("san_uri", "spiffe://example/app"),
            ("san_ip", "2001:0db8::1"),
            ("san_email", "test@example.org"),
        ]:
            with self.subTest(field=field):
                self.provider.mtls_client_metadata = {
                    "token_endpoint_auth_method": "tls_client_auth",
                    f"tls_client_auth_{field}": value,
                }
                self.provider.save()
                self.assertEqual(self.issue(leaf).status_code, 200)
                self.assertEqual(self.issue(other).json()["error"], "invalid_client")
        _, replacement = issue_certificate("renewed", root, names=names)
        self.assertEqual(self.issue(replacement).status_code, 200)
        _, wrong = issue_certificate("app", root)
        self.assertEqual(self.issue(wrong).json()["error"], "invalid_client")
        self.assertEqual(
            self.issue(client_secret=self.provider.client_secret).json()["error"], "invalid_client"
        )

    def test_self_signed_endpoints_and_rotation(self):
        """§2.2: possession of an exact registered certificate authenticates the client."""
        _, leaf = issue_certificate("client")
        _, other = issue_certificate("client")
        self.provider.mtls_client_metadata = {
            "token_endpoint_auth_method": "self_signed_tls_client_auth",
            "jwks": as_jwks(leaf),
        }
        self.provider.save()
        response = self.issue(leaf)
        self.assertEqual(response.status_code, 200)
        raw = response.json()["access_token"]
        for endpoint in ("token-introspection", "token-revoke"):
            url = reverse(f"authentik_providers_oauth2:{endpoint}")
            self.assertEqual(self.post(other, url, token=raw).json()["error"], "invalid_client")
            self.assertEqual(self.post(leaf, url, token=raw).status_code, 200)
        self.assertEqual(self.issue(other).json()["error"], "invalid_client")
        self.assertEqual(self.issue(leaf, client_id="unknown").json()["error"], "invalid_client")
        source = OAuthSource.objects.create(
            name="keys",
            slug="keys",
            oidc_jwks_url="https://example.org/jwks",
            oidc_jwks=as_jwks(other),
        )
        self.provider.mtls_client_metadata = {
            "token_endpoint_auth_method": "self_signed_tls_client_auth",
            "jwks_uri": source.oidc_jwks_url,
        }
        self.provider.save()
        self.assertEqual(self.issue(other).status_code, 200)
        self.assertEqual(self.issue(leaf).json()["error"], "invalid_client")

    def test_public_refresh_rotation(self):
        """§4: preserve a public client's binding through code redemption and refresh rotation."""
        _, leaf = issue_certificate("public")
        _, other = issue_certificate("public")
        self.provider.client_type = ClientType.PUBLIC
        self.provider.tls_client_certificate_bound_access_tokens = True
        self.provider.refresh_token_threshold = "seconds=0"
        self.provider.save()
        code = AuthorizationCode.objects.create(
            provider=self.provider,
            code="code",
            user=create_test_user(),
            auth_time=timezone.now(),
            _scope="offline_access",
        )
        response = self.post(
            leaf,
            grant_type="authorization_code",
            code=code.code,
            redirect_uri="https://example.org/cb",
        )
        self.assertEqual(response.status_code, 200, response.content)
        refresh = response.json()["refresh_token"]
        for _ in range(2):
            params = {"grant_type": "refresh_token", "refresh_token": refresh}
            self.assertEqual(self.post(other, **params).json()["error"], "invalid_grant")
            response = self.post(leaf, **params)
            self.assertEqual(response.status_code, 200, response.content)
            refresh = response.json()["refresh_token"]
            token = RefreshToken.objects.get(RefreshToken.token_query(refresh))
            self.assertTrue(token.certificate_thumbprint)

    def test_new_certificate_on_confidential_refresh(self):
        """§7.1: a confidential client authenticates again with its renewed certificate."""
        root = issue_certificate("test issuer", authority=True)
        _, first = issue_certificate("workload", root)
        _, renewed = issue_certificate("workload", root)
        self.provider.mtls_trusted_cas.add(
            CertificateKeyPair.objects.create(
                name="CA", certificate_data=root[1].public_bytes(Encoding.PEM).decode()
            )
        )
        self.provider.mtls_client_metadata = {
            "token_endpoint_auth_method": "tls_client_auth",
            "tls_client_auth_subject_dn": "CN=workload",
        }
        self.provider.tls_client_certificate_bound_access_tokens = True
        self.provider.save()
        code = AuthorizationCode.objects.create(
            provider=self.provider,
            code="renew",
            user=create_test_user(),
            auth_time=timezone.now(),
            _scope="offline_access",
        )
        response = self.post(
            first,
            grant_type="authorization_code",
            code=code.code,
            redirect_uri="https://example.org/cb",
        )
        self.assertEqual(response.status_code, 200, response.content)
        before = AccessToken.objects.get(token=response.json()["access_token"])
        response = self.post(
            renewed, grant_type="refresh_token", refresh_token=response.json()["refresh_token"]
        )
        self.assertEqual(response.status_code, 200, response.content)
        after = AccessToken.objects.get(token=response.json()["access_token"])
        self.assertNotEqual(before.certificate_thumbprint, after.certificate_thumbprint)
        self.assertEqual(
            self.validate_jwt(after, self.provider)["cnf"]["x5t#S256"], after.certificate_thumbprint
        )

    def test_direct_router_chain(self):
        """Use the router's first certificate as the leaf and verify its intermediate chain."""
        root = issue_certificate("root", authority=True)
        intermediate = issue_certificate("issuer", root, authority=True)
        _, leaf = issue_certificate("service", intermediate)
        self.provider.mtls_trusted_cas.add(
            CertificateKeyPair.objects.create(
                name="Root", certificate_data=root[1].public_bytes(Encoding.PEM).decode()
            )
        )
        self.provider.mtls_client_metadata = {
            "token_endpoint_auth_method": "tls_client_auth",
            "tls_client_auth_subject_dn": "CN=service",
        }
        self.provider.save()
        chain = ",".join(
            "Cert=" + quote_plus(cert.public_bytes(Encoding.PEM))
            for cert in (leaf, intermediate[1])
        )
        data = {"client_id": self.provider.client_id, "grant_type": "client_credentials"}
        self.assertEqual(
            self.client.post(self.url, data, headers={"X-Forwarded-Client-Cert": chain}).json()[
                "error"
            ],
            "invalid_client",
        )
        response = self.client.post(
            self.url, data, headers={"X-Forwarded-Client-Cert": chain, "X-Authentik-TLS-Peer": "1"}
        )
        self.assertEqual(response.status_code, 200, response.content)
