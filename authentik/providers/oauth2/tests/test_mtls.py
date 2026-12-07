"""Published RFC 8705 test vectors."""

from unittest import TestCase
from urllib.parse import quote

from django.test import RequestFactory

from authentik.providers.oauth2.mtls import client_certificate_thumbprint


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
            "/", headers={"SSL-Client-Cert": quote(certificate, safe="")}
        )
        self.assertEqual(
            client_certificate_thumbprint(request), "A4DtL2JmUMhAsvJj5tKyn64SqzmuXbMrJa0n761y5v0"
        )
