"""JWKS tests"""

import base64
import json
from unittest.mock import patch

from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateNumbers
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509 import load_der_x509_certificate
from django.urls.base import reverse
from jwt import PyJWKSet, decode
from jwt.algorithms import RSAAlgorithm

from authentik.core.models import Application
from authentik.core.tests.utils import create_test_cert, create_test_flow
from authentik.crypto.builder import PrivateKeyAlg
from authentik.crypto.models import CertificateKeyPair
from authentik.lib.generators import generate_id
from authentik.lib.jwt_mldsa import key_from_jwk
from authentik.providers.oauth2.models import OAuth2Provider, RedirectURI, RedirectURIMatchingMode
from authentik.providers.oauth2.tests.test_api import TEST_DSA_CERT, TEST_DSA_KEY
from authentik.providers.oauth2.tests.utils import OAuthTestCase

TEST_CORDS_CERT = """
-----BEGIN CERTIFICATE-----
MIIB6jCCAZCgAwIBAgIRAOsdE3N7zETzs+7shTXGj5wwCgYIKoZIzj0EAwIwHjEc
MBoGA1UEAwwTYXV0aGVudGlrIDIwMjIuMTIuMjAeFw0yMzAxMTYyMjU2MjVaFw0y
NDAxMTIyMjU2MjVaMHgxTDBKBgNVBAMMQ0NsbDR2TzFJSGxvdFFhTGwwMHpES2tM
WENYdzRPUFF2eEtZN1NrczAuc2VsZi1zaWduZWQuZ29hdXRoZW50aWsuaW8xEjAQ
BgNVBAoMCWF1dGhlbnRpazEUMBIGA1UECwwLU2VsZi1zaWduZWQwWTATBgcqhkjO
PQIBBggqhkjOPQMBBwNCAAQAwOGam7AKOi5LKmb9lK1rAzA2JTppqrFiIaUdjqmH
ZICJP00Wt0dfqOtEjgMEv1Hhu1DmKZn2ehvpxwPSzBr5o1UwUzBRBgNVHREBAf8E
RzBFgkNCNkw4YlI0UldJRU42NUZLamdUTzV1YmRvNUZWdkpNS2lxdjFZeTRULnNl
bGYtc2lnbmVkLmdvYXV0aGVudGlrLmlvMAoGCCqGSM49BAMCA0gAMEUCIC/JAfnl
uC30ihqepbiMCaTaPMbL8Ka2Lk92IYfMhf46AiEAz9Kmv6HF2D4MK54iwhz2WqvF
8vo+OiGdTQ1Qoj7fgYU=
-----END CERTIFICATE-----
"""
TEST_CORDS_KEY = """
-----BEGIN EC PRIVATE KEY-----
MHcCAQEEIKy6mPLJc5v71InMMvYaxyXI3xXpwQTPLyAYWVFnZHVioAoGCCqGSM49
AwEHoUQDQgAEAMDhmpuwCjouSypm/ZStawMwNiU6aaqxYiGlHY6ph2SAiT9NFrdH
X6jrRI4DBL9R4btQ5imZ9nob6ccD0swa+Q==
-----END EC PRIVATE KEY-----
"""


