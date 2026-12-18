from django.test import TestCase

from authentik.core.tests.utils import create_test_cert, create_test_flow
from authentik.crypto.models import (
    CertificateKeyPair,
    CertificateKeyPairRing,
    CertificateKeyPairRingBinding,
)
from authentik.sources.saml.api.source import SAMLSourceSerializer
from authentik.sources.saml.models import SAMLBindingTypes, SAMLSource


class TestSourceKeyringCleanup(TestCase):
    """Deleting a SAML source removes the rings it owns, but keeps the keys."""

    def setUp(self):
        self.source = SAMLSource.objects.create(
            slug="keyring-cleanup",
            pre_authentication_flow=create_test_flow(),
            binding_type=SAMLBindingTypes.POST,
        )
        self.keypairs = [create_test_cert(), create_test_cert()]
        self.ring = CertificateKeyPairRing.objects.create(name="Source ring")
        for idx, kp in enumerate(self.keypairs):
            CertificateKeyPairRingBinding.objects.create(ring=self.ring, keypair=kp, order=idx)
        self.source.verification_kp_ring = self.ring
        self.source.save()

    def test_delete_source_removes_its_ring(self):
        ring_pk = self.ring.pk
        self.source.delete()
        self.assertFalse(CertificateKeyPairRing.objects.filter(pk=ring_pk).exists())
        self.assertFalse(CertificateKeyPairRingBinding.objects.filter(ring_id=ring_pk).exists())

    def test_delete_source_keeps_keys(self):
        self.source.delete()
        for kp in self.keypairs:
            self.assertTrue(CertificateKeyPair.objects.filter(pk=kp.pk).exists())

    def test_delete_source_without_ring(self):
        self.source.verification_kp_ring = None
        self.source.save()
        self.source.delete()
        self.assertFalse(SAMLSource.objects.filter(slug="keyring-cleanup").exists())

    def test_unlink_ring_on_update_deletes_ring_keeps_keys(self):
        ring_pk = self.ring.pk
        SAMLSourceSerializer().update(self.source, {"verification_kp_ring": None})
        self.source.refresh_from_db()
        self.assertIsNone(self.source.verification_kp_ring)
        self.assertFalse(CertificateKeyPairRing.objects.filter(pk=ring_pk).exists())
        for kp in self.keypairs:
            self.assertTrue(CertificateKeyPair.objects.filter(pk=kp.pk).exists())

    def test_update_without_ring_field_keeps_ring(self):
        ring_pk = self.ring.pk
        SAMLSourceSerializer().update(self.source, {"name": "renamed"})
        self.source.refresh_from_db()
        self.assertEqual(self.source.verification_kp_ring_id, ring_pk)
        self.assertTrue(CertificateKeyPairRing.objects.filter(pk=ring_pk).exists())
