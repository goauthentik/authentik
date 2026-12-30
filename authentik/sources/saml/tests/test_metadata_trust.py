"""Periodic metadata update with a trust certificate on the SAML source"""

from django.test import TestCase
from requests_mock import Mocker

from authentik.core.tests.utils import create_test_cert, create_test_flow
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.lib.tests.utils import load_fixture
from authentik.sources.saml.models import SAMLSource
from authentik.sources.saml.processors.metadata_parser import IdentityProviderMetadataParser
from authentik.sources.saml.tasks import update_saml_source_metadata


class TestSourceMetadataTrust(TestCase):
    url = "http://idp.example.com/saml/metadata"

    def setUp(self):
        self.source = SAMLSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            sso_url="https://old.company/sso",
            pre_authentication_flow=create_test_flow(),
            metadata_url=self.url,
        )

    @Mocker()
    def test_trust_anchor_rejects_unsigned_metadata(self, mock: Mocker):
        """With a trust certificate, unsigned metadata is not applied on a periodic update"""
        self.source.metadata_trust_kp = create_test_cert()
        self.source.save()
        mock.get(self.url, text=load_fixture("fixtures/idp_metadata.xml"))

        update_saml_source_metadata.send(self.source.pk)

        self.source.refresh_from_db()
        self.assertEqual(self.source.sso_url, "https://old.company/sso")
        self.assertTrue(
            Event.objects.filter(
                action=EventAction.CONFIGURATION_ERROR,
                context__message__icontains="from metadata URL",
            ).exists()
        )

    @Mocker()
    def test_no_trust_anchor_accepts_metadata(self, mock: Mocker):
        """Without a trust certificate, the metadata is applied on its own terms"""
        mock.get(self.url, text=load_fixture("fixtures/idp_metadata.xml"))

        update_saml_source_metadata.send(self.source.pk)

        self.source.refresh_from_db()
        self.assertEqual(self.source.sso_url, "https://saml.company/login/saml/")

    @Mocker()
    def test_disabled_acceptance_refuses_metadata_without_trust(self, mock: Mocker):
        """With acceptance of the metadata certificates turned off and no trust certificate,
        metadata is refused"""
        self.source.metadata_accept_published_certs = False
        self.source.save()
        mock.get(self.url, text=load_fixture("fixtures/idp_metadata.xml"))

        update_saml_source_metadata.send(self.source.pk)

        self.source.refresh_from_db()
        self.assertEqual(self.source.sso_url, "https://old.company/sso")
        self.assertTrue(
            Event.objects.filter(
                action=EventAction.CONFIGURATION_ERROR,
                context__message__icontains="from metadata URL",
            ).exists()
        )

    @Mocker()
    def test_periodic_update_off_skips_source(self, mock: Mocker):
        """With periodic updates turned off, the metadata URL is not checked again"""
        self.source.metadata_periodic_update = False
        self.source.save()
        mock.get(self.url, text=load_fixture("fixtures/idp_metadata.xml"))

        update_saml_source_metadata.send(self.source.pk)

        self.source.refresh_from_db()
        self.assertEqual(self.source.sso_url, "https://old.company/sso")
        self.assertFalse(mock.called)


class TestSourceMetadataParserAcceptance(TestCase):
    """Manual apply uses the same rule: without a trust certificate, the certificates in the
    metadata are accepted only when the setting allows it"""

    def test_accepted_by_default(self):
        metadata = IdentityProviderMetadataParser().parse(load_fixture("fixtures/idp_metadata.xml"))
        self.assertTrue(metadata.sso_location)

    def test_refused_when_setting_is_off(self):
        with self.assertRaises(ValueError):
            IdentityProviderMetadataParser(accept_published_certs=False).parse(
                load_fixture("fixtures/idp_metadata.xml")
            )
