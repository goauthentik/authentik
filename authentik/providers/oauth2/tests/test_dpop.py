"""Test DPoP validation utilities"""

import base64
import hashlib
import json
import time
from unittest import skipIf
from unittest.mock import patch

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.backends.openssl.backend import backend
from cryptography.hazmat.primitives.asymmetric.ec import (
    SECP256K1,
    SECP256R1,
    EllipticCurvePrivateKey,
    generate_private_key,
)
from cryptography.hazmat.primitives.asymmetric.mldsa import MLDSA44PrivateKey, MLDSA65PrivateKey
from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key as generate_rsa_key
from django.core.cache import cache
from django.test import TestCase
from jwt import encode as jwt_encode
lazy from cryptography.hazmat.primitives import hashes
lazy from cryptography.hazmat.primitives.asymmetric import ec, padding

from authentik.providers.oauth2.dpop import DPoPError, DPoPValidator, jwk_thumbprint
from authentik.providers.oauth2.utils import pkce_s256_challenge


class DPoPProofBuilder:
    """Helper to build DPoP proof JWTs for testing"""

    def __init__(self, private_key: EllipticCurvePrivateKey | None = None):
        if private_key is None:
            private_key = generate_private_key(SECP256R1())
        self.private_key = private_key
        self.public_key = private_key.public_key()
        nums = self.public_key.public_numbers()
        self.x = base64.urlsafe_b64encode(nums.x.to_bytes(32, "big")).rstrip(b"=").decode()
        self.y = base64.urlsafe_b64encode(nums.y.to_bytes(32, "big")).rstrip(b"=").decode()
        self.jwk = {"kty": "EC", "crv": "P-256", "x": self.x, "y": self.y}

    def build(  # noqa: PLR0913, PLR0917
        self,
        htm: str = "POST",
        htu: str = "https://server.example.com/token",
        c_s256: str | None = None,
        iat: int | None = None,
        jti: str = "test-jti-001",
        alg: str = "ES256",
        typ: str = "dpop+jwt",
        include_private: bool = False,
    ) -> str:
        headers = {"typ": typ, "jwk": self.jwk.copy(), "alg": alg}
        if include_private:
            # Add a fake private key component to test rejection
            headers["jwk"]["d"] = "fake-private-key"

        payload = {
            "htm": htm,
            "htu": htu,
            "iat": iat if iat is not None else int(time.time()),
            "jti": jti,
        }
        if c_s256 is not None:
            payload["c_s256"] = c_s256

        return jwt_encode(payload, self.private_key, algorithm=alg, headers=headers)

    def make_header(self, htu: str, c_s256: str | None = None) -> str:
        """Build a DPoP proof header for the given token endpoint"""
        return self.build(htm="POST", htu=htu, c_s256=c_s256)

    @property
    def jkt(self) -> str:
        return jwk_thumbprint(self.jwk)


def _craft_jwt(payload: dict, private_key, algorithm: str, headers: dict) -> str:
    """Craft a JWT manually, bypassing PyJWT's algorithm validation.

    This allows creating JWTs where the header claims a different algorithm
    than what was used to sign, for testing rejection of such proofs.
    """
    header_bytes = json.dumps(headers, separators=(",", ":")).encode()
    payload_bytes = json.dumps(payload, separators=(",", ":")).encode()
    segments = [
        base64.urlsafe_b64encode(header_bytes).rstrip(b"="),
        base64.urlsafe_b64encode(payload_bytes).rstrip(b"="),
    ]
    signing_input = b".".join(segments)

    if algorithm == "ES256":
        signature = private_key.sign(signing_input, ec.ECDSA(hashes.SHA256()))
    elif algorithm == "ES384":
        signature = private_key.sign(signing_input, ec.ECDSA(hashes.SHA384()))
    elif algorithm == "ES512":
        signature = private_key.sign(signing_input, ec.ECDSA(hashes.SHA512()))
    elif algorithm in ("RS256", "PS256"):
        signature = private_key.sign(
            signing_input,
            (
                padding.PSS(mgf=padding.MGF1(hashes.SHA256()), salt_length=padding.PSS.MAX_LENGTH)
                if algorithm.startswith("PS")
                else padding.PKCS1v15()
            ),
            hashes.SHA256(),
        )
    else:
        raise ValueError(f"Unsupported test algorithm: {algorithm}")

    segments.append(base64.urlsafe_b64encode(signature).rstrip(b"="))
    return b".".join(segments).decode()


