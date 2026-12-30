"""Crypto tests"""

from json import loads
from math import isnan
from os import makedirs
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import skipIf
from unittest.mock import patch

from cryptography.exceptions import InternalError
from cryptography.hazmat.backends.openssl.backend import backend
from cryptography.hazmat.primitives.asymmetric.ec import (
    SECP256K1,
    SECP256R1,
    SECP384R1,
    SECP521R1,
    BrainpoolP256R1,
)
from cryptography.hazmat.primitives.serialization import (
    load_pem_private_key as cryptography_load_pem_private_key,
)
from cryptography.x509 import (
    load_pem_x509_certificate as cryptography_load_pem_x509_certificate,
)
from cryptography.x509.extensions import (
    AuthorityKeyIdentifier,
    BasicConstraints,
    ExtensionNotFound,
    SubjectAlternativeName,
    SubjectKeyIdentifier,
)
from cryptography.x509.general_name import DNSName
from cryptography.x509.verification import PolicyBuilder, Store
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import OperationalError, connection
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils.timezone import now
from prometheus_client import REGISTRY
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase
from watchdog.events import FileModifiedEvent

from authentik.core.api.used_by import DeleteAction
from authentik.core.tests.utils import (
    create_test_admin_user,
    create_test_cert,
    create_test_flow,
    create_test_user,
)
from authentik.crypto.api import CertificateKeyPairRingSerializer, CertificateKeyPairSerializer
from authentik.crypto.builder import CertificateBuilder, PrivateKeyAlg
from authentik.crypto.keyring import candidate_private_key_pems, pick_private_key_pem
from authentik.crypto.models import (
    CertificateKeyPair,
    CertificateKeyPairRing,
    CertificateKeyPairRingBinding,
    KeyPairRef,
    KeyType,
    _load_certificate,
    _load_private_key,
    _load_public_key,
    generate_key_id,
    generate_key_id_legacy,
)
from authentik.crypto.tasks import (
    MANAGED_DISCOVERED,
    CertificateEventHandler,
    certificate_discovery,
)
from authentik.crypto.validators import (
    TLS_KEY_TYPES,
    XML_SIGNING_KEY_TYPES,
    JWTKeyTypeValidator,
    KeyTypeValidator,
)
from authentik.events.logs import capture_logs
from authentik.lib.config import CONFIG
from authentik.lib.generators import generate_id, generate_key
from authentik.providers.oauth2.models import OAuth2Provider, RedirectURI, RedirectURIMatchingMode
from authentik.root.monitoring import monitoring_set
from authentik.tasks.models import Task


