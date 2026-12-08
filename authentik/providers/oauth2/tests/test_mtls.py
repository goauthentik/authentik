"""Published RFC 8705 test vectors and the client certificate source."""

from unittest import TestCase
from urllib.parse import quote_plus

from django.test import RequestFactory

from authentik.lib.config import CONFIG
from authentik.providers.oauth2.mtls import (
    PKI,
    SELF_SIGNED,
    SOURCE_HEADER,
    SOURCE_TLS,
    client_certificate_thumbprint,
    supported_auth_methods,
)
from authentik.providers.oauth2.tests.mtls import (
    PROXY_SECRET,
    header_source,
    issue_certificate,
    proxy_headers,
    tls_peer_headers,
)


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