def _b64_uint(value: int) -> str:
    """Encode an unsigned integer as a base64url string (no padding)."""
    length = (value.bit_length() + 7) // 8
    return base64.urlsafe_b64encode(value.to_bytes(length, "big")).rstrip(b"=").decode()


class RSAProofBuilder:
    """Helper to build RSA-signed DPoP proof JWTs for testing"""

    def __init__(self, key_size: int = 2048):
        self.private_key = generate_rsa_key(public_exponent=65537, key_size=key_size)
        nums = self.private_key.public_key().public_numbers()
        self.jwk = {"kty": "RSA", "n": _b64_uint(nums.n), "e": _b64_uint(nums.e)}

    def build(
        self,
        htm: str = "POST",
        htu: str = "https://server.example.com/token",
        c_s256: str | None = None,
        iat: int | None = None,
        jti: str = "rsa-jti-001",
        alg: str = "RS256",
    ) -> str:
        headers = {"typ": "dpop+jwt", "jwk": self.jwk.copy(), "alg": alg}
        payload = {
            "htm": htm,
            "htu": htu,
            "iat": iat if iat is not None else int(time.time()),
            "jti": jti,
        }
        if c_s256 is not None:
            payload["c_s256"] = c_s256
        return jwt_encode(payload, self.private_key, algorithm=alg, headers=headers)

    @property
    def jkt(self) -> str:
        return jwk_thumbprint(self.jwk)


class MLDSAProofBuilder:
    """Helper to build ML-DSA-signed DPoP proof JWTs (RFC 9964 AKP key) for testing"""

    def __init__(self, alg: str = "ML-DSA-44"):
        self.alg = alg
        self.private_key = {"ML-DSA-44": MLDSA44PrivateKey, "ML-DSA-65": MLDSA65PrivateKey}[
            alg
        ].generate()
        pub = self.private_key.public_key().public_bytes_raw()
        self.jwk = {
            "kty": "AKP",
            "alg": alg,
            "pub": base64.urlsafe_b64encode(pub).rstrip(b"=").decode(),
        }

    def build(
        self,
        htm: str = "POST",
        htu: str = "https://server.example.com/token",
        iat: int | None = None,
        jti: str = "mldsa-jti-001",
        jwk: dict | None = None,
    ) -> str:
        headers = {
            "typ": "dpop+jwt",
            "jwk": (jwk if jwk is not None else self.jwk).copy(),
            "alg": self.alg,
        }
        payload = {
            "htm": htm,
            "htu": htu,
            "iat": iat if iat is not None else int(time.time()),
            "jti": jti,
        }
        return jwt_encode(payload, self.private_key, algorithm=self.alg, headers=headers)

    @property
    def jkt(self) -> str:
        return jwk_thumbprint(self.jwk)


