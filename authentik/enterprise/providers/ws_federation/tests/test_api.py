"""WS-Federation Provider API tests"""

from unittest import skipIf
from unittest.mock import patch

from cryptography.hazmat.backends.openssl.backend import backend
from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.models import Application
from authentik.core.tests.utils import create_test_admin_user, create_test_cert, create_test_flow
from authentik.crypto.builder import PrivateKeyAlg
from authentik.enterprise.providers.ws_federation.models import WSFederationProvider
from authentik.lib.generators import generate_id


class TestWSFederationProviderAPI(APITestCase):
    """WS-Federation Provider API tests"""

    def setUp(self) -> None:
        super().setUp()
        self.client.force_login(create_test_admin_user())

    @skipIf(backend._fips_enabled, "The FIPS provider has no Ed25519")
    def test_create_validate_unsupported_key_type(self):
        """Test validation rejects key types without an XML-DSIG transform (Ed25519)"""
        ed25519_cert = create_test_cert(PrivateKeyAlg.ED25519)

        response = self.client.post(
            reverse("authentik_api:wsfederationprovider-list"),
            data={
                "name": generate_id(),
                "authorization_flow": create_test_flow().pk,
                "invalidation_flow": create_test_flow().pk,
                "reply_url": "http://localhost",
                "wtrealm": generate_id(),
                "signing_kp": ed25519_cert.pk,
                "encryption_kp": ed25519_cert.pk,
                "sign_assertion": True,
            },
        )
        self.assertEqual(response.status_code, 400)
        message = (
            "Key type Ed25519 is not supported. Supported key types are: RSA, Elliptic Curve, DSA."
        )
        self.assertJSONEqual(
            response.content,
            {"signing_kp": [message], "encryption_kp": [message]},
        )

    def test_metadata_cached_and_isolated_from_saml(self):
        """Test WS-Fed metadata caches signed XML and does not collide with SAML on the same pk"""
        self.client.logout()
        provider = WSFederationProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            signing_kp=create_test_cert(),
        )
        Application.objects.create(name=generate_id(), provider=provider, slug=generate_id())
        wsfed_url = reverse(
            "authentik_api:wsfederationprovider-metadata", kwargs={"pk": provider.pk}
        )
        saml_url = reverse("authentik_api:samlprovider-metadata", kwargs={"pk": provider.pk})

        res_wsfed = self.client.get(wsfed_url + "?download")
        self.assertEqual(res_wsfed.status_code, 200)
        self.assertIn("SecurityTokenServiceType", res_wsfed.content.decode())

        res_saml = self.client.get(saml_url + "?download")
        self.assertEqual(res_saml.status_code, 200)
        self.assertNotIn("SecurityTokenServiceType", res_saml.content.decode())
        self.assertNotEqual(res_wsfed["ETag"], res_saml["ETag"])

        with patch(
            "authentik.providers.saml.processors.metadata.sign_xml_element",
            side_effect=AssertionError,
        ):
            res_cached = self.client.get(wsfed_url + "?download")
            self.assertEqual(res_cached.status_code, 200)
            self.assertEqual(res_cached.content, res_wsfed.content)

            res_304 = self.client.get(wsfed_url + "?download", HTTP_IF_NONE_MATCH=res_wsfed["ETag"])
            self.assertEqual(res_304.status_code, 304)
