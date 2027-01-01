"""Published RFC 8705 test vectors and the client certificate source."""

from datetime import timedelta
from urllib.parse import quote, quote_plus

from cryptography.hazmat.primitives.serialization import Encoding
from django.test import RequestFactory, TestCase
from django.utils import timezone
from jwt.algorithms import ECAlgorithm

from authentik.enterprise.providers.oauth2.mtls import (
    SOURCE_HEADER,
    SOURCE_TLS,
    client_certificate_thumbprint,
    jwks_source,
    registered_certificates,
    supported_auth_methods,
    validate_client_metadata,
)
from authentik.lib.config import CONFIG
from authentik.providers.oauth2.mtls import PKI, SELF_SIGNED
from authentik.providers.oauth2.tests.mtls import (
    PROXY_SECRET,
    as_jwks,
    header_source,
    issue_certificate,
    proxy_headers,
    tls_peer_headers,
)
from authentik.sources.oauth.models import OAuthSource


class TestCertificateThumbprint(TestCase):
    def test_rfc8705_appendix_a(self):
        """Appendix A, Figures 5 and 6 give the expected thumbprint and certificate."""
        certificate = """-----BEGIN CERTIFICATE-----
MIIBBjCBrAIBAjAKBggqhkjOPQQDAjAPMQ0wCwYDVQQDDARtdGxzMB4XDTE4MTAx
ODEyMzcwOVoXDTIyMDUwMjEyMzcwOVowDzENMAsGA1UEAwwEbXRsczBZMBMGByqG
SM49AgEGCCqGSM49AwEHA0IABNcnyxwqV6hY8QnhxxzFQ03C7HKW9OylMbnQZjjJ
/Au08/coZwxS7LfA4vOLS9WuneIXhbGGWvsDSb0tH6IxLm8wCgYIKoZIzj0EAwID
SQAwRgIhAP0RC1E+vwJD/D1AGHGzuri+hlV/PpQEKTWUVeORWz83AiEA5x2eXZOV
bUlJSGQgjwD5vaUaKlLR50Q2DmFfQj1L+SY=
-----END CERTIFICATE-----
"""
        request = RequestFactory().get(
            "/",
            headers={
                "X-Authentik-TLS-Peer": "1",
                "X-Forwarded-Client-Cert": "Cert=" + quote_plus(certificate),
            },
        )
        self.assertEqual(
            client_certificate_thumbprint(request), "A4DtL2JmUMhAsvJj5tKyn64SqzmuXbMrJa0n761y5v0"
        )


class TestCertificateSource(TestCase):
    """Each source reads only its own input, so neither can stand in for the other."""

    def setUp(self):
        self.client_cert = issue_certificate("client")[1]
        self.proxy_cert = issue_certificate("proxy")[1]
        self.factory = RequestFactory()

    def thumbprint(self, **headers):
        return client_certificate_thumbprint(self.factory.get("/", headers=headers))

    def test_tls_source_is_default(self):
        """A client can send SSL-Client-Cert itself, so the default source ignores it."""
        self.assertEqual(CONFIG.get("oauth2.mtls_certificate_source"), SOURCE_TLS)
        self.assertIsNone(self.thumbprint(**proxy_headers(self.client_cert)))
        self.assertIsNotNone(self.thumbprint(**tls_peer_headers(self.client_cert)))
        forwarded = tls_peer_headers(self.client_cert)["X-Forwarded-Client-Cert"]
        self.assertIsNone(self.thumbprint(**{"X-Forwarded-Client-Cert": forwarded}))

    def test_header_source_ignores_handshake(self):
        """A proxy's own TLS client certificate must not stand in for the client's."""
        with header_source():
            self.assertIsNone(self.thumbprint(**tls_peer_headers(self.proxy_cert)))
            expected = self.thumbprint(**proxy_headers(self.client_cert))
            self.assertIsNotNone(expected)
            both = tls_peer_headers(self.proxy_cert) | proxy_headers(self.client_cert)
            self.assertEqual(self.thumbprint(**both), expected)

    def test_header_source_requires_proxy_secret(self):
        """Any host in the trusted proxy CIDRs can set SSL-Client-Cert, but only the proxy
        knows the secret."""
        with header_source():
            self.assertIsNotNone(self.thumbprint(**proxy_headers(self.client_cert)))
            self.assertIsNone(self.thumbprint(**proxy_headers(self.client_cert, secret=None)))
            self.assertIsNone(self.thumbprint(**proxy_headers(self.client_cert, secret="wrong")))
            self.assertIsNone(
                self.thumbprint(**proxy_headers(self.client_cert, secret=PROXY_SECRET + "x"))
            )
        with CONFIG.patch("oauth2.mtls_certificate_source", SOURCE_HEADER):
            # Unset, the secret can't be matched, even by an empty header.
            self.assertIsNone(self.thumbprint(**proxy_headers(self.client_cert, secret="")))
            self.assertEqual(supported_auth_methods(), [])
            short = "s" * 31
            with CONFIG.patch("oauth2.mtls_proxy_secret", short):
                self.assertIsNone(self.thumbprint(**proxy_headers(self.client_cert, secret=short)))
                self.assertEqual(supported_auth_methods(), [])

    def test_header_source_rejects_malformed_and_multiple(self):
        """Only a single well-formed PEM can be one client's leaf certificate."""
        with header_source():
            self.assertIsNotNone(self.thumbprint(**proxy_headers(self.client_cert)))
            headers = proxy_headers(self.client_cert)
            headers["SSL-Client-Cert"] = "not-a-certificate"
            self.assertIsNone(self.thumbprint(**headers))
            headers["SSL-Client-Cert"] = ""
            self.assertIsNone(self.thumbprint(**headers))
            _, second = issue_certificate("second")
            combined = proxy_headers(self.client_cert)
            combined["SSL-Client-Cert"] += "," + quote(second.public_bytes(Encoding.PEM), safe="")
            self.assertIsNone(self.thumbprint(**combined))

    def test_unknown_source(self):
        with CONFIG.patch("oauth2.mtls_certificate_source", "x-forwarded-client-cert"):
            self.assertIsNone(self.thumbprint(**tls_peer_headers(self.client_cert)))
            self.assertIsNone(self.thumbprint(**proxy_headers(self.client_cert)))
            self.assertEqual(supported_auth_methods(), [])

    def test_supported_auth_methods(self):
        """The router's TLS listener only accepts certificates from the brand's authorities."""
        self.assertEqual(supported_auth_methods(), [PKI])
        with header_source():
            self.assertEqual(supported_auth_methods(), [PKI, SELF_SIGNED])


