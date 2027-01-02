"""SAML Source AuthnRequest tests"""

import xmlsec
from django.test import RequestFactory, TestCase
from lxml.etree import fromstring  # nosec

from authentik.common.saml.constants import (
    NS_SAML_ASSERTION,
    NS_SAML_PROTOCOL,
    SAML_NAME_ID_FORMAT_UNSPECIFIED,
)
from authentik.core.tests.utils import create_test_cert, create_test_flow
from authentik.lib.generators import generate_id
from authentik.sources.saml.models import SAMLBindingTypes, SAMLLoginHintMode, SAMLSource
from authentik.sources.saml.processors.request import RequestProcessor


class TestRequestProcessor(TestCase):
    """Test SAML AuthnRequest generation"""

    def setUp(self):
        self.factory = RequestFactory()
        self.source = SAMLSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            issuer_override="authentik",
            sso_url="https://idp.example.com/sso",
            pre_authentication_flow=create_test_flow(),
        )

    def test_force_authn_flag(self):
        """Test that ForceAuthn attribute is set when force_authn is True"""
        self.source.force_authn = True
        self.source.save()

        request = self.factory.get("/")
        request.session = {}

        processor = RequestProcessor(self.source, request, "")
        auth_n = processor.get_auth_n()

        self.assertEqual(auth_n.attrib.get("ForceAuthn"), "true")

    def test_login_hint_subject(self):
        """Test that the login hint is sent as Subject before the NameIDPolicy"""
        self.source.login_hint_mode = SAMLLoginHintMode.SUBJECT
        self.source.save()

        request = self.factory.get("/")
        request.session = {}

        auth_n = RequestProcessor(self.source, request, "", "user@example.com").get_auth_n()

        subject = auth_n.find(f"{{{NS_SAML_ASSERTION}}}Subject")
        name_id = subject.find(f"{{{NS_SAML_ASSERTION}}}NameID")
        self.assertEqual(name_id.text, "user@example.com")
        self.assertEqual(name_id.attrib["Format"], SAML_NAME_ID_FORMAT_UNSPECIFIED)
        self.assertEqual(
            subject.getnext().tag,
            f"{{{NS_SAML_PROTOCOL}}}NameIDPolicy",
        )

    def test_login_hint_subject_signed(self):
        """Test that a signed AuthnRequest with a Subject verifies"""
        self.source.login_hint_mode = SAMLLoginHintMode.SUBJECT
        self.source.binding_type = SAMLBindingTypes.POST
        self.source.signing_kp = create_test_cert()
        self.source.save()

        request = self.factory.get("/")
        request.session = {}

        signed = RequestProcessor(self.source, request, "", "user@example.com").build_auth_n()
        root = fromstring(signed.encode())
        xmlsec.tree.add_ids(root, ["ID"])
        ctx = xmlsec.SignatureContext()
        ctx.key = xmlsec.Key.from_memory(
            self.source.signing_kp.certificate_data, xmlsec.constants.KeyDataFormatCertPem
        )
        ctx.verify(xmlsec.tree.find_node(root, xmlsec.constants.NodeSignature))
        self.assertIn("user@example.com", signed)

    def test_login_hint_not_subject(self):
        """Test that no Subject is sent unless the mode is subject"""
        request = self.factory.get("/")
        request.session = {}
        for mode in (SAMLLoginHintMode.NONE, SAMLLoginHintMode.QUERY_PARAMETER):
            self.source.login_hint_mode = mode
            auth_n = RequestProcessor(self.source, request, "", "user@example.com").get_auth_n()
            self.assertIsNone(auth_n.find(f"{{{NS_SAML_ASSERTION}}}Subject"))
