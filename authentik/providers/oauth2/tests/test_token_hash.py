"""Test at_hash and c_hash claims of ID tokens"""

from base64 import b64encode, urlsafe_b64encode
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import sha256, sha384, sha512, shake_256
from json import loads
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from cryptography.hazmat.backends.openssl.backend import backend
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.ed448 import Ed448PrivateKey
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.types import PrivateKeyTypes
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from jwt import decode

from authentik.blueprints.tests import apply_blueprint
from authentik.common.oauth.constants import GRANT_TYPE_AUTHORIZATION_CODE, GRANT_TYPE_REFRESH_TOKEN
from authentik.core.models import Application
from authentik.core.tests.utils import create_test_admin_user, create_test_cert, create_test_flow
from authentik.crypto.builder import CertificateBuilder, PrivateKeyAlg
from authentik.crypto.models import CertificateKeyPair
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.models import (
    TOKEN_HASH_DIGESTS,
    AuthorizationCode,
    GrantType,
    JWTAlgorithms,
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    RefreshToken,
    ScopeMapping,
    hash_refresh_token,
    token_hash_claim,
)
from authentik.providers.oauth2.tests.utils import OAuthTestCase
from authentik.stages.password.stage import PLAN_CONTEXT_METHOD

# Sample access token from the OpenID Connect Token Hash Algorithm Implementer's Guide 1.0
SAMPLE = "YmJiZTAwYmYtMzgyOC00NzhkLTkyOTItNjJjNDM3MGYzOWIy9sFhvH8K_x8UIHj1osisS57f5DduL"
SHA256_HASH = "xsZZrUssMXjL3FBlzoSh2g"
SHA384_HASH = "adt46pcdiB-l6eTNifgoVM-5AIJAxq84"
SHA512_HASH = "p2LHG4H-8pYDc0hyVOo3iIHvZJUqe9tbj3jESOuXbkY"
SHAKE256_64_HASH = "sB_U72jyb0WgtX8TsVoqJnm6CD295W9gfSDRxkilB3I"
SHAKE256_114_HASH = "sB_U72jyb0WgtX8TsVoqJnm6CD295W9gfSDRxkilB3LAL7REi9JYutRW_s1yE4lD8cOfMZf83gi4"

REDIRECT = "http://local.invalid"


class TestTokenHashClaim(TestCase):
    """Test token_hash_claim against the draft's sample token"""

    def test_alg_only(self):
        """Algorithms whose hash follows from alg alone"""
        for alg, expected in [
            (JWTAlgorithms.HS256, SHA256_HASH),
            (JWTAlgorithms.RS256, SHA256_HASH),
            (JWTAlgorithms.ES256, SHA256_HASH),
            (JWTAlgorithms.ES384, SHA384_HASH),
            (JWTAlgorithms.ES512, SHA512_HASH),
            (JWTAlgorithms.MLDSA44, SHAKE256_64_HASH),
            (JWTAlgorithms.MLDSA65, SHAKE256_64_HASH),
            (JWTAlgorithms.MLDSA87, SHAKE256_64_HASH),
        ]:
            with self.subTest(alg):
                self.assertEqual(token_hash_claim(SAMPLE, alg), expected)

    def test_eddsa_by_curve(self):
        """EdDSA picks the hash from the curve of the signing key"""
        self.assertEqual(
            token_hash_claim(
                SAMPLE, JWTAlgorithms.EDDSA, Ed25519PrivateKey.generate().public_key()
            ),
            SHA512_HASH,
        )
        self.assertEqual(
            token_hash_claim(SAMPLE, JWTAlgorithms.EDDSA, Ed448PrivateKey.generate().public_key()),
            SHAKE256_114_HASH,
        )

    def test_eddsa_without_key(self):
        """EdDSA without a key can't pick a hash"""
        with self.assertRaises(ValueError):
            token_hash_claim(SAMPLE, JWTAlgorithms.EDDSA)

    def test_unknown_alg(self):
        """An algorithm without a defined hash is rejected, not hashed with SHA-256"""
        with self.assertRaises(ValueError):
            token_hash_claim(SAMPLE, "SLH-DSA-SHA2-128s")

    def test_all_algorithms_covered(self):
        """Every signing algorithm authentik can pick has a token hash"""
        for alg in JWTAlgorithms:
            with self.subTest(alg):
                self.assertTrue(alg in TOKEN_HASH_DIGESTS or alg == JWTAlgorithms.EDDSA)


def create_cert_from_key(private_key: PrivateKeyTypes) -> CertificateKeyPair:
    """Create a CertificateKeyPair for a given key, for curves the builder can't generate"""
    with patch.object(CertificateBuilder, "generate_private_key", return_value=private_key):
        return create_test_cert()


@dataclass
class SigningCase:
    """A signing key and the hash the spec requires for it, computed independently of
    token_hash_claim"""

    name: str
    jwt_alg: str
    digest: Callable[[bytes], bytes]
    key: Callable[[], CertificateKeyPair | None]
    fips: bool = True


def shake(length: int) -> Callable[[bytes], bytes]:
    return lambda data: shake_256(data).digest(length)


