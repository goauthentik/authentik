"""RFC 8705 client authentication, binding, and refresh through the OAuth endpoints."""

from datetime import timedelta
from ipaddress import ip_address

from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding
from django.urls import reverse
from django.utils import timezone

from authentik.core.models import Application
from authentik.core.tests.utils import create_test_admin_user, create_test_flow, create_test_user
from authentik.crypto.models import CertificateKeyPair
from authentik.lib.config import CONFIG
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
from authentik.providers.oauth2.mtls import SOURCE_HEADER
from authentik.providers.oauth2.tests.mtls import (
    as_jwks,
    certificate_headers,
    issue_certificate,
    proxy_headers,
    thumbprint,
    tls_peer_headers,
)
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

    def post(self, cert=None, endpoint=None, headers=None, **params):
        if headers is None:
            headers = certificate_headers(cert) if cert else {}
        return self.client.post(
            endpoint or self.url, {"client_id": self.provider.client_id, **params}, headers=headers
        )

    def trust(self, root):
        self.provider.mtls_trusted_cas.add(
            CertificateKeyPair.objects.create(
                name=root[1].subject.rfc4514_string(),
                certificate_data=root[1].public_bytes(Encoding.PEM).decode(),
            )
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
        # Self-signed certificates only reach authentik through a proxy.
        self.enterContext(CONFIG.patch("oauth2.mtls_certificate_source", SOURCE_HEADER))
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

    def test_self_signed_validity(self):
        """§6.3: a certificate outside its validity period does not authenticate."""
        self.enterContext(CONFIG.patch("oauth2.mtls_certificate_source", SOURCE_HEADER))
        now = timezone.now()
        _, expired = issue_certificate("client", not_valid_after=now - timedelta(hours=1))
        _, future = issue_certificate("client", not_valid_before=now + timedelta(hours=1))
        _, valid = issue_certificate("client")
        source = OAuthSource.objects.create(
            name="keys",
            slug="keys",
            oidc_jwks_url="https://example.org/jwks",
            oidc_jwks=as_jwks(expired),
        )
        self.provider.mtls_client_metadata = {
            "token_endpoint_auth_method": "self_signed_tls_client_auth",
            "jwks": as_jwks(valid),
        }
        self.provider.save()
        self.assertEqual(self.issue(valid).status_code, 200)
        # The presented certificate decides, whether or not it is the registered one,
        # and a jwks_uri source is checked the same way.
        for cert, registered in (
            (expired, {"jwks": as_jwks(expired)}),
            (future, {"jwks": as_jwks(future)}),
            (expired, {"jwks_uri": source.oidc_jwks_url}),
            (valid, {"jwks": as_jwks(valid)}),
        ):
            with self.subTest(registered=registered):
                self.provider.mtls_client_metadata = {
                    "token_endpoint_auth_method": "self_signed_tls_client_auth",
                    **registered,
                }
                self.provider.save()
                response = self.issue(cert)
                if cert is valid:
                    self.assertEqual(response.status_code, 200, response.content)
                else:
                    self.assertEqual(response.json()["error"], "invalid_client")

    def test_self_signed_registration_rejects_expired(self):
        """A certificate that has already expired cannot be registered."""
        now = timezone.now()
        _, expired = issue_certificate("client", not_valid_after=now - timedelta(hours=1))
        self.client.force_login(create_test_admin_user())
        url = reverse("authentik_api:oauth2provider-detail", kwargs={"pk": self.provider.pk})
        response = self.client.patch(
            url,
            {
                "mtls_client_metadata": {
                    "token_endpoint_auth_method": "self_signed_tls_client_auth",
                    "jwks": as_jwks(expired),
                }
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("expired", response.content.decode())

    def test_device_flow_requires_certificate(self):
        """mTLS clients must present their certificate to start the device flow."""
        _, leaf = issue_certificate("device")
        self.provider.grant_types = [GrantType.DEVICE_CODE]
        self.provider.mtls_client_metadata = {
            "token_endpoint_auth_method": "self_signed_tls_client_auth",
            "jwks": as_jwks(leaf),
        }
        self.provider.save()
        url = reverse("authentik_providers_oauth2:device")
        params = {"client_id": self.provider.client_id}
        with CONFIG.patch("oauth2.mtls_certificate_source", SOURCE_HEADER):
            self.assertEqual(self.client.post(url, params).json()["error"], "invalid_client")
            response = self.client.post(url, params, headers=proxy_headers(leaf))
        self.assertEqual(response.status_code, 200, response.content)
        self.assertIn("device_code", response.json())

    def test_pki_expired_certificate_rejected(self):
        """Chain verification rejects a certificate outside its validity period."""
        root = issue_certificate("root", authority=True)
        now = timezone.now()
        _, expired = issue_certificate("app", root, not_valid_after=now - timedelta(hours=1))
        self.trust(root)
        self.provider.mtls_client_metadata = {
            "token_endpoint_auth_method": "tls_client_auth",
            "tls_client_auth_subject_dn": "CN=app",
        }
        self.provider.save()
        self.assertEqual(self.issue(expired).json()["error"], "invalid_client")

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
        # A bound refresh token must expose cnf through introspection, so resources
        # that cannot verify the binding themselves, like the proxy outpost, can
        # reject it instead of accepting it as a bearer token.
        introspector = OAuth2Provider.objects.create(
            name="introspector",
            authorization_flow=create_test_flow(),
            signing_key=self.keypair,
            client_type=ClientType.CONFIDENTIAL,
        )
        self.provider.jwt_federation_providers.add(introspector)
        info = self.client.post(
            reverse("authentik_providers_oauth2:token-introspection"),
            {
                "client_id": introspector.client_id,
                "client_secret": introspector.client_secret,
                "token": refresh,
            },
        )
        self.assertTrue(info.json()["active"])
        self.assertEqual(info.json()["cnf"], {"x5t#S256": token.certificate_thumbprint})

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
        headers = tls_peer_headers(leaf, intermediate[1])
        forwarded = {"X-Forwarded-Client-Cert": headers["X-Forwarded-Client-Cert"]}
        self.assertEqual(self.issue(headers=forwarded).json()["error"], "invalid_client")
        response = self.issue(headers=headers)
        self.assertEqual(response.status_code, 200, response.content)

    def test_certificate_source(self):
        """Only the configured source can present a certificate (forged header, proxy's own)."""
        root = issue_certificate("root", authority=True)
        _, leaf = issue_certificate("service", root)
        _, proxy = issue_certificate("proxy", root)
        self.trust(root)
        self.provider.mtls_client_metadata = {
            "token_endpoint_auth_method": "tls_client_auth",
            "tls_client_auth_subject_dn": "CN=service",
        }
        self.provider.tls_client_certificate_bound_access_tokens = True
        self.provider.save()
        # By default anyone who can reach authentik could send this header.
        self.assertEqual(self.issue(headers=proxy_headers(leaf)).json()["error"], "invalid_client")
        response = self.issue(headers=tls_peer_headers(leaf))
        self.assertEqual(response.status_code, 200, response.content)
        userinfo = reverse("authentik_providers_oauth2:userinfo")
        auth = {"Authorization": f"Bearer {response.json()['access_token']}"}
        self.assertEqual(
            self.client.get(userinfo, headers=auth | proxy_headers(leaf)).status_code, 401
        )
        with CONFIG.patch("oauth2.mtls_certificate_source", SOURCE_HEADER):
            # The proxy's own TLS client certificate is not the client's.
            self.assertEqual(
                self.client.get(userinfo, headers=auth | tls_peer_headers(leaf)).status_code, 401
            )
            both = tls_peer_headers(proxy) | proxy_headers(leaf)
            self.assertEqual(
                self.issue(headers=tls_peer_headers(leaf)).json()["error"], "invalid_client"
            )
            response = self.issue(headers=both)
            self.assertEqual(response.status_code, 200, response.content)
            bound = AccessToken.objects.get(token=response.json()["access_token"])
            self.assertEqual(bound.certificate_thumbprint, thumbprint(leaf))

    def test_api_self_signed_requires_header_source(self):
        """Self-signed certificates can't pass authentik's own TLS listener."""
        _, leaf = issue_certificate("client")
        self.client.force_login(create_test_admin_user())
        url = reverse("authentik_api:oauth2provider-detail", kwargs={"pk": self.provider.pk})
        metadata = {
            "token_endpoint_auth_method": "self_signed_tls_client_auth",
            "jwks": as_jwks(leaf),
        }
        response = self.client.patch(
            url, {"mtls_client_metadata": metadata}, content_type="application/json"
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertIn("AUTHENTIK_OAUTH2__MTLS_CERTIFICATE_SOURCE", response.content.decode())
        with CONFIG.patch("oauth2.mtls_certificate_source", SOURCE_HEADER):
            response = self.client.patch(
                url, {"mtls_client_metadata": metadata}, content_type="application/json"
            )
        self.assertEqual(response.status_code, 200, response.content)
