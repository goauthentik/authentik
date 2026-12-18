from django.test import TestCase

from authentik.core.tests.utils import create_test_cert, create_test_flow
from authentik.crypto.models import (
    CertificateKeyPair,
    CertificateKeyPairRing,
    CertificateKeyPairRingBinding,
)
from authentik.providers.saml.api.providers import SAMLProviderSerializer
from authentik.providers.saml.models import SAMLProvider


class TestProviderKeyringDetach(TestCase):
    """Unlinking a ring from a provider deletes the ring but keeps the keys."""

    def setUp(self):
        self.provider = SAMLProvider.objects.create(
            name="keyring-detach",
            authorization_flow=create_test_flow(),
            acs_url="https://sp.example.invalid/acs",
        )
        self.keypairs = [create_test_cert(), create_test_cert()]
        self.ring = CertificateKeyPairRing.objects.create(name="Provider ring")
        for idx, kp in enumerate(self.keypairs):
            CertificateKeyPairRingBinding.objects.create(ring=self.ring, keypair=kp, order=idx)
        self.provider.verification_kp_ring = self.ring
        self.provider.save()

    def test_unlink_ring_on_update_deletes_ring_keeps_keys(self):
        ring_pk = self.ring.pk
        SAMLProviderSerializer().update(self.provider, {"verification_kp_ring": None})
        self.provider.refresh_from_db()
        self.assertIsNone(self.provider.verification_kp_ring)
        self.assertFalse(CertificateKeyPairRing.objects.filter(pk=ring_pk).exists())
        for kp in self.keypairs:
            self.assertTrue(CertificateKeyPair.objects.filter(pk=kp.pk).exists())

    def test_update_without_ring_field_keeps_ring(self):
        ring_pk = self.ring.pk
        SAMLProviderSerializer().update(self.provider, {"name": "renamed"})
        self.provider.refresh_from_db()
        self.assertEqual(self.provider.verification_kp_ring_id, ring_pk)
        self.assertTrue(CertificateKeyPairRing.objects.filter(pk=ring_pk).exists())