CASES = [
    SigningCase("HS256", JWTAlgorithms.HS256, lambda data: sha256(data).digest(), lambda: None),
    SigningCase("RS256", JWTAlgorithms.RS256, lambda data: sha256(data).digest(), create_test_cert),
    SigningCase(
        "ES256",
        JWTAlgorithms.ES256,
        lambda data: sha256(data).digest(),
        lambda: create_test_cert(PrivateKeyAlg.ECDSA),
    ),
    SigningCase(
        "ES384",
        JWTAlgorithms.ES384,
        lambda data: sha384(data).digest(),
        lambda: create_cert_from_key(ec.generate_private_key(ec.SECP384R1())),
    ),
    SigningCase(
        "ES512",
        JWTAlgorithms.ES512,
        lambda data: sha512(data).digest(),
        lambda: create_cert_from_key(ec.generate_private_key(ec.SECP521R1())),
    ),
    SigningCase(
        "Ed25519",
        JWTAlgorithms.EDDSA,
        lambda data: sha512(data).digest(),
        lambda: create_test_cert(PrivateKeyAlg.ED25519),
        fips=False,
    ),
    SigningCase(
        "Ed448",
        JWTAlgorithms.EDDSA,
        shake(114),
        lambda: create_test_cert(PrivateKeyAlg.ED448),
        fips=False,
    ),
    SigningCase(
        "ML-DSA-44",
        JWTAlgorithms.MLDSA44,
        shake(64),
        lambda: create_test_cert(PrivateKeyAlg.MLDSA44),
        fips=False,
    ),
    SigningCase(
        "ML-DSA-65",
        JWTAlgorithms.MLDSA65,
        shake(64),
        lambda: create_test_cert(PrivateKeyAlg.MLDSA65),
        fips=False,
    ),
    SigningCase(
        "ML-DSA-87",
        JWTAlgorithms.MLDSA87,
        shake(64),
        lambda: create_test_cert(PrivateKeyAlg.MLDSA87),
        fips=False,
    ),
]


class TestTokenHashFlows(OAuthTestCase):
    """at_hash and c_hash issued by the authorize and token endpoints, for every kind of
    signing key"""

    def cases(self) -> list[SigningCase]:
        # The FIPS provider has no EdDSA or ML-DSA
        return [case for case in CASES if case.fips or not backend._fips_enabled]

    def create_provider(self, case: SigningCase, grant_types: list[str]) -> OAuth2Provider:
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, REDIRECT)],
            signing_key=case.key(),
            grant_types=grant_types,
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-offline_access",
                ]
            )
        )
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        self.assertEqual(provider.jwt_alg, case.jwt_alg)
        return provider

    def decode_id_token(self, case: SigningCase, provider: OAuth2Provider, raw: str) -> dict:
        key = provider.signing_key.public_key if provider.signing_key else provider.client_secret
        return decode(raw, key, algorithms=[case.jwt_alg], audience=provider.client_id)

    def expected_hash(self, case: SigningCase, value: str) -> str:
        digest = case.digest(value.encode("ascii"))
        return urlsafe_b64encode(digest[: len(digest) // 2]).rstrip(b"=").decode()

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_authorize(self):
        """c_hash and at_hash in the signed ID token of implicit and hybrid authorize
        responses"""
        self.client.force_login(create_test_admin_user())
        for response_type, grant_type, claims in [
            (
                "code id_token token",
                GrantType.HYBRID,
                {"c_hash": "code", "at_hash": "access_token"},
            ),
            ("code id_token", GrantType.HYBRID, {"c_hash": "code"}),
            ("id_token token", GrantType.IMPLICIT, {"at_hash": "access_token"}),
        ]:
            for case in self.cases():
                with (
                    self.subTest(f"{response_type} {case.name}"),
                    patch(
                        "authentik.providers.oauth2.id_token.get_login_event",
                        MagicMock(
                            return_value=Event(
                                action=EventAction.LOGIN,
                                context={PLAN_CONTEXT_METHOD: "password"},
                                created=timezone.now(),
                            )
                        ),
                    ),
                ):
                    provider = self.create_provider(case, [grant_type])
                    response = self.client.get(
                        reverse("authentik_providers_oauth2:authorize"),
                        data={
                            "response_type": response_type,
                            "client_id": provider.client_id,
                            "state": generate_id(),
                            "scope": "openid",
                            "redirect_uri": REDIRECT,
                            "nonce": generate_id(),
                        },
                    )
                    fragment = {
                        key: values[0]
                        for key, values in parse_qs(urlparse(response.url).fragment).items()
                    }
                    id_token = self.decode_id_token(case, provider, fragment["id_token"])
                    for claim, source in claims.items():
                        self.assertEqual(
                            id_token[claim], self.expected_hash(case, fragment[source])
                        )

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_token_refresh_token_id_token(self):
        """The token endpoint puts at_hash only on the ID token stored with the refresh token,
        which introspection returns. Check it for the code grant and refresh rotation."""
        user = create_test_admin_user()
        for case in self.cases():
            with self.subTest(case.name):
                provider = self.create_provider(
                    case, [GrantType.AUTHORIZATION_CODE, GrantType.REFRESH_TOKEN]
                )
                header = b64encode(
                    f"{provider.client_id}:{provider.client_secret}".encode()
                ).decode()
                code = AuthorizationCode.objects.create(
                    code=generate_id(),
                    provider=provider,
                    user=user,
                    auth_time=timezone.now(),
                    _scope="openid offline_access",
                )
                data = {
                    "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                    "code": code.code,
                    "redirect_uri": REDIRECT,
                }
                for _ in ("code", "refresh"):
                    response = self.client.post(
                        reverse("authentik_providers_oauth2:token"),
                        data=data,
                        HTTP_AUTHORIZATION=f"Basic {header}",
                    )
                    self.assertEqual(response.status_code, 200, response.content)
                    body = loads(response.content.decode())
                    refresh = RefreshToken.objects.get(
                        token_hash=hash_refresh_token(body["refresh_token"])
                    )
                    self.assertEqual(
                        refresh.id_token.at_hash, self.expected_hash(case, body["access_token"])
                    )
                    data = {
                        "grant_type": GRANT_TYPE_REFRESH_TOKEN,
                        "refresh_token": body["refresh_token"],
                        "redirect_uri": REDIRECT,
                    }