class TestJWKThumbprint(TestCase):
    """Test JWK thumbprint computation"""

    def test_ec_thumbprint(self):
        """Test EC P-256 thumbprint computation."""
        builder = DPoPProofBuilder()
        thumbprint = jwk_thumbprint(builder.jwk)
        self.assertIsInstance(thumbprint, str)
        self.assertGreater(len(thumbprint), 0)
        # Verify consistency
        self.assertEqual(thumbprint, jwk_thumbprint(builder.jwk))

    def test_rsa_thumbprint(self):
        """Test RSA thumbprint computation."""
        private_key = generate_rsa_key(public_exponent=65537, key_size=2048)
        public_key = private_key.public_key()
        n = (
            base64.urlsafe_b64encode(public_key.public_numbers().n.to_bytes(256, "big"))
            .rstrip(b"=")
            .decode()
        )
        e = (
            base64.urlsafe_b64encode(public_key.public_numbers().e.to_bytes(3, "big"))
            .rstrip(b"=")
            .decode()
        )
        jwk = {"kty": "RSA", "n": n, "e": e}
        thumbprint = jwk_thumbprint(jwk)
        self.assertIsInstance(thumbprint, str)
        self.assertGreater(len(thumbprint), 0)

    def test_mldsa_thumbprint(self):
        """AKP thumbprint is computed over alg, kty and pub (RFC 9964 Section 6)"""
        builder = MLDSAProofBuilder()
        canonical = json.dumps(
            {"alg": "ML-DSA-44", "kty": "AKP", "pub": builder.jwk["pub"]}, separators=(",", ":")
        ).encode()
        expected = base64.urlsafe_b64encode(hashlib.sha256(canonical).digest()).rstrip(b"=")
        self.assertEqual(jwk_thumbprint(builder.jwk), expected.decode())
        # Extra members must not change the thumbprint
        self.assertEqual(
            jwk_thumbprint({**builder.jwk, "kid": "x", "use": "sig"}), expected.decode()
        )

    def test_unsupported_kty(self):
        """Test unsupported key type — jwcrypto may accept it but DPoP validator rejects it"""
        validator = DPoPValidator()
        with self.assertRaises(DPoPError):
            validator._validate_jwk({"kty": "oct", "k": "foo"})


class TestComputeCS256(TestCase):
    """Test c_s256 computation"""

    def test_code_sha256(self):
        """Test c_s256 matches expected BASE64URL(SHA256(ASCII(value)))"""
        value = "SplxlOBeZQQYbYS6WxSbIA"
        expected = (
            base64.urlsafe_b64encode(hashlib.sha256(value.encode("ascii")).digest())
            .rstrip(b"=")
            .decode("ascii")
        )
        self.assertEqual(pkce_s256_challenge(value), expected)

    def test_code_sha256_empty(self):
        """Test c_s256 with empty string"""
        expected = (
            base64.urlsafe_b64encode(hashlib.sha256(b"").digest()).rstrip(b"=").decode("ascii")
        )
        self.assertEqual(pkce_s256_challenge(""), expected)