class TestSelfSignedRegistration(TestCase):
    """The §2.2.2 registration rules: public JWKs whose x5c matches the key."""

    def test_registered_certificates_parses_the_registered_certificate(self):
        _, cert = issue_certificate("client")
        self.assertEqual(registered_certificates(as_jwks(cert)), [cert])

    def test_registered_certificates_rejects_private_material(self):
        _, cert = issue_certificate("client")
        jwk = as_jwks(cert)["keys"][0]
        for param in ("d", "k", "p", "q", "dp", "dq", "qi", "oth", "priv"):
            with self.subTest(param=param):
                with self.assertRaises(ValueError):
                    registered_certificates({"keys": [{**jwk, param: "x"}]})

    def test_registered_certificates_rejects_key_mismatch(self):
        """RFC 7517 §4.7: the x5c leaf must carry the JWK's public key."""
        _, cert = issue_certificate("client")
        other_key, _ = issue_certificate("other")
        jwk = ECAlgorithm.to_jwk(other_key.public_key(), as_dict=True)
        jwk["x5c"] = as_jwks(cert)["keys"][0]["x5c"]
        with self.assertRaises(ValueError):
            registered_certificates({"keys": [jwk]})

    def test_registered_certificates_rejects_malformed_sets(self):
        for jwks in (
            {},
            {"keys": "not-a-list"},
            {"keys": [{}]},
            {"keys": [{"kty": "EC", "crv": "P-256", "x": "x", "y": "y"}]},
            "not-a-dict",
        ):
            with self.subTest(jwks=jwks):
                with self.assertRaises(ValueError):
                    registered_certificates(jwks)

    def test_validate_client_metadata_identity_rules(self):
        validate_client_metadata(
            {"token_endpoint_auth_method": PKI, "tls_client_auth_subject_dn": "CN=client"}
        )
        validate_client_metadata(
            {"token_endpoint_auth_method": PKI, "tls_client_auth_san_dns": "client.example"}
        )
        validate_client_metadata(
            {
                "token_endpoint_auth_method": SELF_SIGNED,
                "jwks": as_jwks(issue_certificate("c")[1]),
            }
        )
        # Exactly one PKI identity field, well-formed; self-signed needs exactly
        # a jwks or an approved jwks_uri, never both and never a PKI subject too.
        for metadata in (
            "not-a-dict",
            {"token_endpoint_auth_method": PKI},
            {
                "token_endpoint_auth_method": PKI,
                "tls_client_auth_subject_dn": "CN=client",
                "tls_client_auth_san_dns": "client.example",
            },
            {"token_endpoint_auth_method": PKI, "tls_client_auth_subject_dn": ""},
            {"token_endpoint_auth_method": PKI, "tls_client_auth_san_ip": "not-an-ip"},
            {"token_endpoint_auth_method": SELF_SIGNED},
            {
                "token_endpoint_auth_method": SELF_SIGNED,
                "jwks": as_jwks(issue_certificate("c")[1]),
                "tls_client_auth_subject_dn": "CN=c",
            },
        ):
            with self.subTest(metadata=metadata):
                with self.assertRaises(ValueError):
                    validate_client_metadata(metadata)

    def test_validate_client_metadata_rejects_expired_registration(self):
        now = timezone.now()
        _, expired = issue_certificate("client", not_valid_after=now - timedelta(hours=1))
        with self.assertRaises(ValueError):
            validate_client_metadata(
                {
                    "token_endpoint_auth_method": SELF_SIGNED,
                    "jwks": as_jwks(expired),
                }
            )

    def test_jwks_source_requires_an_approved_https_source(self):
        self.assertIsNone(jwks_source("http://example.org/jwks"))
        self.assertIsNone(jwks_source("https://example.org/jwks"))
        self.assertIsNone(jwks_source(None))
        source = OAuthSource.objects.create(
            name="keys", slug="keys", oidc_jwks_url="https://example.org/jwks"
        )
        self.assertEqual(jwks_source("https://example.org/jwks"), source)
        source.enabled = False
        source.save()
        self.assertIsNone(jwks_source("https://example.org/jwks"))
