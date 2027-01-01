"""Mutual TLS is an enterprise feature: setting it up requires a license, using it doesn't."""

from cryptography.hazmat.primitives.serialization import Encoding
from django.urls import reverse

from authentik.core.models import Application
from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.crypto.models import CertificateKeyPair
from authentik.providers.oauth2.models import GrantType, OAuth2Provider
from authentik.providers.oauth2.mtls import PKI
from authentik.providers.oauth2.tests.mtls import (
    enterprise_license,
    issue_certificate,
    tls_peer_headers,
)
from authentik.providers.oauth2.tests.utils import OAuthTestCase


class TestMutualTLSLicense(OAuthTestCase):
    def setUp(self):
        super().setUp()
        self.root = issue_certificate("root", authority=True)
        self.ca = CertificateKeyPair.objects.create(
            name="root", certificate_data=self.root[1].public_bytes(Encoding.PEM).decode()
        )
        self.provider = OAuth2Provider.objects.create(
            name="mtls",
            authorization_flow=create_test_flow(),
            signing_key=self.keypair,
            grant_types=[GrantType.CLIENT_CREDENTIALS],
        )
        Application.objects.create(name="mtls", slug="mtls", provider=self.provider)
        self.url = reverse("authentik_api:oauth2provider-detail", kwargs={"pk": self.provider.pk})
        self.client.force_login(create_test_admin_user())

    def patch_provider(self, data: dict):
        return self.client.patch(self.url, data, content_type="application/json")

    def test_settings_require_license(self):
        """Each mutual TLS setting needs a license."""
        for field, value in (
            (
                "mtls_client_metadata",
                {"token_endpoint_auth_method": PKI, "tls_client_auth_subject_dn": "CN=client"},
            ),
            ("tls_client_certificate_bound_access_tokens", True),
            ("mtls_trusted_cas", [str(self.ca.pk)]),
        ):
            with self.subTest(field=field):
                response = self.patch_provider({field: value})
                self.assertEqual(response.status_code, 400, response.content)
                self.assertIn("Enterprise is required", response.json()[field][0])
                with enterprise_license():
                    response = self.patch_provider({field: value})
                self.assertEqual(response.status_code, 200, response.content)

    def test_clearing_and_other_changes_need_no_license(self):
        """An unlicensed instance can still turn mutual TLS off or edit other settings."""
        self.provider.mtls_client_metadata = {
            "token_endpoint_auth_method": PKI,
            "tls_client_auth_subject_dn": "CN=client",
        }
        self.provider.save()
        self.assertEqual(self.patch_provider({"name": "renamed"}).status_code, 200)
        response = self.patch_provider(
            {"mtls_client_metadata": {}, "tls_client_certificate_bound_access_tokens": False}
        )
        self.assertEqual(response.status_code, 200, response.content)

    def test_existing_setup_works_without_license(self):
        """The license is only checked when mutual TLS is set up, so an expired license doesn't
        lock certificate clients out."""
        _, cert = issue_certificate("client", self.root)
        self.provider.mtls_trusted_cas.add(self.ca)
        self.provider.mtls_client_metadata = {
            "token_endpoint_auth_method": PKI,
            "tls_client_auth_subject_dn": "CN=client",
        }
        self.provider.save()
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            {"grant_type": "client_credentials", "client_id": self.provider.client_id},
            headers=tls_peer_headers(cert),
        )
        self.assertEqual(response.status_code, 200, response.content)