class TestDPoPValidator(TestCase):
    """Test DPoP proof validation."""

    def setUp(self):
        self.validator = DPoPValidator()
        self.builder = DPoPProofBuilder()
        self.htu = "https://server.example.com/token"
        cache.clear()

    def tearDown(self):
        cache.clear()

    def test_valid_proof(self):
        """Test a completely valid DPoP proof"""
        c_s256 = pkce_s256_challenge("test-code")
        proof = self.builder.build(c_s256=c_s256)
        result = self.validator.validate(
            proof,
            expected_htm="POST",
            expected_htu=self.htu,
            expected_jkt=self.builder.jkt,
            expected_c_s256=c_s256,
        )
        self.assertEqual(result["kty"], "EC")
        self.assertEqual(result["crv"], "P-256")

    def test_valid_proof_without_expected_jkt(self):
        """Test valid proof without expected_jkt check"""
        proof = self.builder.build(htu=self.htu)
        result = self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertEqual(result["kty"], "EC")

    def test_invalid_signature(self):
        """Test proof signed with different key than embedded jwk"""
        other_builder = DPoPProofBuilder()
        # Sign with other key but embed original jwk
        payload = {
            "htm": "POST",
            "htu": self.htu,
            "iat": int(time.time()),
            "jti": "test-jti-002",
        }
        proof = jwt_encode(
            payload,
            other_builder.private_key,
            algorithm="ES256",
            headers={"typ": "dpop+jwt", "jwk": self.builder.jwk},
        )
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("signature", str(cm.exception).lower())

    def test_missing_typ_header(self):
        """Test rejection when typ header is not dpop+jwt"""
        proof = self.builder.build(typ="jwt")
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("typ", str(cm.exception).lower())

    def test_private_key_material(self):
        """Test rejection when jwk contains private key material"""
        proof = self.builder.build(include_private=True)
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("private", str(cm.exception).lower())

    def test_htm_mismatch(self):
        """Test rejection when htm doesn't match"""
        proof = self.builder.build(htm="GET", htu=self.htu)
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("htm", str(cm.exception).lower())

    def test_htu_mismatch(self):
        """Test rejection when htu doesn't match"""
        proof = self.builder.build(htu="https://other.example.com/token")
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("htu", str(cm.exception).lower())

    def test_htu_ignores_query_and_fragment(self):
        """Test htu matching ignores query and fragment"""
        proof = self.builder.build(htu=self.htu + "?foo=bar#baz")
        result = self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertEqual(result["kty"], "EC")

    def test_expired_iat(self):
        """Test rejection when iat is too old"""
        proof = self.builder.build(htu=self.htu, iat=int(time.time()) - 120)
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("iat", str(cm.exception).lower())

    def test_future_iat(self):
        """Test rejection when iat is in the future"""
        proof = self.builder.build(htu=self.htu, iat=int(time.time()) + 120)
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("iat", str(cm.exception).lower())

    def test_missing_jti(self):
        """Test rejection when jti is missing"""
        proof = self.builder.build(htu=self.htu, jti="")
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("jti", str(cm.exception).lower())

    def test_expected_jkt_mismatch(self):
        """Test rejection when JWK thumbprint doesn't match expected_jkt"""
        other_builder = DPoPProofBuilder()
        proof = other_builder.build(htu=self.htu)
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(
                proof, expected_htm="POST", expected_htu=self.htu, expected_jkt=self.builder.jkt
            )
        self.assertIn("thumbprint", str(cm.exception).lower())

    def test_expected_jkt_match(self):
        """Test acceptance when JWK thumbprint matches expected_jkt"""
        proof = self.builder.build(htu=self.htu)
        result = self.validator.validate(
            proof, expected_htm="POST", expected_htu=self.htu, expected_jkt=self.builder.jkt
        )
        self.assertEqual(result["kty"], "EC")

    def test_c_s256_mismatch(self):
        """Test rejection when c_s256 doesn't match"""
        proof = self.builder.build(c_s256="wrong-hash")
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(
                proof,
                expected_htm="POST",
                expected_htu=self.htu,
                expected_c_s256=pkce_s256_challenge("correct-code"),
            )
        self.assertIn("c_s256", str(cm.exception).lower())

    def test_c_s256_match(self):
        """Test acceptance when c_s256 matches"""
        code = "test-auth-code-123"
        c_s256 = pkce_s256_challenge(code)
        proof = self.builder.build(c_s256=c_s256)
        result = self.validator.validate(
            proof, expected_htm="POST", expected_htu=self.htu, expected_c_s256=c_s256
        )
        self.assertEqual(result["kty"], "EC")

    def test_c_s256_missing_when_required(self):
        """Test rejection when c_s256 param provided but claim absent"""
        proof = self.builder.build(htu=self.htu)
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(
                proof,
                expected_htm="POST",
                expected_htu=self.htu,
                expected_c_s256=pkce_s256_challenge("some-code"),
            )
        self.assertIn("c_s256", str(cm.exception).lower())

    def test_symmetric_key_rejected(self):
        """Test rejection of symmetric keys"""
        with self.assertRaises(DPoPError) as cm:
            self.validator._validate_jwk({"kty": "oct", "k": "foo"})
        self.assertIn("Unsupported", str(cm.exception))

    def test_invalid_jwt(self):
        """Test rejection of malformed JWT"""
        with self.assertRaises(DPoPError):
            self.validator.validate("not-a-jwt", expected_htm="POST", expected_htu=self.htu)

    def test_missing_jwk(self):
        """Test rejection when jwk is missing from header"""
        payload = {
            "htm": "POST",
            "htu": self.htu,
            "iat": int(time.time()),
            "jti": "test-jti-004",
        }
        proof = jwt_encode(
            payload,
            self.builder.private_key,
            algorithm="ES256",
            headers={"typ": "dpop+jwt"},
        )
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("jwk", str(cm.exception).lower())

    def test_cnf_strips_extra_jwk_members(self):
        """Test that any claims in the JWK not covered by the JKT are removed"""
        builder = DPoPProofBuilder()
        builder.jwk["jku"] = "https://attacker.example/keys"
        builder.jwk["alg"] = "RS256"
        result = self.validator.validate(
            builder.build(htu=self.htu), expected_htm="POST", expected_htu=self.htu
        )
        self.assertEqual(set(result), {"crv", "kty", "x", "y"})

    def test_jti_replay_rejected(self):
        """Test that reusing the same jti is rejected"""
        jti = "unique-jti-12345"
        proof = self.builder.build(htu=self.htu, jti=jti)
        # First use should succeed
        self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        # Second use with same jti should fail
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("replay", str(cm.exception).lower())

    def test_jti_different_accepted(self):
        """Test that different jti values are both accepted"""
        proof1 = self.builder.build(htu=self.htu, jti="jti-first")
        proof2 = self.builder.build(htu=self.htu, jti="jti-second")
        self.validator.validate(proof1, expected_htm="POST", expected_htu=self.htu)
        self.validator.validate(proof2, expected_htm="POST", expected_htu=self.htu)

    def test_symmetric_alg_rejected(self):
        """Test rejection when alg header claims a symmetric algorithm"""
        payload = {
            "htm": "POST",
            "htu": self.htu,
            "iat": int(time.time()),
            "jti": "test-jti-sym",
        }
        # Craft a JWT with HS256 in the header but signed with EC key
        proof = _craft_jwt(
            payload,
            self.builder.private_key,
            algorithm="ES256",
            headers={"typ": "dpop+jwt", "jwk": self.builder.jwk, "alg": "HS256"},
        )
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("algorithm", str(cm.exception).lower())

    def test_malformed_header_rejected(self):
        """Test rejection when header members have the wrong JSON type or are missing"""
        rsa_jwk = {"kty": "RSA", "e": "AQAB"}
        for header in (
            {"alg": ["ES256"], "jwk": self.builder.jwk},
            {"alg": "ES256", "jwk": {**self.builder.jwk, "kty": ["EC"]}},
            {"alg": "ES256", "jwk": {**self.builder.jwk, "crv": ["P-256"]}},
            {"alg": "ML-DSA-44", "jwk": {"kty": "AKP", "alg": ["ML-DSA-44"], "pub": "a"}},
            {"alg": "RS256", "jwk": rsa_jwk},
            {"alg": "RS256", "jwk": {**rsa_jwk, "n": 1}},
        ):
            with self.subTest(header=header):
                proof = _craft_jwt(
                    {},
                    self.builder.private_key,
                    algorithm="ES256",
                    headers={"typ": "dpop+jwt", **header},
                )
                with self.assertRaises(DPoPError):
                    self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)

    def test_alg_jwk_mismatch_rejected(self):
        """Test rejection when alg doesn't match JWK key type"""
        payload = {
            "htm": "POST",
            "htu": self.htu,
            "iat": int(time.time()),
            "jti": "test-jti-mismatch",
        }
        # Craft a JWT with RS256 in the header but EC jwk and signature
        proof = _craft_jwt(
            payload,
            self.builder.private_key,
            algorithm="ES256",
            headers={"typ": "dpop+jwt", "jwk": self.builder.jwk, "alg": "RS256"},
        )
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("signature", str(cm.exception).lower())

    def test_mldsa_proof_accepted(self):
        """A DPoP proof signed with ML-DSA-44 and an AKP JWK validates; cnf is the canonical key"""
        builder = MLDSAProofBuilder()
        proof = builder.build(htu=self.htu)
        result = self.validator.validate(
            proof, expected_htm="POST", expected_htu=self.htu, expected_jkt=builder.jkt
        )
        self.assertEqual(result, {"alg": "ML-DSA-44", "kty": "AKP", "pub": builder.jwk["pub"]})

    def test_mldsa65_proof_accepted(self):
        """ML-DSA-65 is accepted as well"""
        builder = MLDSAProofBuilder("ML-DSA-65")
        result = self.validator.validate(
            builder.build(htu=self.htu), expected_htm="POST", expected_htu=self.htu
        )
        self.assertEqual(result["alg"], "ML-DSA-65")

    def test_mldsa_alg_jwk_mismatch_rejected(self):
        """The proof's alg must name the same parameter set as the AKP key"""
        builder = MLDSAProofBuilder()
        proof = builder.build(htu=self.htu)
        # Re-label the protected header's alg; the mismatch is caught before signature checks
        header_b64, rest = proof.split(".", 1)
        header = json.loads(base64.urlsafe_b64decode(header_b64 + "=="))
        header["alg"] = "ML-DSA-65"
        header_b64 = (
            base64.urlsafe_b64encode(json.dumps(header, separators=(",", ":")).encode())
            .rstrip(b"=")
            .decode()
        )
        proof = f"{header_b64}.{rest}"
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("does not match", str(cm.exception))

    def test_mldsa_wrong_key_rejected(self):
        """A proof whose AKP key is not the signing key fails signature verification"""
        builder = MLDSAProofBuilder()
        other = MLDSAProofBuilder()
        proof = builder.build(htu=self.htu, jwk=other.jwk)
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("signature", str(cm.exception).lower())

    def test_mldsa_private_material_rejected(self):
        """An AKP JWK carrying the private seed (priv) must be rejected"""
        builder = MLDSAProofBuilder()
        proof = builder.build(htu=self.htu, jwk={**builder.jwk, "priv": "AAAA"})
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("private key material", str(cm.exception))

    def test_mldsa_unsupported_akp_alg_rejected(self):
        """AKP keys for algorithms other than ML-DSA are rejected before loading"""
        builder = MLDSAProofBuilder()
        with self.assertRaises(DPoPError) as cm:
            self.validator._validate_jwk({**builder.jwk, "alg": "SLH-DSA-SHA2-128s"})
        self.assertIn("Unsupported AKP algorithm", str(cm.exception))

    def test_mldsa_key_unavailable_fails_closed(self):
        """An AKP key OpenSSL cannot load (ML-DSA under a FIPS provider that predates it) is a
        DPoP error, not an unhandled exception"""

        class UnavailablePublicKey:
            @staticmethod
            def from_public_bytes(_data: bytes):
                raise UnsupportedAlgorithm("ML-DSA is not supported by this version of OpenSSL")

        builder = MLDSAProofBuilder()
        proof = builder.build(htu=self.htu)
        with (
            patch.dict(
                "authentik.lib.jwt_mldsa.MLDSA_ALGORITHMS",
                {"ML-DSA-44": (MLDSA44PrivateKey, UnavailablePublicKey)},
            ),
            self.assertRaises(DPoPError) as cm,
        ):
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("Invalid AKP JWK", str(cm.exception))

    def test_rsa_proof_accepted(self):
        """A valid 2048-bit RSA DPoP proof should validate."""
        builder = RSAProofBuilder(key_size=2048)
        proof = builder.build(htu=self.htu)
        result = self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertEqual(result["kty"], "RSA")

    @skipIf(backend._fips_enabled, "FIPS mode can't sign with a 1024-bit RSA key")
    def test_rsa_key_too_small_rejected(self):
        """An RSA key below the minimum size (2048 bits) must be rejected."""
        builder = RSAProofBuilder(key_size=1024)
        proof = builder.build(htu=self.htu)
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("too small", str(cm.exception).lower())

    @skipIf(backend._fips_enabled, "FIPS mode can't sign with secp256k1")
    def test_unsupported_ec_curve_rejected(self):
        """An EC key on a curve outside the supported set must be rejected."""
        priv = generate_private_key(SECP256K1())
        nums = priv.public_key().public_numbers()
        x = base64.urlsafe_b64encode(nums.x.to_bytes(32, "big")).rstrip(b"=").decode()
        y = base64.urlsafe_b64encode(nums.y.to_bytes(32, "big")).rstrip(b"=").decode()
        jwk = {"kty": "EC", "crv": "secp256k1", "x": x, "y": y}
        payload = {
            "htm": "POST",
            "htu": self.htu,
            "iat": int(time.time()),
            "jti": "curve-jti-001",
        }
        proof = _craft_jwt(
            payload,
            priv,
            algorithm="ES256",
            headers={"typ": "dpop+jwt", "jwk": jwk, "alg": "ES256"},
        )
        with self.assertRaises(DPoPError) as cm:
            self.validator.validate(proof, expected_htm="POST", expected_htu=self.htu)
        self.assertIn("curve", str(cm.exception).lower())
