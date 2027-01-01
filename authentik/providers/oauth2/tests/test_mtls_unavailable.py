"""Without authentik.enterprise, mutual TLS fails closed."""

from unittest.mock import patch

from cryptography.hazmat.primitives.serialization import Encoding
from django.test import RequestFactory, TestCase
from django.urls import reverse

from authentik.core.models import Application
from authentik.core.tests.utils import create_test_flow
from authentik.crypto.models import CertificateKeyPair
from authentik.lib.config import CONFIG
from authentik.providers.oauth2.models import GrantType, OAuth2Provider
from authentik.providers.oauth2.mtls import (
    PKI,
    authenticate_certificate,
    available,
    certificate_matches,
    client_certificate_thumbprint,
    client_registration,
    mtls_endpoint_aliases,
    supported_auth_methods,
)
from authentik.providers.oauth2.tests.mtls import issue_certificate, thumbprint, tls_peer_headers
from authentik.providers.oauth2.tests.utils import OAuthTestCase


class TestAvailable(TestCase):
    def setUp(self):
        available.cache_clear()
        self.addCleanup(available.cache_clear)

    def test_available(self):
        """The import is attempted once, and a failure disables mutual TLS."""
        self.assertTrue(available())
        available.cache_clear()
        with patch(
            "authentik.providers.oauth2.mtls.import_module", side_effect=ImportError
        ) as import_module:
            self.assertFalse(available())
            self.assertFalse(available())
        import_module.assert_called_once()


class TestMutualTLSUnavailable(OAuthTestCase):
    def setUp(self):
        super().setUp()
        root = issue_certificate("root", authority=True)
        _, self.cert = issue_certificate("client", root)
        self.provider = OAuth2Provider.objects.create(
            name="mtls",
            authorization_flow=create_test_flow(),
            signing_key=self.keypair,
            grant_types=[GrantType.CLIENT_CREDENTIALS],
            mtls_client_metadata={
                "token_endpoint_auth_method": PKI,
                "tls_client_auth_subject_dn": "CN=client",
            },
        )
        self.provider.mtls_trusted_cas.add(
            CertificateKeyPair.objects.create(
                name="root", certificate_data=root[1].public_bytes(Encoding.PEM).decode()
            )
        )
        Application.objects.create(name="mtls", slug="mtls", provider=self.provider)
        self.request = RequestFactory().post(
            "/", {"client_id": self.provider.client_id}, headers=tls_peer_headers(self.cert)
        )

    def unavailable(self):
        return patch("authentik.providers.oauth2.mtls.available", return_value=False)

    def test_wrappers_fail_closed(self):
        """Each function behaves as if no certificate could ever be presented."""
        bound = thumbprint(self.cert)
        # With the implementation, the certificate authenticates and matches its binding.
        self.assertTrue(authenticate_certificate(self.request, self.provider))
        self.assertTrue(certificate_matches(self.request, bound))
        with self.unavailable():
            self.assertFalse(authenticate_certificate(self.request, self.provider))
            self.assertIsNone(client_certificate_thumbprint(self.request))
            self.assertFalse(certificate_matches(self.request, bound))
            # Unbound tokens are unaffected.
            self.assertTrue(certificate_matches(self.request, None))
            self.assertEqual(supported_auth_methods(), [])
            with self.assertRaises(ValueError):
                client_registration({}, PKI, self.provider)
            with CONFIG.patch("oauth2.mtls_endpoint_origin", "https://mtls.example.org"):
                self.assertEqual(mtls_endpoint_aliases({"token_endpoint": "https://a/t"}), {})

    def test_token_endpoint(self):
        """A certificate client can't fall back to its client secret."""
        url = reverse("authentik_providers_oauth2:token")
        body = {"grant_type": "client_credentials", "client_id": self.provider.client_id}
        headers = tls_peer_headers(self.cert)
        self.assertEqual(self.client.post(url, body, headers=headers).status_code, 200)
        with self.unavailable():
            response = self.client.post(url, body, headers=headers)
            self.assertEqual(response.json()["error"], "invalid_client")
            response = self.client.post(
                url, body | {"client_secret": self.provider.client_secret}, headers=headers
            )
            self.assertEqual(response.json()["error"], "invalid_client")

    def test_discovery(self):
        """Discovery offers no certificate methods."""
        url = reverse(
            "authentik_providers_oauth2:provider-info", kwargs={"application_slug": "mtls"}
        )
        with self.unavailable():
            info = self.client.get(url).json()
        self.assertFalse(info["tls_client_certificate_bound_access_tokens"])
        self.assertNotIn(PKI, info["token_endpoint_auth_methods_supported"])
