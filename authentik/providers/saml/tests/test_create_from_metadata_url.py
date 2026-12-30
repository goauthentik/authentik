"""Creating a SAML provider: the ACS URL is required only without a metadata URL"""

from django.test import TestCase
from requests_mock import Mocker

from authentik.core.tests.utils import create_test_flow
from authentik.lib.tests.utils import load_fixture
from authentik.providers.saml.api.providers import SAMLProviderSerializer
from authentik.providers.saml.models import SAMLProvider


class TestCreateFromMetadataURL(TestCase):
    url = "https://sp-b.example.org/metadata"

    def _data(self, **extra):
        return {
            "name": "create-from-url",
            "authorization_flow": create_test_flow().pk,
            "invalidation_flow": create_test_flow().pk,
            **extra,
        }

    def test_manual_creation_requires_acs_url(self):
        serializer = SAMLProviderSerializer(data=self._data())
        self.assertFalse(serializer.is_valid())
        self.assertIn("acs_url", serializer.errors)

    @Mocker()
    def test_metadata_url_creation_takes_acs_url_from_metadata(self, mock: Mocker):
        mock.get(self.url, text=load_fixture("fixtures/multi_signing_certs.xml"))
        serializer = SAMLProviderSerializer(data=self._data(metadata_url=self.url))
        self.assertTrue(serializer.is_valid(), serializer.errors)

        provider = serializer.save()

        provider.refresh_from_db()
        self.assertEqual(provider.audience, "https://sp-b.example.org/shibboleth")
        self.assertTrue(provider.acs_url)
        self.assertTrue(SAMLProvider.objects.filter(pk=provider.pk).exists())