class TestJWKS(OAuthTestCase):
    """Test JWKS view"""

    def test_rs256(self):
        """Test JWKS request with RS256"""
        provider = OAuth2Provider.objects.create(
            name="test",
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=create_test_cert(),
        )
        app = Application.objects.create(name="test", slug="test", provider=provider)
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        body = json.loads(response.content.decode())
        self.assertEqual(len(body["keys"]), 1)
        PyJWKSet.from_dict(body)
        key = body["keys"][0]
        load_der_x509_certificate(base64.b64decode(key["x5c"][0]), default_backend()).public_key()

    def test_private_key_not_loaded(self):
        """Test keys are published without loading the private keys, whose validation is slow
        for RSA keys"""
        signing_key = create_test_cert()
        encryption_key = create_test_cert()
        provider = OAuth2Provider.objects.create(
            name="test",
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=signing_key,
            encryption_key=encryption_key,
        )
        app = Application.objects.create(name="test", slug="test", provider=provider)
        with patch("authentik.crypto.models._load_private_key", side_effect=AssertionError):
            response = self.client.get(
                reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
            )
        keys = json.loads(response.content.decode())["keys"]
        self.assertEqual([key["alg"] for key in keys], ["RS256", "RSA-OAEP-256"])
        for key, keypair in zip(keys, [signing_key, encryption_key], strict=True):
            self.assertEqual(
                RSAAlgorithm.from_jwk(key).public_numbers(),
                keypair.private_key.public_key().public_numbers(),
            )

    def test_invalid_rsa_key(self):
        """Test an RSA key that fails validation is still published but can't sign"""
        signing_key = create_test_cert()
        numbers = signing_key.private_key.private_numbers()
        # A wrong CRT coefficient fails OpenSSL's RSA key check; the API would reject this key, so
        # store it directly
        invalid = RSAPrivateNumbers(
            numbers.p,
            numbers.q,
            numbers.d,
            numbers.dmp1,
            numbers.dmq1,
            (numbers.iqmp + 1) % numbers.p,
            numbers.public_numbers,
        )
        signing_key.key_data = (
            invalid.private_key(unsafe_skip_rsa_key_validation=True)
            .private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
            .decode()
        )
        signing_key.save()
        signing_key = CertificateKeyPair.objects.get(pk=signing_key.pk)
        self.assertIsNone(signing_key.private_key)
        self.assertEqual(signing_key.public_key.public_numbers(), numbers.public_numbers)

        provider = OAuth2Provider.objects.create(
            name="test",
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=signing_key,
        )
        app = Application.objects.create(name="test", slug="test", provider=provider)
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        [key] = json.loads(response.content.decode())["keys"]
        self.assertEqual(key["alg"], "RS256")
        self.assertEqual(RSAAlgorithm.from_jwk(key).public_numbers(), numbers.public_numbers)

    def test_hs256(self):
        """Test JWKS request with HS256"""
        provider = OAuth2Provider.objects.create(
            name="test",
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
        )
        app = Application.objects.create(name="test", slug="test", provider=provider)
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        self.assertJSONEqual(response.content.decode(), {})

    def test_es256(self):
        """Test JWKS request with ES256"""
        provider = OAuth2Provider.objects.create(
            name="test",
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=create_test_cert(PrivateKeyAlg.ECDSA),
        )
        app = Application.objects.create(name="test", slug="test", provider=provider)
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        body = json.loads(response.content.decode())
        self.assertEqual(len(body["keys"]), 1)
        PyJWKSet.from_dict(body)

    def test_eddsa(self):
        """Test JWKS request with EdDSA, for both Edwards curves"""
        for alg, crv in [(PrivateKeyAlg.ED25519, "Ed25519"), (PrivateKeyAlg.ED448, "Ed448")]:
            with self.subTest(crv):
                slug = generate_id()
                provider = OAuth2Provider.objects.create(
                    name=generate_id(),
                    client_id=generate_id(),
                    authorization_flow=create_test_flow(),
                    redirect_uris=[
                        RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")
                    ],
                    signing_key=create_test_cert(alg),
                )
                app = Application.objects.create(name=slug, slug=slug, provider=provider)
                response = self.client.get(
                    reverse(
                        "authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug}
                    )
                )
                body = json.loads(response.content.decode())
                self.assertEqual(len(body["keys"]), 1)
                key = body["keys"][0]
                self.assertEqual(key["kty"], "OKP")
                self.assertEqual(key["alg"], "EdDSA")
                self.assertEqual(key["crv"], crv)
                # PyJWKSet rejects a JWK that is missing key material, so this asserts the OKP
                # key is actually usable by a relying party rather than merely well-shaped.
                PyJWKSet.from_dict(body)

    def test_eddsa_sign_verify(self):
        """Test a token signed with EdDSA verifies against the published JWKS"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=create_test_cert(PrivateKeyAlg.ED25519),
        )
        slug = generate_id()
        app = Application.objects.create(name=slug, slug=slug, provider=provider)
        token = provider.encode({"sub": "test"})

        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        jwks = PyJWKSet.from_dict(json.loads(response.content.decode()))
        decoded = decode(
            token,
            jwks.keys[0].key,
            algorithms=["EdDSA"],
            options={"verify_aud": False},
        )
        self.assertEqual(decoded["sub"], "test")

    def test_enc(self):
        """Test with JWE"""
        provider = OAuth2Provider.objects.create(
            name="test",
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=create_test_cert(PrivateKeyAlg.ECDSA),
            encryption_key=create_test_cert(PrivateKeyAlg.ECDSA),
        )
        app = Application.objects.create(name="test", slug="test", provider=provider)
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        body = json.loads(response.content.decode())
        self.assertEqual(len(body["keys"]), 2)
        PyJWKSet.from_dict(body)

    def test_ecdsa_coords_mismatched(self):
        """Test JWKS request with ES256"""
        cert = CertificateKeyPair.objects.create(
            name=generate_id(),
            key_data=TEST_CORDS_KEY,
            certificate_data=TEST_CORDS_CERT,
        )
        provider = OAuth2Provider.objects.create(
            name="test",
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=cert,
        )
        app = Application.objects.create(name="test", slug="test", provider=provider)
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        body = json.loads(response.content.decode())
        self.assertEqual(len(body["keys"]), 1)
        PyJWKSet.from_dict(body)

    def test_mldsa(self):
        """Test JWKS request with ML-DSA (RFC 9964 AKP keys), for all parameter sets"""
        for alg, jose_alg in [
            (PrivateKeyAlg.MLDSA44, "ML-DSA-44"),
            (PrivateKeyAlg.MLDSA65, "ML-DSA-65"),
            (PrivateKeyAlg.MLDSA87, "ML-DSA-87"),
        ]:
            with self.subTest(jose_alg):
                slug = generate_id()
                provider = OAuth2Provider.objects.create(
                    name=generate_id(),
                    client_id=generate_id(),
                    authorization_flow=create_test_flow(),
                    redirect_uris=[
                        RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")
                    ],
                    signing_key=create_test_cert(alg),
                )
                app = Application.objects.create(name=slug, slug=slug, provider=provider)
                response = self.client.get(
                    reverse(
                        "authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug}
                    )
                )
                body = json.loads(response.content.decode())
                self.assertEqual(len(body["keys"]), 1)
                key = body["keys"][0]
                self.assertEqual(key["kty"], "AKP")
                self.assertEqual(key["alg"], jose_alg)
                self.assertIn("pub", key)
                self.assertIn("x5c", key)
                # The published key must load into a usable verification key
                public_key, loaded_alg = key_from_jwk(key)
                self.assertEqual(loaded_alg, jose_alg)
                self.assertEqual(
                    public_key.public_bytes_raw(),
                    provider.signing_key.private_key.public_key().public_bytes_raw(),
                )

    def test_mldsa_sign_verify(self):
        """Test a token signed with ML-DSA verifies against the published JWKS"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=create_test_cert(PrivateKeyAlg.MLDSA44),
        )
        slug = generate_id()
        app = Application.objects.create(name=slug, slug=slug, provider=provider)
        token = provider.encode({"sub": "test"})
        self.assertEqual(provider.jwt_key[1], "ML-DSA-44")

        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        public_key, alg = key_from_jwk(json.loads(response.content.decode())["keys"][0])
        decoded = decode(token, public_key, algorithms=[alg], options={"verify_aud": False})
        self.assertEqual(decoded["sub"], "test")

    def test_secondary_signing_key(self):
        """Test JWKS publishes both signing_key and secondary_signing_key for key rotation"""
        old_key = create_test_cert()
        new_key = create_test_cert()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=old_key,
            secondary_signing_key=new_key,
        )
        slug = generate_id()
        app = Application.objects.create(name=slug, slug=slug, provider=provider)
        old_token = provider.encode({"sub": "before-rotation"})

        # Rotate: promote new_key to signing_key and keep old_key as secondary_signing_key
        provider.signing_key = new_key
        provider.secondary_signing_key = old_key
        provider.save()
        provider = OAuth2Provider.objects.get(pk=provider.pk)
        new_token = provider.encode({"sub": "after-rotation"})

        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        body = json.loads(response.content.decode())
        self.assertEqual(len(body["keys"]), 2)
        self.assertEqual([k["kid"] for k in body["keys"]], [new_key.kid, old_key.kid])
        self.assertEqual([k["use"] for k in body["keys"]], ["sig", "sig"])
        jwk_set = PyJWKSet.from_dict(body)
        for token, expected_sub, expected_kid in [
            (new_token, "after-rotation", new_key.kid),
            (old_token, "before-rotation", old_key.kid),
        ]:
            key = jwk_set[expected_kid]
            decoded = decode(token, key.key, algorithms=["RS256"], options={"verify_aud": False})
            self.assertEqual(decoded["sub"], expected_sub)

    def test_secondary_signing_key_deduplicated(self):
        """Test JWKS does not duplicate a key when signing_key and secondary_signing_key match"""
        cert = create_test_cert()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=cert,
            secondary_signing_key=cert,
        )
        slug = generate_id()
        app = Application.objects.create(name=slug, slug=slug, provider=provider)
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        body = json.loads(response.content.decode())
        self.assertEqual(len(body["keys"]), 1)
        self.assertEqual(body["keys"][0]["kid"], cert.kid)

    def test_secondary_signing_key_mixed_algorithms(self):
        """Test JWKS publishes mixed RSA and ML-DSA keys when rotating across algorithms"""
        rsa_key = create_test_cert(PrivateKeyAlg.RSA)
        mldsa_key = create_test_cert(PrivateKeyAlg.MLDSA44)
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=mldsa_key,
            secondary_signing_key=rsa_key,
        )
        slug = generate_id()
        app = Application.objects.create(name=slug, slug=slug, provider=provider)
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        body = json.loads(response.content.decode())
        self.assertEqual(len(body["keys"]), 2)
        self.assertEqual(
            [(k["kty"], k["alg"], k["use"]) for k in body["keys"]],
            [("AKP", "ML-DSA-44", "sig"), ("RSA", "RS256", "sig")],
        )

    def test_secondary_signing_key_skips_unsupported_and_missing_kid(self):
        """Test JWKS skips an unsupported or public-only secondary key without breaking primary"""
        primary_key = create_test_cert(PrivateKeyAlg.RSA)
        dsa_key = CertificateKeyPair.objects.create(
            name=generate_id(),
            certificate_data=TEST_DSA_CERT,
            key_data=TEST_DSA_KEY,
        )
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=primary_key,
            secondary_signing_key=dsa_key,
        )
        slug = generate_id()
        app = Application.objects.create(name=slug, slug=slug, provider=provider)
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content.decode())
        self.assertEqual([k["kid"] for k in body["keys"]], [primary_key.kid])

        # Public-only certificate has no kid and must not publish "kid": null
        public_only = CertificateKeyPair.objects.create(
            name=generate_id(),
            certificate_data=create_test_cert().certificate_data,
            key_data="",
        )
        provider.secondary_signing_key = public_only
        provider.save()
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        self.assertEqual(response.status_code, 200)
        body = json.loads(response.content.decode())
        self.assertEqual([k["kid"] for k in body["keys"]], [primary_key.kid])

        # HS256 provider (no signing_key) must not publish a stray secondary_signing_key
        provider.signing_key = None
        provider.secondary_signing_key = create_test_cert()
        provider.save()
        response = self.client.get(
            reverse("authentik_providers_oauth2:jwks", kwargs={"application_slug": app.slug})
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.content.decode()), {})