class TestCrypto(APITestCase):
    """Test Crypto validation"""

    def test_model_private(self):
        """Test model private key"""
        cert = CertificateKeyPair.objects.create(
            name=generate_id(),
            certificate_data="foo",
            key_data="foo",
        )
        self.assertIsNone(cert.private_key)

    def test_model_certificate_cached_across_instances(self):
        """Test model certificate is cached across model instances"""
        keypair = create_test_cert()
        other_keypair = create_test_cert()
        _load_certificate.cache_clear()
        self.addCleanup(_load_certificate.cache_clear)

        with patch(
            "authentik.crypto.models.load_pem_x509_certificate",
            wraps=cryptography_load_pem_x509_certificate,
        ) as loader:
            first = CertificateKeyPair.objects.get(pk=keypair.pk)
            second = CertificateKeyPair.objects.get(pk=keypair.pk)
            other = CertificateKeyPair.objects.get(pk=other_keypair.pk)

            self.assertIs(first.certificate, second.certificate)
            self.assertEqual(loader.call_count, 1)
            self.assertIsNot(first.certificate, other.certificate)
            self.assertEqual(loader.call_count, 2)

    def test_model_private_key_cached_across_instances(self):
        """Test model private key is cached across model instances"""
        keypair = create_test_cert()
        other_keypair = create_test_cert()
        _load_private_key.cache_clear()
        self.addCleanup(_load_private_key.cache_clear)

        with patch(
            "authentik.crypto.models.load_pem_private_key",
            wraps=cryptography_load_pem_private_key,
        ) as loader:
            first = CertificateKeyPair.objects.get(pk=keypair.pk)
            second = CertificateKeyPair.objects.get(pk=keypair.pk)

            self.assertIs(first.private_key, second.private_key)
            self.assertEqual(loader.call_count, 1)
            self.assertIsNot(first.private_key, other_keypair.private_key)
            self.assertEqual(loader.call_count, 2)

    def test_model_public_key_cached_across_instances(self):
        """Test model public key is cached across model instances and loaded without the RSA key
        check"""
        keypair = create_test_cert()
        _load_public_key.cache_clear()
        self.addCleanup(_load_public_key.cache_clear)

        with patch(
            "authentik.crypto.models.load_pem_private_key",
            wraps=cryptography_load_pem_private_key,
        ) as loader:
            first = CertificateKeyPair.objects.get(pk=keypair.pk)
            second = CertificateKeyPair.objects.get(pk=keypair.pk)

            self.assertIs(first.public_key, second.public_key)
            self.assertEqual(loader.call_count, 1)
            self.assertTrue(loader.call_args.kwargs["unsafe_skip_rsa_key_validation"])

    def test_serializer(self):
        """Test API Validation"""
        keypair = create_test_cert()
        self.assertTrue(
            CertificateKeyPairSerializer(
                instance=keypair,
                data={
                    "name": keypair.name,
                    "certificate_data": keypair.certificate_data,
                    "key_data": keypair.key_data,
                },
            ).is_valid()
        )
        self.assertFalse(
            CertificateKeyPairSerializer(
                instance=keypair,
                data={
                    "name": keypair.name,
                    "certificate_data": "test",
                    "key_data": "test",
                },
            ).is_valid()
        )

    def test_builder(self):
        """Test Builder"""
        name = generate_id()
        builder = CertificateBuilder(name)
        with self.assertRaises(ValueError):
            builder.save()
        builder.build(
            subject_alt_names=[],
            validity_days=3,
        )
        instance = builder.save()
        _now = now()
        self.assertEqual(instance.name, name)
        self.assertEqual((instance.certificate.not_valid_after_utc - _now).days, 2)

    def test_builder_api(self):
        """Test Builder (via API)"""
        self.client.force_login(create_test_admin_user())
        name = generate_id()
        self.client.post(
            reverse("authentik_api:certificatekeypair-generate"),
            data={"common_name": name, "subject_alt_name": "bar,baz", "validity_days": 3},
        )
        key = CertificateKeyPair.objects.filter(name=name).first()
        self.assertIsNotNone(key)
        ext = key.certificate.extensions.get_extension_for_class(SubjectAlternativeName).value
        self.assertIsInstance(ext[0], DNSName)
        self.assertEqual(ext[0].value, "bar")
        self.assertIsInstance(ext[1], DNSName)
        self.assertEqual(ext[1].value, "baz")

    def test_builder_api_duplicate(self):
        """Test Builder (via API)"""
        cert = create_test_cert()
        self.client.force_login(create_test_admin_user())
        res = self.client.post(
            reverse("authentik_api:certificatekeypair-generate"),
            data={"common_name": cert.name, "subject_alt_name": "bar,baz", "validity_days": 3},
        )
        self.assertEqual(res.status_code, 400)
        self.assertJSONEqual(res.content, {"common_name": ["This field must be unique."]})

    def test_builder_api_empty_san(self):
        """Test Builder (via API)"""
        self.client.force_login(create_test_admin_user())
        name = generate_id()
        self.client.post(
            reverse("authentik_api:certificatekeypair-generate"),
            data={"common_name": name, "subject_alt_name": "", "validity_days": 3},
        )
        key = CertificateKeyPair.objects.filter(name=name).first()
        self.assertIsNotNone(key)
        with self.assertRaises(ExtensionNotFound):
            key.certificate.extensions.get_extension_for_class(SubjectAlternativeName)

    def test_builder_api_empty_san_multiple(self):
        """Test Builder (via API)"""
        self.client.force_login(create_test_admin_user())
        name = generate_id()
        self.client.post(
            reverse("authentik_api:certificatekeypair-generate"),
            data={"common_name": name, "subject_alt_name": ", ", "validity_days": 3},
        )
        key = CertificateKeyPair.objects.filter(name=name).first()
        self.assertIsNotNone(key)
        with self.assertRaises(ExtensionNotFound):
            key.certificate.extensions.get_extension_for_class(SubjectAlternativeName)

    def test_builder_api_invalid(self):
        """Test Builder (via API) (invalid)"""
        self.client.force_login(create_test_admin_user())
        response = self.client.post(
            reverse("authentik_api:certificatekeypair-generate"),
            data={},
        )
        self.assertEqual(response.status_code, 400)

    def test_builder_self_issued(self):
        """Generated certificates are issued by themselves and are not CAs, so clients can
        trust them directly"""
        for alg in PrivateKeyAlg:
            with self.subTest(alg=alg):
                builder = CertificateBuilder(generate_id())
                builder.alg = alg
                builder.build(subject_alt_names=["self-signed.example"], validity_days=3)
                cert = builder.save().certificate
                self.assertEqual(cert.issuer, cert.subject)
                cert.verify_directly_issued_by(cert)
                self.assertFalse(cert.extensions.get_extension_for_class(BasicConstraints).value.ca)
                self.assertEqual(
                    cert.extensions.get_extension_for_class(
                        AuthorityKeyIdentifier
                    ).value.key_identifier,
                    cert.extensions.get_extension_for_class(SubjectKeyIdentifier).value.digest,
                )
                PolicyBuilder().store(Store([cert])).time(now()).build_server_verifier(
                    DNSName("self-signed.example")
                ).verify(cert, [])

    def test_builder_mldsa(self):
        """Test Builder with the ML-DSA (FIPS 204) parameter sets"""
        for alg, key_type in (
            (PrivateKeyAlg.MLDSA44, KeyType.MLDSA44),
            (PrivateKeyAlg.MLDSA65, KeyType.MLDSA65),
            (PrivateKeyAlg.MLDSA87, KeyType.MLDSA87),
        ):
            with self.subTest(alg=alg):
                builder = CertificateBuilder(generate_id())
                builder.alg = alg
                builder.build(subject_alt_names=["pq.example"], validity_days=3)
                instance = builder.save()
                # ML-DSA certificates are self-signed with the ML-DSA scheme itself
                self.assertEqual(instance.certificate.signature_algorithm_oid._name, key_type.label)
                # The key type is detected from the certificate, which gates where it can be used
                self.assertEqual(instance.key_type, key_type)
                # The PKCS#8 private key round-trips through the model
                self.assertIsNotNone(instance.private_key)
                self.assertEqual(
                    instance.private_key.public_key().public_bytes_raw(),
                    instance.certificate.public_key().public_bytes_raw(),
                )

    def test_builder_api_mldsa(self):
        """Test Builder (via API) with ML-DSA"""
        self.client.force_login(create_test_admin_user())
        name = generate_id()
        response = self.client.post(
            reverse("authentik_api:certificatekeypair-generate"),
            data={"common_name": name, "validity_days": 3, "alg": PrivateKeyAlg.MLDSA65},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(loads(response.content)["key_type"], KeyType.MLDSA65)

    def test_import_key_unavailable(self):
        """Importing a key whose algorithm OpenSSL cannot load is a validation error, not a
        server error"""
        self.client.force_login(create_test_admin_user())
        cert = create_test_cert()
        with patch(
            "authentik.crypto.api.load_pem_private_key",
            side_effect=InternalError("Unknown OpenSSL error.", []),
        ):
            response = self.client.post(
                reverse("authentik_api:certificatekeypair-list"),
                data={
                    "name": generate_id(),
                    "certificate_data": cert.certificate_data,
                    "key_data": cert.key_data,
                },
            )
        self.assertEqual(response.status_code, 400)
        self.assertIn("key_data", loads(response.content))

    def test_mldsa_key_type_validation(self):
        """ML-DSA keypairs are accepted for TLS, and rejected where nothing can sign with them"""
        builder = CertificateBuilder(generate_id())
        builder.alg = PrivateKeyAlg.MLDSA65
        builder.build(validity_days=3)
        keypair = builder.save()
        KeyTypeValidator(*TLS_KEY_TYPES)(keypair)
        with self.assertRaises(ValidationError):
            KeyTypeValidator(*XML_SIGNING_KEY_TYPES)(keypair)

    @skipIf(
        backend._fips_enabled,
        "FIPS mode can't create certificates on non-NIST curves",
    )
    def test_jwt_ec_curve_validation(self):
        """JOSE defines ECDSA algorithms only for the NIST P-256, P-384 and P-521 curves
        (RFC 7518 section 3.4). A signing key on any other curve must be a validation error
        at configuration time, rather than a server error when a token is signed"""
        validator = JWTKeyTypeValidator()
        for curve in (SECP256R1(), SECP384R1(), SECP521R1()):
            with self.subTest(curve):
                validator(create_test_cert(PrivateKeyAlg.ECDSA, curve))
        for curve in (SECP256K1(), BrainpoolP256R1()):
            with self.subTest(curve):
                with self.assertRaises(ValidationError) as cm:
                    validator(create_test_cert(PrivateKeyAlg.ECDSA, curve))
                self.assertIn("curve", str(cm.exception).lower())
        # The curve bound is JOSE-specific: TLS certificates are not restricted this way
        KeyTypeValidator(*TLS_KEY_TYPES)(create_test_cert(PrivateKeyAlg.ECDSA, SECP256K1()))

    def test_list(self):
        """Test API List"""
        cert = create_test_cert()
        self.client.force_login(create_test_admin_user())
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-list",
            ),
            data={"name": cert.name},
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())
        api_cert = [x for x in body["results"] if x["name"] == cert.name][0]
        self.assertEqual(api_cert["fingerprint_sha1"], cert.fingerprint_sha1)
        self.assertEqual(api_cert["fingerprint_sha256"], cert.fingerprint_sha256)

    def test_list_has_key_false(self):
        """Test API List with has_key set to false"""
        cert = create_test_cert()
        cert.key_data = ""
        cert.save()
        self.client.force_login(create_test_admin_user())
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-list",
            ),
            data={"name": cert.name, "has_key": False},
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())
        api_cert = [x for x in body["results"] if x["name"] == cert.name][0]
        self.assertEqual(api_cert["fingerprint_sha1"], cert.fingerprint_sha1)
        self.assertEqual(api_cert["fingerprint_sha256"], cert.fingerprint_sha256)

    def test_list_always_includes_details(self):
        """Test API List always includes certificate details"""
        cert = create_test_cert()
        self.client.force_login(create_test_admin_user())
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-list",
            ),
            data={"name": cert.name},
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())
        api_cert = [x for x in body["results"] if x["name"] == cert.name][0]
        # All details should now always be included
        self.assertEqual(api_cert["fingerprint_sha1"], cert.fingerprint_sha1)
        self.assertEqual(api_cert["fingerprint_sha256"], cert.fingerprint_sha256)
        self.assertIsNotNone(api_cert["cert_expiry"])
        self.assertIsNotNone(api_cert["cert_subject"])

    def test_certificate_download(self):
        """Test certificate export (download)"""
        keypair = create_test_cert()
        user = create_test_user()
        user.assign_perms_to_managed_role("authentik_crypto.view_certificatekeypair", keypair)
        user.assign_perms_to_managed_role(
            "authentik_crypto.view_certificatekeypair_certificate", keypair
        )
        self.client.force_login(user)
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-view-certificate",
                kwargs={"pk": keypair.pk},
            )
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-view-certificate",
                kwargs={"pk": keypair.pk},
            ),
            data={"download": True},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Content-Disposition", response)

    def test_private_key_download(self):
        """Test private_key export (download)"""
        keypair = create_test_cert()
        user = create_test_user()
        user.assign_perms_to_managed_role("authentik_crypto.view_certificatekeypair", keypair)
        user.assign_perms_to_managed_role("authentik_crypto.view_certificatekeypair_key", keypair)
        self.client.force_login(user)
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-view-private-key",
                kwargs={"pk": keypair.pk},
            )
        )
        self.assertEqual(response.status_code, 200)
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-view-private-key",
                kwargs={"pk": keypair.pk},
            ),
            data={"download": True},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Content-Disposition", response)

    def test_certificate_download_denied(self):
        """Test certificate export (download)"""
        self.client.force_login(create_test_user())
        keypair = create_test_cert()
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-view-certificate",
                kwargs={"pk": keypair.pk},
            )
        )
        self.assertEqual(403, response.status_code)
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-view-certificate",
                kwargs={"pk": keypair.pk},
            ),
            data={"download": True},
        )
        self.assertEqual(403, response.status_code)

    def test_private_key_download_denied(self):
        """Test private_key export (download)"""
        self.client.force_login(create_test_user())
        keypair = create_test_cert()
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-view-private-key",
                kwargs={"pk": keypair.pk},
            )
        )
        self.assertEqual(403, response.status_code)
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-view-private-key",
                kwargs={"pk": keypair.pk},
            ),
            data={"download": True},
        )
        self.assertEqual(403, response.status_code)

    def test_used_by(self):
        """Test used_by endpoint"""
        self.client.force_login(create_test_admin_user())
        keypair = create_test_cert()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            client_secret=generate_key(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            signing_key=keypair,
        )
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-used-by",
                kwargs={"pk": keypair.pk},
            )
        )
        self.assertEqual(response.status_code, 200)
        self.assertJSONEqual(
            response.content.decode(),
            [
                {
                    "app": "authentik_providers_oauth2",
                    "model_name": "oauth2provider",
                    "pk": str(provider.pk),
                    "name": str(provider),
                    "action": DeleteAction.SET_NULL.value,
                }
            ],
        )

    def test_used_by_denied(self):
        """Test used_by endpoint"""
        self.client.logout()
        keypair = create_test_cert()
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            client_secret=generate_key(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            signing_key=keypair,
        )
        response = self.client.get(
            reverse(
                "authentik_api:certificatekeypair-used-by",
                kwargs={"pk": keypair.pk},
            )
        )
        self.assertEqual(403, response.status_code)

    def test_discovery(self):
        """Test certificate discovery"""
        # This test generates 2 separate cert/key combinations
        # and verifies they both import properly
        name = generate_id()
        builder = CertificateBuilder(name)
        with self.assertRaises(ValueError):
            builder.save()
        builder.build(
            subject_alt_names=[],
            validity_days=3,
        )

        name2 = generate_id()
        builder2 = CertificateBuilder(name2)
        with self.assertRaises(ValueError):
            builder2.save()
        builder2.build(
            subject_alt_names=[],
            validity_days=3,
        )

        name3 = generate_id()
        builder3 = CertificateBuilder(name3)
        with self.assertRaises(ValueError):
            builder3.save()
        builder3.build(
            subject_alt_names=[],
            validity_days=3,
        )

        with TemporaryDirectory() as temp_dir:
            with open(f"{temp_dir}/foo.pem", "w+", encoding="utf-8") as _cert:
                _cert.write(builder.certificate)
            with open(f"{temp_dir}/foo.key", "w+", encoding="utf-8") as _key:
                _key.write(builder.private_key)
            makedirs(f"{temp_dir}/foo.bar", exist_ok=True)
            with open(f"{temp_dir}/foo.bar/fullchain.pem", "w+", encoding="utf-8") as _cert:
                _cert.write(builder2.certificate)
            with open(f"{temp_dir}/foo.bar/privkey.pem", "w+", encoding="utf-8") as _key:
                _key.write(builder2.private_key)
            with open(f"{temp_dir}/tls-combined.pem", "w+", encoding="utf-8") as _cert:
                _cert.write(builder3.certificate)
            with CONFIG.patch("cert_discovery_dir", temp_dir):
                certificate_discovery.send()
        keypair: CertificateKeyPair = CertificateKeyPair.objects.filter(
            managed=MANAGED_DISCOVERED % "foo"
        ).first()
        self.assertIsNotNone(keypair)
        self.assertIsNotNone(keypair.certificate)
        self.assertIsNotNone(keypair.private_key)
        self.assertTrue(
            CertificateKeyPair.objects.filter(managed=MANAGED_DISCOVERED % "foo.bar").exists()
        )
        self.assertFalse(
            CertificateKeyPair.objects.filter(managed=MANAGED_DISCOVERED % "tls-combined").exists()
        )

    def test_discovery_updating_same_private_key(self):
        """Test certificate discovery updating certs with matching private keys"""
        name = generate_id()
        builder = CertificateBuilder(name)
        builder.build(
            subject_alt_names=[],
            validity_days=3,
        )

        with TemporaryDirectory() as temp_dir:
            # First discovery: write cert as "original"
            with open(f"{temp_dir}/original.pem", "w+", encoding="utf-8") as _cert:
                _cert.write(builder.certificate)
            with open(f"{temp_dir}/original.key", "w+", encoding="utf-8") as _key:
                _key.write(builder.private_key)

            with CONFIG.patch("cert_discovery_dir", temp_dir):
                certificate_discovery.send()

            # Verify "original" cert was created
            original = CertificateKeyPair.objects.filter(
                managed=MANAGED_DISCOVERED % "original"
            ).first()
            self.assertIsNotNone(original)
            self.assertEqual(original.name, "original")
            self.assertIsNotNone(original.private_key)

            # Second discovery: write same cert/key as "renamed"
            Path(f"{temp_dir}/original.pem").unlink()
            Path(f"{temp_dir}/original.key").unlink()

            with open(f"{temp_dir}/renamed.pem", "w+", encoding="utf-8") as _cert:
                _cert.write(builder.certificate)
            with open(f"{temp_dir}/renamed.key", "w+", encoding="utf-8") as _key:
                _key.write(builder.private_key)

            with CONFIG.patch("cert_discovery_dir", temp_dir):
                certificate_discovery.send()

            # Verify the cert was updated
            renamed = CertificateKeyPair.objects.filter(
                managed=MANAGED_DISCOVERED % "renamed"
            ).first()
            self.assertIsNotNone(renamed, "Renamed certificate should exist")
            self.assertEqual(renamed.name, "renamed")
            self.assertEqual(renamed.pk, original.pk, "Should be same database object")

            # Verify no new cert was created
            final_count = CertificateKeyPair.objects.filter(
                managed__startswith="goauthentik.io/crypto/discovered/"
            ).count()
            self.assertEqual(
                1, final_count, "Should not create duplicate cert for same private key"
            )

    def test_metadata_extraction_with_cert_and_key(self):
        """Test that metadata is extracted when creating keypair with certificate and key"""
        cert = create_test_cert()

        # Verify all metadata fields are populated
        self.assertIsNotNone(cert.key_type)
        self.assertIsNotNone(cert.cert_expiry)
        self.assertIsNotNone(cert.cert_subject)
        self.assertIsNotNone(cert.fingerprint_sha256)
        self.assertIsNotNone(cert.fingerprint_sha1)

        # Verify kid is generated using SHA512 for new records
        self.assertIsNotNone(cert.kid)
        self.assertEqual(cert.kid, generate_key_id(cert.key_data))

    def test_metadata_extraction_without_key(self):
        """Test that metadata is extracted when creating keypair without private key"""
        builder = CertificateBuilder(generate_id())
        builder.build(subject_alt_names=[], validity_days=3)

        # Create keypair with only certificate, no key
        cert = CertificateKeyPair.objects.create(
            name=generate_id(),
            certificate_data=builder.certificate,
            key_data="",
        )

        # Verify certificate metadata fields are populated
        self.assertIsNotNone(cert.key_type)
        self.assertIsNotNone(cert.cert_expiry)
        self.assertIsNotNone(cert.cert_subject)
        self.assertIsNotNone(cert.fingerprint_sha256)
        self.assertIsNotNone(cert.fingerprint_sha1)

        # Verify kid is empty when no key_data
        self.assertEqual(cert.kid, None)

    def test_metadata_extraction_invalid_cert(self):
        """Test that invalid certificate data doesn't crash, just skips metadata"""
        cert = CertificateKeyPair.objects.create(
            name=generate_id(),
            certificate_data="invalid certificate data",
            key_data="",
        )

        # Verify metadata fields are None for invalid cert
        self.assertIsNone(cert.key_type)
        self.assertIsNone(cert.cert_expiry)
        self.assertIsNone(cert.cert_subject)
        self.assertIsNone(cert.fingerprint_sha256)
        self.assertIsNone(cert.fingerprint_sha1)
        self.assertIsNone(cert.kid)

    def test_kid_legacy_preservation(self):
        """Test that legacy MD5 kid is preserved when key_data hasn't changed"""
        cert = create_test_cert()

        # Simulate a legacy MD5 kid (as if backfilled from old system)
        legacy_kid = generate_key_id_legacy(cert.key_data)
        CertificateKeyPair.objects.filter(pk=cert.pk).update(kid=legacy_kid)
        cert.refresh_from_db()
        self.assertEqual(cert.kid, legacy_kid)

        # Save the cert again (e.g., name change) - kid should be preserved
        cert.name = generate_id()
        cert.save()
        cert.refresh_from_db()

        self.assertEqual(cert.kid, legacy_kid)

    def test_kid_regenerated_on_key_change(self):
        """Test that kid is regenerated when key_data changes"""
        cert = create_test_cert()
        original_kid = cert.kid

        # Generate a new key and update the keypair
        builder = CertificateBuilder(generate_id())
        builder.build(subject_alt_names=[], validity_days=3)

        cert.key_data = builder.private_key
        cert.certificate_data = builder.certificate
        cert.save()
        cert.refresh_from_db()

        # Kid should be regenerated for the new key
        self.assertNotEqual(cert.kid, original_kid)
        self.assertEqual(cert.kid, generate_key_id(cert.key_data))

    def test_kid_regenerated_on_key_change_from_legacy(self):
        """Test that kid is regenerated from legacy MD5 when key_data changes"""
        cert = create_test_cert()

        # Simulate a legacy MD5 kid
        legacy_kid = generate_key_id_legacy(cert.key_data)
        CertificateKeyPair.objects.filter(pk=cert.pk).update(kid=legacy_kid)
        cert.refresh_from_db()
        self.assertEqual(cert.kid, legacy_kid)

        # Generate a new key and update the keypair
        builder = CertificateBuilder(generate_id())
        builder.build(subject_alt_names=[], validity_days=3)

        cert.key_data = builder.private_key
        cert.certificate_data = builder.certificate
        cert.save()
        cert.refresh_from_db()

        # Kid should now be SHA512 for the new key
        self.assertNotEqual(cert.kid, legacy_kid)
        self.assertEqual(cert.kid, generate_key_id(cert.key_data))

    def test_keypair_ring_set_bindings_replace(self):
        """Test set-bindings replaces ring membership in order."""
        self.client.force_login(create_test_admin_user())

        kp1 = create_test_cert()
        kp2 = create_test_cert()
        kp3 = create_test_cert()

        ring = CertificateKeyPairRing.objects.create(name=generate_id())
        CertificateKeyPairRingBinding.objects.create(ring=ring, keypair=kp1, order=0)

        response = self.client.put(
            reverse(
                "authentik_api:certificatekeypairring-set-bindings",
                kwargs={"ring_uuid": ring.ring_uuid},
            ),
            data={
                "bindings": [
                    {"keypair": str(kp2.pk), "order": 0},
                    {"keypair": str(kp3.pk), "order": 1},
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        ring.refresh_from_db()
        bindings = list(
            ring.bindings.select_related("keypair").order_by("order", "keypair__kp_uuid")
        )

        self.assertEqual(len(bindings), 2)
        self.assertEqual(bindings[0].keypair.pk, kp2.pk)
        self.assertEqual(bindings[0].order, 0)
        self.assertEqual(bindings[1].keypair.pk, kp3.pk)
        self.assertEqual(bindings[1].order, 1)

        body = response.json()
        self.assertEqual(body["ring_uuid"], str(ring.ring_uuid))
        self.assertEqual(len(body["bindings"]), 2)
        self.assertEqual(body["bindings"][0]["keypair"], str(kp2.pk))
        self.assertEqual(body["bindings"][0]["order"], 0)
        self.assertEqual(body["bindings"][1]["keypair"], str(kp3.pk))
        self.assertEqual(body["bindings"][1]["order"], 1)

    def test_keypair_ring_set_bindings_empty_clears(self):
        """Test set-bindings with an empty list clears all bindings."""
        self.client.force_login(create_test_admin_user())

        kp1 = create_test_cert()
        kp2 = create_test_cert()

        ring = CertificateKeyPairRing.objects.create(name=generate_id())
        CertificateKeyPairRingBinding.objects.create(ring=ring, keypair=kp1, order=0)
        CertificateKeyPairRingBinding.objects.create(ring=ring, keypair=kp2, order=1)

        response = self.client.put(
            reverse(
                "authentik_api:certificatekeypairring-set-bindings",
                kwargs={"ring_uuid": ring.ring_uuid},
            ),
            data={"bindings": []},
            format="json",
        )
        self.assertEqual(response.status_code, 200)

        ring.refresh_from_db()
        self.assertEqual(ring.bindings.count(), 0)
        self.assertEqual(response.json()["bindings"], [])

    def test_keypair_ring_set_bindings_duplicate_order(self):
        """Test set-bindings rejects duplicate order values."""
        self.client.force_login(create_test_admin_user())

        kp1 = create_test_cert()
        kp2 = create_test_cert()
        ring = CertificateKeyPairRing.objects.create(name=generate_id())

        response = self.client.put(
            reverse(
                "authentik_api:certificatekeypairring-set-bindings",
                kwargs={"ring_uuid": ring.ring_uuid},
            ),
            data={
                "bindings": [
                    {"keypair": str(kp1.pk), "order": 0},
                    {"keypair": str(kp2.pk), "order": 0},
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("bindings", response.json())
        self.assertIn("Duplicate order=0.", str(response.json()["bindings"]))

    def test_keypair_ring_set_bindings_duplicate_keypair(self):
        """Test set-bindings rejects duplicate keypair entries."""
        self.client.force_login(create_test_admin_user())

        kp1 = create_test_cert()
        ring = CertificateKeyPairRing.objects.create(name=generate_id())

        response = self.client.put(
            reverse(
                "authentik_api:certificatekeypairring-set-bindings",
                kwargs={"ring_uuid": ring.ring_uuid},
            ),
            data={
                "bindings": [
                    {"keypair": str(kp1.pk), "order": 0},
                    {"keypair": str(kp1.pk), "order": 1},
                ]
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("bindings", response.json())
        self.assertIn("Duplicate keypair in bindings.", str(response.json()["bindings"]))


class TestCryptoMetrics(APITestCase):
    """Certificate expiry metric tests"""

    METRIC = "authentik_crypto_certificate_expiry_timestamp_seconds"

    def test_expiry_exported(self):
        """Each pair's certificate expiry is exported as a timestamp"""
        kp = create_test_cert()
        monitoring_set.send_robust(self)
        self.assertEqual(
            REGISTRY.get_sample_value(self.METRIC, {"name": kp.name, "kp_uuid": str(kp.kp_uuid)}),
            kp.cert_expiry.timestamp(),
        )

    def test_deleted_pair_nan(self):
        """A deleted pair is reported as NaN instead of its old expiry"""
        kp = create_test_cert()
        labels = {"name": kp.name, "kp_uuid": str(kp.kp_uuid)}
        monitoring_set.send_robust(self)
        kp.delete()
        monitoring_set.send_robust(self)
        self.assertTrue(isnan(REGISTRY.get_sample_value(self.METRIC, labels)))


def certificate_pem() -> str:
    """A new self-signed certificate, without a keypair in the database"""
    builder = CertificateBuilder(generate_id())
    builder.build(subject_alt_names=[], validity_days=3)
    return builder.certificate


class TestCertificateKeyPairRing(TestCase):
    """Certificate-Key Pair Ring membership tests"""

    def setUp(self) -> None:
        self.ring = CertificateKeyPairRing.objects.create(name=generate_id())

    def keypairs(self) -> list[CertificateKeyPair]:
        return [binding.keypair for binding in self.ring.ordered_bindings()]

    def test_serializer(self):
        """Test the ring is serialized with its own serializer, e.g. for blueprint exports"""
        self.assertEqual(self.ring.serializer, CertificateKeyPairRingSerializer)

    def test_sync_membership(self):
        """Test known certificates reuse their keypair and unknown ones are imported, in order"""
        existing = create_test_cert()
        new = certificate_pem()

        self.ring.sync_membership([(1, new), (0, existing.certificate_data)])

        first, second = self.keypairs()
        self.assertEqual(first, existing)
        self.assertEqual(second.certificate_data.strip(), new.strip())
        self.assertEqual(second.key_data, "")
        self.assertTrue(second.name.startswith(f"Imported {second.fingerprint_sha256} "))

    def test_sync_membership_key_name_prefix(self):
        """Test imported keys are named after their owner when a prefix is given"""
        new = certificate_pem()

        self.ring.sync_membership(
            [(0, new)], key_name_prefix="Provider demo - SAML Verification Key"
        )

        (kp,) = self.keypairs()
        self.assertEqual(kp.name, f"Provider demo - SAML Verification Key {kp.fingerprint_sha256}")

    def test_sync_membership_invalid(self):
        """Test invalid memberships are rejected and leave the ring unchanged"""
        current = create_test_cert()
        self.ring.sync_bindings([KeyPairRef(keypair=current, order=0)])
        pem = certificate_pem()
        cases = {
            "negative order": [(-1, pem)],
            "duplicate order": [(0, pem), (0, certificate_pem())],
            "empty certificate": [(0, "")],
            "invalid certificate": [(0, "not a certificate")],
            "duplicate certificate": [(0, pem), (1, pem)],
        }
        for case, items in cases.items():
            with self.subTest(case):
                with self.assertRaises(DjangoValidationError):
                    self.ring.sync_membership(items)
                self.assertEqual(self.keypairs(), [current])

    def test_sync_bindings_invalid(self):
        """Test invalid bindings are rejected and leave the ring unchanged"""
        first, second = create_test_cert(), create_test_cert()
        self.ring.sync_bindings([KeyPairRef(keypair=first, order=0)])
        cases = {
            "negative order": [KeyPairRef(keypair=second, order=-1)],
            "duplicate order": [
                KeyPairRef(keypair=first, order=0),
                KeyPairRef(keypair=second, order=0),
            ],
            "duplicate keypair": [
                KeyPairRef(keypair=second, order=0),
                KeyPairRef(keypair=second, order=1),
            ],
        }
        for case, items in cases.items():
            with self.subTest(case):
                with self.assertRaises(DjangoValidationError):
                    self.ring.sync_bindings(items)
                self.assertEqual(self.keypairs(), [first])

    def test_sync_bindings_unchanged(self):
        """Test syncing the same bindings again keeps the existing rows"""
        keypair = create_test_cert()
        self.ring.sync_bindings([KeyPairRef(keypair=keypair, order=0)])
        binding = self.ring.bindings.get()

        self.ring.sync_bindings([KeyPairRef(keypair=keypair, order=0)])

        self.assertEqual(self.ring.bindings.get().pk, binding.pk)

    def test_private_key_skips_certificate_only(self):
        """Test keypairs without a private key are skipped when signing or decrypting"""
        certificate_only = CertificateKeyPair.objects.create(
            name=generate_id(), certificate_data=certificate_pem(), key_data=""
        )
        with_key = create_test_cert()
        self.ring.sync_bindings(
            [
                KeyPairRef(keypair=certificate_only, order=0),
                KeyPairRef(keypair=with_key, order=1),
            ]
        )
        expected = (with_key.key_data.strip(), with_key.certificate_data.strip())

        self.assertEqual(pick_private_key_pem(ring=self.ring), expected)
        self.assertEqual(candidate_private_key_pems(ring=self.ring), [expected])


class TestCertificateWatcher(TransactionTestCase):
    """Test certificate file watcher"""

    def test_watcher_database_error(self):
        """Test the file watcher drops its connection after a database error"""
        handler = CertificateEventHandler()
        event = FileModifiedEvent("/certs/watcher/tls.crt")
        with (
            patch.object(Task.objects, "filter", side_effect=OperationalError("boom")),
            capture_logs() as logs,
        ):
            handler.on_modified(event)
        self.assertTrue(any("Failed to process file event" in log.event for log in logs))
        self.assertIsNone(connection.connection)
