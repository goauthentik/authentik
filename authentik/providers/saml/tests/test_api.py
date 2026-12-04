"""SAML Provider API Tests"""

from json import loads
from tempfile import TemporaryFile
from unittest import skipIf

from cryptography.hazmat.backends.openssl.backend import backend
from django.urls import reverse
from requests_mock import Mocker
from rest_framework.test import APITestCase

from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Application
from authentik.core.tests.utils import create_test_admin_user, create_test_cert, create_test_flow
from authentik.crypto.builder import PrivateKeyAlg
from authentik.flows.models import FlowDesignation
from authentik.lib.generators import generate_id
from authentik.lib.tests.utils import load_fixture
from authentik.providers.saml.models import SAMLPropertyMapping, SAMLProvider


class TestSAMLProviderAPI(APITestCase):
    """SAML Provider API Tests"""

    def setUp(self) -> None:
        super().setUp()
        self.user = create_test_admin_user()
        self.client.force_login(self.user)

    def test_detail(self):
        """Test detail"""
        provider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
        )
        response = self.client.get(
            reverse("authentik_api:samlprovider-detail", kwargs={"pk": provider.pk}),
        )
        self.assertEqual(200, response.status_code)
        Application.objects.create(name=generate_id(), provider=provider, slug=generate_id())
        response = self.client.get(
            reverse("authentik_api:samlprovider-detail", kwargs={"pk": provider.pk}),
        )
        self.assertEqual(200, response.status_code)

    def test_create_validate_signing_kp(self):
        """Test create"""
        cert = create_test_cert()
        response = self.client.post(
            reverse("authentik_api:samlprovider-list"),
            data={
                "name": generate_id(),
                "authorization_flow": create_test_flow().pk,
                "invalidation_flow": create_test_flow().pk,
                "acs_url": "http://localhost",
                "signing_kp": cert.pk,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {
                "non_field_errors": [
                    (
                        "With a signing keypair selected, at least one "
                        "of 'Sign assertion' and 'Sign Response' must be selected."
                    )
                ]
            },
        )
        response = self.client.post(
            reverse("authentik_api:samlprovider-list"),
            data={
                "name": generate_id(),
                "authorization_flow": create_test_flow().pk,
                "invalidation_flow": create_test_flow().pk,
                "acs_url": "http://localhost",
                "signing_kp": cert.pk,
                "sign_assertion": True,
            },
        )
        self.assertEqual(response.status_code, 201)

    @skipIf(backend._fips_enabled, "The FIPS provider has no Ed25519")
    def test_create_validate_unsupported_key_type(self):
        """Test validation rejects unsupported key types (Ed25519)"""

        # Create an Ed25519 certificate
        ed25519_cert = create_test_cert(PrivateKeyAlg.ED25519)

        response = self.client.post(
            reverse("authentik_api:samlprovider-list"),
            data={
                "name": generate_id(),
                "authorization_flow": create_test_flow().pk,
                "invalidation_flow": create_test_flow().pk,
                "acs_url": "http://localhost",
                "signing_kp": ed25519_cert.pk,
                "sign_assertion": True,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("signing_kp", loads(response.content))
        self.assertJSONEqual(
            response.content,
            {
                "signing_kp": [
                    "Key type Ed25519 is not supported. "
                    "Supported key types are: RSA, Elliptic Curve, DSA."
                ]
            },
        )

    @skipIf(backend._fips_enabled, "The FIPS provider has no Ed25519")
    def test_create_validate_unsupported_key_type_verification_encryption(self):
        """Test validation rejects unsupported key types on the verification and encryption
        keypairs"""
        ed25519_cert = create_test_cert(PrivateKeyAlg.ED25519)

        response = self.client.post(
            reverse("authentik_api:samlprovider-list"),
            data={
                "name": generate_id(),
                "authorization_flow": create_test_flow().pk,
                "invalidation_flow": create_test_flow().pk,
                "acs_url": "http://localhost",
                "verification_kp": ed25519_cert.pk,
                "encryption_kp": ed25519_cert.pk,
            },
        )
        self.assertEqual(response.status_code, 400)
        message = (
            "Key type Ed25519 is not supported. Supported key types are: RSA, Elliptic Curve, DSA."
        )
        self.assertJSONEqual(
            response.content,
            {"verification_kp": [message], "encryption_kp": [message]},
        )

    def test_metadata(self):
        """Test metadata export (normal)"""
        self.client.logout()
        provider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
        )
        Application.objects.create(name=generate_id(), provider=provider, slug=generate_id())
        response = self.client.get(
            reverse("authentik_api:samlprovider-metadata", kwargs={"pk": provider.pk}),
        )
        self.assertEqual(200, response.status_code)

    def test_metadata_download(self):
        """Test metadata export (download)"""
        self.client.logout()
        provider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
        )
        Application.objects.create(name=generate_id(), provider=provider, slug=generate_id())
        response = self.client.get(
            reverse("authentik_api:samlprovider-metadata", kwargs={"pk": provider.pk})
            + "?download",
        )
        self.assertEqual(200, response.status_code)
        self.assertIn("Content-Disposition", response)
        # Test download with Accept: application/xml
        response = self.client.get(
            reverse("authentik_api:samlprovider-metadata", kwargs={"pk": provider.pk})
            + "?download",
            HTTP_ACCEPT="application/xml",
        )
        self.assertEqual(200, response.status_code)
        self.assertIn("Content-Disposition", response)

        response = self.client.get(
            reverse("authentik_api:samlprovider-metadata", kwargs={"pk": provider.pk})
            + "?download",
            HTTP_ACCEPT="application/xml;charset=UTF-8",
        )
        self.assertEqual(200, response.status_code)
        self.assertIn("Content-Disposition", response)

    def test_metadata_invalid(self):
        """Test metadata export (invalid)"""
        self.client.logout()
        # Provider without application
        provider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
        )
        response = self.client.get(
            reverse("authentik_api:samlprovider-metadata", kwargs={"pk": provider.pk}),
        )
        self.assertEqual(404, response.status_code)
        response = self.client.get(
            reverse("authentik_api:samlprovider-metadata", kwargs={"pk": "abc"}),
        )
        self.assertEqual(404, response.status_code)
        response = self.client.get(
            reverse("authentik_api:samlprovider-metadata", kwargs={"pk": provider.pk}),
            HTTP_ACCEPT="application/invalid-mime-type",
        )
        self.assertEqual(406, response.status_code)

    def test_import_success(self):
        """Test metadata import (success case)"""
        name = generate_id()
        authorization_flow = create_test_flow(FlowDesignation.AUTHORIZATION)
        invalidation_flow = create_test_flow(FlowDesignation.INVALIDATION)
        with TemporaryFile() as metadata:
            metadata.write(load_fixture("fixtures/simple.xml").encode())
            metadata.seek(0)
            response = self.client.post(
                reverse("authentik_api:samlprovider-import-metadata"),
                {
                    "file": metadata,
                    "name": name,
                    "authorization_flow": authorization_flow.pk,
                    "invalidation_flow": invalidation_flow.pk,
                },
                format="multipart",
            )
        self.assertEqual(201, response.status_code)
        body = response.json()
        self.assertIn("pk", body)
        self.assertEqual(body["name"], name)
        self.assertEqual(body["authorization_flow"], str(authorization_flow.pk))
        self.assertEqual(body["invalidation_flow"], str(invalidation_flow.pk))

    def test_import_failed(self):
        """Test metadata import (invalid xml)"""
        with TemporaryFile() as metadata:
            metadata.write(b"invalid")
            metadata.seek(0)
            response = self.client.post(
                reverse("authentik_api:samlprovider-import-metadata"),
                {
                    "file": metadata,
                    "name": generate_id(),
                    "authorization_flow": create_test_flow().pk,
                },
                format="multipart",
            )
        self.assertEqual(400, response.status_code)

    def test_import_doctype(self):
        """Test metadata import (document type declaration)"""
        authorization_flow = create_test_flow(FlowDesignation.AUTHORIZATION)
        invalidation_flow = create_test_flow(FlowDesignation.INVALIDATION)
        metadata_xml = load_fixture("fixtures/simple.xml").replace(
            '<?xml version="1.0"?>',
            '<?xml version="1.0"?><!DOCTYPE md:EntityDescriptor>',
        )
        with TemporaryFile() as metadata:
            metadata.write(metadata_xml.encode())
            metadata.seek(0)
            response = self.client.post(
                reverse("authentik_api:samlprovider-import-metadata"),
                {
                    "file": metadata,
                    "name": generate_id(),
                    "authorization_flow": authorization_flow.pk,
                    "invalidation_flow": invalidation_flow.pk,
                },
                format="multipart",
            )
        self.assertEqual(400, response.status_code)
        self.assertEqual(
            response.json(),
            ["Failed to import Metadata: XML document contains a DOCTYPE declaration"],
        )

    def test_import_invalid(self):
        """Test metadata import (invalid input)"""
        response = self.client.post(
            reverse("authentik_api:samlprovider-import-metadata"),
            {
                "name": generate_id(),
            },
            format="multipart",
        )
        self.assertEqual(400, response.status_code)

    @Mocker()
    def test_import_url_success(self, mock: Mocker):
        """Test metadata import from URL (success case)"""
        name = generate_id()
        url = "http://sp.example.com/saml/metadata"
        mock.get(url, text=load_fixture("fixtures/simple.xml"))
        response = self.client.post(
            reverse("authentik_api:samlprovider-import-metadata"),
            {
                "url": url,
                "name": name,
                "authorization_flow": create_test_flow(FlowDesignation.AUTHORIZATION).pk,
                "invalidation_flow": create_test_flow(FlowDesignation.INVALIDATION).pk,
            },
            format="multipart",
        )
        self.assertEqual(201, response.status_code)
        body = response.json()
        self.assertEqual(body["name"], name)
        self.assertEqual(body["metadata_url"], url)
        provider = SAMLProvider.objects.get(pk=body["pk"])
        self.assertEqual(provider.metadata_url, url)
        self.assertEqual(provider.acs_url, "http://localhost:8080/saml/acs")

    @Mocker()
    def test_import_url_failed(self, mock: Mocker):
        """Test metadata import from URL (download fails)"""
        url = "http://sp.example.com/saml/metadata"
        mock.get(url, status_code=500)
        response = self.client.post(
            reverse("authentik_api:samlprovider-import-metadata"),
            {
                "url": url,
                "name": generate_id(),
                "authorization_flow": create_test_flow(FlowDesignation.AUTHORIZATION).pk,
                "invalidation_flow": create_test_flow(FlowDesignation.INVALIDATION).pk,
            },
            format="multipart",
        )
        self.assertEqual(400, response.status_code)
        self.assertIn("url", response.json())
        self.assertFalse(SAMLProvider.objects.filter(metadata_url=url).exists())

    def test_import_file_and_url(self):
        """Test metadata import rejects a file and a URL at the same time"""
        with TemporaryFile() as metadata:
            metadata.write(load_fixture("fixtures/simple.xml").encode())
            metadata.seek(0)
            response = self.client.post(
                reverse("authentik_api:samlprovider-import-metadata"),
                {
                    "file": metadata,
                    "url": "http://sp.example.com/saml/metadata",
                    "name": generate_id(),
                    "authorization_flow": create_test_flow(FlowDesignation.AUTHORIZATION).pk,
                    "invalidation_flow": create_test_flow(FlowDesignation.INVALIDATION).pk,
                },
                format="multipart",
            )
        self.assertEqual(400, response.status_code)

    @Mocker()
    def test_update_metadata_url_validated(self, mock: Mocker):
        """Test that setting a metadata URL on an existing provider validates the metadata"""
        provider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            acs_url="http://localhost:8080/apps/user_saml/saml/acs",
        )
        url = "http://sp.example.com/saml/metadata"
        mock.get(url, text="<foo></foo>")
        response = self.client.patch(
            reverse("authentik_api:samlprovider-detail", kwargs={"pk": provider.pk}),
            {"metadata_url": url},
        )
        self.assertEqual(400, response.status_code)
        self.assertIn("metadata_url", response.json())
        mock.get(url, text=load_fixture("fixtures/simple.xml"))
        response = self.client.patch(
            reverse("authentik_api:samlprovider-detail", kwargs={"pk": provider.pk}),
            {"metadata_url": url},
        )
        self.assertEqual(200, response.status_code)
        provider.refresh_from_db()
        self.assertEqual(provider.metadata_url, url)

    @Mocker()
    def test_create_metadata_url_without_acs_url(self, mock: Mocker):
        """Test the ACS URL is taken from the metadata when only a metadata URL is given"""
        url = "http://sp.example.com/saml/metadata"
        mock.get(url, text=load_fixture("fixtures/simple.xml"))
        response = self.client.post(
            reverse("authentik_api:samlprovider-list"),
            {
                "name": generate_id(),
                "authorization_flow": create_test_flow(FlowDesignation.AUTHORIZATION).pk,
                "invalidation_flow": create_test_flow(FlowDesignation.INVALIDATION).pk,
                "metadata_url": url,
            },
            format="json",
        )
        self.assertEqual(201, response.status_code)
        provider = SAMLProvider.objects.get(pk=response.json()["pk"])
        self.assertEqual(provider.metadata_url, url)
        self.assertEqual(provider.acs_url, "http://localhost:8080/saml/acs")

    def test_create_metadata_file(self):
        """Test creating a provider from uploaded metadata fills in its settings once"""
        response = self.client.post(
            reverse("authentik_api:samlprovider-list"),
            {
                "name": generate_id(),
                "authorization_flow": create_test_flow(FlowDesignation.AUTHORIZATION).pk,
                "invalidation_flow": create_test_flow(FlowDesignation.INVALIDATION).pk,
                "metadata": load_fixture("fixtures/simple.xml"),
            },
            format="json",
        )
        self.assertEqual(201, response.status_code)
        self.assertNotIn("metadata", response.json())
        provider = SAMLProvider.objects.get(pk=response.json()["pk"])
        self.assertEqual(provider.metadata_url, "")
        self.assertEqual(provider.acs_url, "http://localhost:8080/saml/acs")
        self.assertEqual(provider.audience, "http://localhost:8080/saml/metadata")

    def test_create_metadata_file_transactional(self):
        """Test creating an application and provider from uploaded metadata, as the
        application wizard does"""
        uid = generate_id()
        response = self.client.put(
            reverse("authentik_api:core-transactional-application"),
            data={
                "app": {"name": uid, "slug": uid},
                "provider_model": "authentik_providers_saml.samlprovider",
                "provider": {
                    "name": uid,
                    "authorization_flow": str(create_test_flow(FlowDesignation.AUTHORIZATION).pk),
                    "invalidation_flow": str(create_test_flow(FlowDesignation.INVALIDATION).pk),
                    "acs_url": "",
                    "metadata_url": "",
                    "metadata": load_fixture("fixtures/simple.xml"),
                },
            },
            format="json",
        )
        self.assertJSONEqual(response.content.decode(), {"applied": True, "logs": []})
        provider = SAMLProvider.objects.get(name=uid)
        self.assertEqual(provider.acs_url, "http://localhost:8080/saml/acs")
        self.assertEqual(provider.audience, "http://localhost:8080/saml/metadata")
        self.assertEqual(Application.objects.get(slug=uid).provider.pk, provider.pk)

    def test_update_metadata_file(self):
        """Test uploading metadata for an existing provider overwrites its settings"""
        provider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            acs_url="http://old.example.com/saml/acs",
        )
        response = self.client.patch(
            reverse("authentik_api:samlprovider-detail", kwargs={"pk": provider.pk}),
            {"metadata": "<foo></foo>"},
        )
        self.assertEqual(400, response.status_code)
        self.assertIn("metadata", response.json())
        response = self.client.patch(
            reverse("authentik_api:samlprovider-detail", kwargs={"pk": provider.pk}),
            {"metadata": load_fixture("fixtures/simple.xml")},
        )
        self.assertEqual(200, response.status_code)
        provider.refresh_from_db()
        self.assertEqual(provider.acs_url, "http://localhost:8080/saml/acs")

    def test_metadata_file_and_url(self):
        """Test that uploaded metadata can't be combined with a metadata URL"""
        provider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            acs_url="http://old.example.com/saml/acs",
            metadata_url="http://sp.example.com/saml/metadata",
        )
        response = self.client.patch(
            reverse("authentik_api:samlprovider-detail", kwargs={"pk": provider.pk}),
            {"metadata": load_fixture("fixtures/simple.xml")},
        )
        self.assertEqual(400, response.status_code)
        self.assertIn("metadata", response.json())
        response = self.client.patch(
            reverse("authentik_api:samlprovider-detail", kwargs={"pk": provider.pk}),
            {"metadata": load_fixture("fixtures/simple.xml"), "metadata_url": ""},
        )
        self.assertEqual(200, response.status_code)
        provider.refresh_from_db()
        self.assertEqual(provider.metadata_url, "")
        self.assertEqual(provider.acs_url, "http://localhost:8080/saml/acs")

    def test_create_without_acs_url_or_metadata_url(self):
        """Test either an ACS URL or a metadata URL is required"""
        response = self.client.post(
            reverse("authentik_api:samlprovider-list"),
            {
                "name": generate_id(),
                "authorization_flow": create_test_flow(FlowDesignation.AUTHORIZATION).pk,
                "invalidation_flow": create_test_flow(FlowDesignation.INVALIDATION).pk,
            },
            format="json",
        )
        self.assertEqual(400, response.status_code)
        self.assertIn("acs_url", response.json())

    @apply_blueprint("system/providers-saml.yaml")
    def test_preview(self):
        """Test Preview API Endpoint"""
        provider: SAMLProvider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
        )
        provider.property_mappings.set(SAMLPropertyMapping.objects.all())
        Application.objects.create(name=generate_id(), provider=provider, slug=generate_id())
        response = self.client.get(
            reverse("authentik_api:samlprovider-preview-user", kwargs={"pk": provider.pk})
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())["preview"]["attributes"]
        self.assertEqual(
            [x for x in body if x["Name"] == "http://schemas.goauthentik.io/2021/02/saml/username"][
                0
            ]["Value"],
            [self.user.username],
        )
