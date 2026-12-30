"""Periodic Service Provider metadata update for SAML providers"""

from django.test import TestCase
from requests_mock import Mocker

from authentik.core.tests.utils import create_test_cert, create_test_flow
from authentik.crypto.models import CertificateKeyPairRing
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.lib.tests.utils import load_fixture
from authentik.providers.saml.models import SAMLProvider
from authentik.providers.saml.tasks import update_saml_provider_metadata


class TestProviderMetadataRefresh(TestCase):
    url = "https://sp-b.example.org/metadata"

    def setUp(self):
        self.provider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            acs_url="https://old.example.org/acs",
            metadata_url=self.url,
        )

    @Mocker()
    def test_updates_from_metadata(self, mock: Mocker):
        """Settings come from the SP metadata, and the SP certificates go into rings"""
        mock.get(self.url, text=load_fixture("fixtures/multi_signing_certs.xml"))

        update_saml_provider_metadata.send(self.provider.pk)

        self.provider.refresh_from_db()
        self.assertEqual(self.provider.audience, "https://sp-b.example.org/shibboleth")
        self.assertNotEqual(self.provider.acs_url, "https://old.example.org/acs")
        self.assertIsNotNone(self.provider.verification_kp_ring)
        self.assertEqual(self.provider.verification_kp_ring.bindings.count(), 2)
        self.assertIsNotNone(self.provider.encryption_kp_ring)
        self.assertEqual(self.provider.encryption_kp_ring.bindings.count(), 1)

    @Mocker()
    def test_second_run_is_unchanged(self, mock: Mocker):
        """Running again with the same metadata changes nothing"""
        mock.get(self.url, text=load_fixture("fixtures/multi_signing_certs.xml"))
        update_saml_provider_metadata.send(self.provider.pk)
        self.provider.refresh_from_db()
        ring_pk = self.provider.verification_kp_ring_id

        update_saml_provider_metadata.send(self.provider.pk)

        self.provider.refresh_from_db()
        self.assertEqual(self.provider.verification_kp_ring_id, ring_pk)
        self.assertEqual(CertificateKeyPairRing.objects.filter(pk=ring_pk).count(), 1)

    @Mocker()
    def test_trust_anchor_rejects_unsigned_metadata(self, mock: Mocker):
        """With a trust certificate, unsigned SP metadata is not applied"""
        self.provider.metadata_trust_kp = create_test_cert()
        self.provider.save()
        mock.get(self.url, text=load_fixture("fixtures/multi_signing_certs.xml"))

        update_saml_provider_metadata.send(self.provider.pk)

        self.provider.refresh_from_db()
        self.assertEqual(self.provider.acs_url, "https://old.example.org/acs")
        self.assertIsNone(self.provider.verification_kp_ring)
        self.assertTrue(
            Event.objects.filter(
                action=EventAction.CONFIGURATION_ERROR,
                context__message__icontains="from metadata URL",
            ).exists()
        )

    @Mocker()
    def test_disabled_acceptance_refuses_metadata_without_trust(self, mock: Mocker):
        """With acceptance of the metadata certificates turned off and no trust certificate,
        SP metadata is refused"""
        self.provider.metadata_accept_published_certs = False
        self.provider.save()
        mock.get(self.url, text=load_fixture("fixtures/multi_signing_certs.xml"))

        update_saml_provider_metadata.send(self.provider.pk)

        self.provider.refresh_from_db()
        self.assertEqual(self.provider.acs_url, "https://old.example.org/acs")
        self.assertIsNone(self.provider.verification_kp_ring)

    @Mocker()
    def test_periodic_update_off_skips_provider(self, mock: Mocker):
        """With periodic updates turned off, the metadata URL is not checked again"""
        self.provider.metadata_periodic_update = False
        self.provider.save()
        mock.get(self.url, text=load_fixture("fixtures/multi_signing_certs.xml"))

        update_saml_provider_metadata.send(self.provider.pk)

        self.provider.refresh_from_db()
        self.assertEqual(self.provider.acs_url, "https://old.example.org/acs")
        self.assertFalse(mock.called)
