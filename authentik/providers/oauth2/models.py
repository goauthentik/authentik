"""OAuth Provider Models"""

import base64
import json
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import datetime
from functools import cached_property
from hashlib import sha256, sha384, sha512, shake_256
from typing import Any
from urllib.parse import urlparse, urlunparse
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric.ec import (
    SECP256R1,
    SECP384R1,
    SECP521R1,
    EllipticCurvePublicKey,
)
from cryptography.hazmat.primitives.asymmetric.ed448 import Ed448PublicKey
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.asymmetric.types import PrivateKeyTypes, PublicKeyTypes
from dacite import Config
from dacite.core import from_dict
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import HashIndex
from django.db import connection, models, transaction
from django.db.models import Exists, F, OuterRef, Q
from django.db.transaction import TransactionManagementError
from django.http import HttpRequest
from django.templatetags.static import static
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from jwcrypto.common import json_encode
from jwcrypto.jwe import JWE
from jwcrypto.jwk import JWK
from jwt import encode
from rest_framework.serializers import Serializer
from structlog.stdlib import get_logger

from authentik.brands.models import WebfingerProvider
from authentik.common.oauth.constants import (
    GRANT_TYPE_AUTHORIZATION_CODE,
    GRANT_TYPE_CLIENT_CREDENTIALS,
    GRANT_TYPE_DEVICE_CODE,
    GRANT_TYPE_HYBRID,
    GRANT_TYPE_IMPLICIT,
    GRANT_TYPE_PASSWORD,
    GRANT_TYPE_REFRESH_TOKEN,
    GRANT_TYPE_TOKEN_EXCHANGE,
    SubModes,
)
from authentik.core.models import (
    AuthenticatedSession,
    PropertyMapping,
    Provider,
    User,
)
from authentik.crypto.models import CertificateKeyPair
from authentik.lib.generators import generate_code_fixed_length, generate_id, generate_key
from authentik.lib.jwt_mldsa import MLDSA_ALGORITHMS, MLDSAAlgorithm, MLDSAKey
from authentik.lib.models import (
    DomainlessURLValidator,
    ExpiringModel,
    HashedClientIDModel,
    InternallyManagedMixin,
    SerializerModel,
    SimpleThroughModel,
    hash_client_id,
)
from authentik.lib.tracing import active_tracer
from authentik.lib.utils.time import timedelta_string_validator
from authentik.policies.models import PolicyBindingModel
from authentik.providers.oauth2.issuer import UntrustedIssuer, check_issuer_host
from authentik.sources.oauth.models import OAuthSource
lazy from authentik.providers.oauth2.api.dcr import OAuth2DynamicClientRegistrationSerializer
lazy from authentik.providers.oauth2.api.providers import OAuth2ProviderSerializer
lazy from authentik.providers.oauth2.api.scopes import ScopeMappingSerializer
lazy from authentik.providers.oauth2.api.tokens import (
    ExpiringBaseGrantModelSerializer,
    TokenModelSerializer,
)
lazy from authentik.providers.oauth2.client import OAuthClientContext
lazy from authentik.providers.oauth2.id_token import IDToken

LOGGER = get_logger()


def generate_client_secret() -> str:
    """Generate client secret with adequate length"""
    return generate_id(128)


def hash_refresh_token(raw: str) -> str:
    """Hash a refresh token for storage. Refresh tokens are long random values, so an unsalted
    SHA-256 is sufficient; a slow password hash would only make every refresh more expensive."""
    return sha256(raw.encode("utf-8")).hexdigest()


class ClientType(models.TextChoices):
    """Confidential clients are capable of maintaining the confidentiality
    of their credentials. Public clients are incapable."""

    CONFIDENTIAL = "confidential", _("Confidential")
    PUBLIC = "public", _("Public")


class GrantType(models.TextChoices):
    """OAuth2 Grant types we support"""

    AUTHORIZATION_CODE = GRANT_TYPE_AUTHORIZATION_CODE
    IMPLICIT = GRANT_TYPE_IMPLICIT
    HYBRID = GRANT_TYPE_HYBRID
    REFRESH_TOKEN = GRANT_TYPE_REFRESH_TOKEN
    CLIENT_CREDENTIALS = GRANT_TYPE_CLIENT_CREDENTIALS
    PASSWORD = GRANT_TYPE_PASSWORD
    DEVICE_CODE = GRANT_TYPE_DEVICE_CODE
    TOKEN_EXCHANGE = GRANT_TYPE_TOKEN_EXCHANGE


class ResponseMode(models.TextChoices):
    """https://openid.net/specs/oauth-v2-multiple-response-types-1_0.html#OAuth.Post"""

    QUERY = "query"
    FRAGMENT = "fragment"
    FORM_POST = "form_post"


class IssuerMode(models.TextChoices):
    """Configure how the `iss` field is created."""

    GLOBAL = "global", _("Same identifier is used for all providers")
    PER_PROVIDER = (
        "per_provider",
        _("Each provider has a different issuer, based on the application slug."),
    )


class RedirectURIMatchingMode(models.TextChoices):
    STRICT = "strict", _("Strict URL comparison")
    REGEX = "regex", _("Regular Expression URL matching")


class RedirectURIType(models.TextChoices):
    AUTHORIZATION = "authorization", _("Authorization")
    LOGOUT = "logout", _("Logout")


class OAuth2LogoutMethod(models.TextChoices):
    """OAuth2/OIDC Logout methods"""

    BACKCHANNEL = "backchannel", _("Back-channel")
    FRONTCHANNEL = "frontchannel", _("Front-channel")


@dataclass
class RedirectURI:
    """A single redirect URI entry"""

    matching_mode: RedirectURIMatchingMode
    url: str
    redirect_uri_type: RedirectURIType = RedirectURIType.AUTHORIZATION


class ResponseTypes(models.TextChoices):
    """Response Type required by the client."""

    CODE = "code", _("code (Authorization Code Flow)")
    ID_TOKEN = "id_token", _("id_token (Implicit Flow)")
    ID_TOKEN_TOKEN = "id_token token", _("id_token token (Implicit Flow)")
    CODE_TOKEN = "code token", _("code token (Hybrid Flow)")
    CODE_ID_TOKEN = "code id_token", _("code id_token (Hybrid Flow)")
    CODE_ID_TOKEN_TOKEN = "code id_token token", _("code id_token token (Hybrid Flow)")


class JWTAlgorithms(models.TextChoices):
    """Algorithm used to sign the JWT Token"""

    HS256 = "HS256", _("HS256 (Symmetric Encryption)")
    RS256 = "RS256", _("RS256 (Asymmetric Encryption)")
    ES256 = "ES256", _("ES256 (Asymmetric Encryption)")
    ES384 = "ES384", _("ES384 (Asymmetric Encryption)")
    ES512 = "ES512", _("ES512 (Asymmetric Encryption)")
    EDDSA = "EdDSA", _("EdDSA (Asymmetric Encryption)")
    MLDSA44 = "ML-DSA-44", _("ML-DSA-44 (Post-quantum, Asymmetric Encryption)")
    MLDSA65 = "ML-DSA-65", _("ML-DSA-65 (Post-quantum, Asymmetric Encryption)")
    MLDSA87 = "ML-DSA-87", _("ML-DSA-87 (Post-quantum, Asymmetric Encryption)")

    @classmethod
    def from_private_key(cls, private_key: PrivateKeyTypes | None) -> str:
        return cls.from_public_key(private_key.public_key() if private_key else None)

    @classmethod
    def from_public_key(cls, public_key: PublicKeyTypes | None) -> str:
        if isinstance(public_key, MLDSAKey):
            return cls(MLDSAAlgorithm.algorithm_for_key(public_key))
        if isinstance(public_key, RSAPublicKey):
            return cls.RS256
        if isinstance(public_key, EllipticCurvePublicKey):
            curve = public_key.curve
            if isinstance(curve, SECP256R1):
                return cls.ES256
            if isinstance(curve, SECP384R1):
                return cls.ES384
            if isinstance(curve, SECP521R1):
                return cls.ES512
        if isinstance(public_key, Ed25519PublicKey | Ed448PublicKey):
            return cls.EDDSA
        raise ValueError(f"Invalid key type: {type(public_key)}")


# JWS alg -> hash used for at_hash and c_hash. EdDSA is missing on purpose: its hash depends on
# the curve of the signing key, see token_hash_claim.
TOKEN_HASH_DIGESTS: dict[str, Callable[[bytes], bytes]] = {
    JWTAlgorithms.HS256: lambda data: sha256(data).digest(),
    JWTAlgorithms.RS256: lambda data: sha256(data).digest(),
    JWTAlgorithms.ES256: lambda data: sha256(data).digest(),
    JWTAlgorithms.ES384: lambda data: sha384(data).digest(),
    JWTAlgorithms.ES512: lambda data: sha512(data).digest(),
    **dict.fromkeys(MLDSA_ALGORITHMS, lambda data: shake_256(data).digest(64)),
}


def token_hash_claim(value: str, algorithm: str, public_key: PublicKeyTypes | None = None) -> str:
    """Compute the at_hash or c_hash claim for `value` (an access token or authorization code)
    in an ID token signed with `algorithm`.

    The claim is the base64url encoded left-most half of the hash of `value`. OpenID Connect
    Core 1.0 defines the hash as the one used by the alg of the ID token's JOSE header, which
    covers the SHA-2 based algorithms:
    https://openid.net/specs/openid-connect-core-1_0.html#CodeIDToken

    The OpenID Connect Token Hash Algorithm Implementer's Guide 1.0 (draft 00) adds EdDSA and
    ML-DSA. ML-DSA uses 64 bytes of SHAKE256 output. EdDSA uses SHA-512 for Ed25519 keys and
    114 bytes of SHAKE256 for Ed448 keys, so `public_key` is required for EdDSA: the draft
    forbids picking the hash from alg alone.

    Raises ValueError for algorithms without a defined hash, rather than guessing one."""
    data = value.encode("ascii")
    if algorithm == JWTAlgorithms.EDDSA:
        if isinstance(public_key, Ed25519PublicKey):
            digest = sha512(data).digest()
        elif isinstance(public_key, Ed448PublicKey):
            digest = shake_256(data).digest(114)
        else:
            raise ValueError(f"EdDSA token hash needs an Ed25519 or Ed448 key, got {public_key}")
    elif algorithm in TOKEN_HASH_DIGESTS:
        digest = TOKEN_HASH_DIGESTS[algorithm](data)
    else:
        raise ValueError(f"No token hash defined for algorithm {algorithm}")
    return base64.urlsafe_b64encode(digest[: len(digest) // 2]).rstrip(b"=").decode("ascii")


class ScopeMapping(PropertyMapping):
    """Map an OAuth Scope to users properties"""

    expression_allowed_types = [dict]

    scope_name = models.TextField(help_text=_("Scope used by the client"))
    description = models.TextField(
        blank=True,
        help_text=_(
            "Description shown to the user when consenting. "
            "If left empty, the user won't be informed."
        ),
    )

    @property
    def component(self) -> str:
        return "ak-property-mapping-provider-scope-form"

    @property
    def serializer(self) -> type[Serializer]:
        return ScopeMappingSerializer

    def __str__(self):
        return f"Scope Mapping {self.name} ({self.scope_name})"

    class Meta:
        verbose_name = _("Scope Mapping")
        verbose_name_plural = _("Scope Mappings")


class OAuth2Provider(WebfingerProvider, Provider):
    """OAuth2 Provider for generic OAuth and OpenID Connect Applications."""

    client_type = models.CharField(
        max_length=30,
        choices=ClientType.choices,
        default=ClientType.CONFIDENTIAL,
        verbose_name=_("Client Type"),
        help_text=_(
            "Confidential clients are capable of maintaining the confidentiality "
            "of their credentials. Public clients are incapable"
        ),
    )
    grant_types = ArrayField(models.TextField(choices=GrantType.choices), default=list)
    client_id = models.CharField(
        max_length=255,
        unique=True,
        verbose_name=_("Client ID"),
        default=generate_id,
    )
    client_secret = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("Client Secret"),
        default=generate_client_secret,
    )
    _redirect_uris = models.JSONField(
        default=list,
        verbose_name=_("Redirect URIs"),
    )
    logout_uri = models.TextField(
        validators=[DomainlessURLValidator(schemes=("http", "https"))],
        verbose_name=_("Logout URI"),
        blank=True,
    )
    logout_method = models.TextField(
        choices=OAuth2LogoutMethod.choices,
        default=OAuth2LogoutMethod.BACKCHANNEL,
        verbose_name=_("Logout Method"),
        help_text=_(
            "Backchannel logs out with server to server calls. "
            "Frontchannel uses iframes in your browser"
        ),
    )
    include_claims_in_id_token = models.BooleanField(
        default=True,
        verbose_name=_("Include claims in id_token"),
        help_text=_(
            "Include User claims from scopes in the id_token, for applications "
            "that don't access the userinfo endpoint."
        ),
    )

    access_code_validity = models.TextField(
        default="minutes=1",
        validators=[timedelta_string_validator],
        help_text=_(
            "Access codes not valid on or after current time + this value "
            "(Format: hours=1;minutes=2;seconds=3)."
        ),
    )
    access_token_validity = models.TextField(
        default="hours=1",
        validators=[timedelta_string_validator],
        help_text=_(
            "Tokens not valid on or after current time + this value "
            "(Format: hours=1;minutes=2;seconds=3)."
        ),
    )
    refresh_token_validity = models.TextField(
        default="days=30",
        validators=[timedelta_string_validator],
        help_text=_(
            "Tokens not valid on or after current time + this value "
            "(Format: hours=1;minutes=2;seconds=3)."
        ),
    )
    refresh_token_threshold = models.TextField(
        default="seconds=0",
        validators=[timedelta_string_validator],
        help_text=_(
            "When refreshing a token, if the refresh token is valid for less than "
            "this duration, it will be renewed. "
            "When set to seconds=0, token will always be renewed. "
            "(Format: hours=1;minutes=2;seconds=3)."
        ),
    )
    refresh_token_revoke_family_on_reuse = models.BooleanField(
        default=True,
        db_default=True,
        help_text=_(
            "When a refresh token which has already been rotated is used again, revoke all "
            "refresh and access tokens issued from the same authorization. Reuse indicates "
            "that the token may have been stolen."
        ),
    )
    refresh_token_reuse_grace_period = models.TextField(
        default="seconds=30",
        db_default="seconds=30",
        validators=[timedelta_string_validator],
        help_text=_(
            "Allow the most recently rotated refresh token to be used again for this duration "
            "without revoking its family, for clients which retry or send concurrent refresh "
            "requests. Only applies when revoking the family on reuse is enabled. "
            "(Format: hours=1;minutes=2;seconds=3)."
        ),
    )

    sub_mode = models.TextField(
        choices=SubModes.choices,
        default=SubModes.HASHED_USER_ID,
        help_text=_(
            "Configure what data should be used as unique User Identifier. For most cases, "
            "the default should be fine."
        ),
    )
    issuer_mode = models.TextField(
        choices=IssuerMode.choices,
        default=IssuerMode.PER_PROVIDER,
        help_text=_("Configure how the issuer field of the ID Token should be filled."),
    )

    signing_key = models.ForeignKey(
        CertificateKeyPair,
        verbose_name=_("Signing Key"),
        on_delete=models.SET_NULL,
        null=True,
        help_text=_("Key used to sign the tokens."),
        related_name="oauth2provider_signing_key_set",
    )
    encryption_key = models.ForeignKey(
        CertificateKeyPair,
        verbose_name=_("Encryption Key"),
        on_delete=models.SET_NULL,
        null=True,
        help_text=_(
            "Key used to encrypt the tokens. When set, "
            "tokens will be encrypted and returned as JWEs."
        ),
        related_name="oauth2provider_encryption_key_set",
    )

    jwt_federation_sources = models.ManyToManyField(
        OAuthSource,
        verbose_name=_(
            "Any JWT signed by the JWK of the selected source can be used to authenticate."
        ),
        related_name="oauth2_providers",
        default=None,
        blank=True,
        through="OAuth2ProviderJWTFederationSource",
    )
    jwt_federation_providers = models.ManyToManyField(
        "OAuth2Provider", blank=True, default=None, through="OAuth2ProviderJWTFederationProvider"
    )
    allowed_resources = ArrayField(
        models.TextField(),
        default=list,
        db_default=[],
        blank=True,
        help_text=_(
            "Resources (RFC 8707) clients may request access tokens for. Access tokens "
            "requested for a resource use it as their audience. When empty, the resource "
            "parameter is ignored."
        ),
    )

    @cached_property
    def jwt_key(self) -> tuple[str | PrivateKeyTypes, str]:
        """Get either the configured certificate or the client secret"""
        if not self.signing_key:
            # No Certificate at all, assume HS256
            return self.client_secret, JWTAlgorithms.HS256
        key: CertificateKeyPair = self.signing_key
        private_key = key.private_key
        return private_key, JWTAlgorithms.from_private_key(private_key)

    @cached_property
    def jwt_alg(self) -> str:
        """Get the signing algorithm without loading the private key for signing"""
        if not self.signing_key:
            return JWTAlgorithms.HS256
        return JWTAlgorithms.from_public_key(self.signing_key.public_key)

    def token_hash(self, value: str) -> str:
        """at_hash or c_hash claim for `value` in an ID token signed by this provider"""
        if not self.signing_key:
            return token_hash_claim(value, JWTAlgorithms.HS256)
        return token_hash_claim(value, self.jwt_alg, self.signing_key.public_key)

    @cached_property
    def jwt_verification_key(self) -> tuple[str | PublicKeyTypes, str]:
        """Get the key and algorithm for verifying JWTs without loading the private key"""
        if not self.signing_key:
            return self.client_secret, JWTAlgorithms.HS256
        public_key = self.signing_key.public_key
        if public_key is None:
            raise ValueError("Invalid key type: <class 'NoneType'>")
        return public_key, JWTAlgorithms.from_public_key(public_key)

    def get_issuer(self, request: HttpRequest) -> str | None:
        """Get issuer, based on request"""
        if self.issuer_mode == IssuerMode.GLOBAL:
            return request.build_absolute_uri(reverse("authentik_core:root-redirect"))
        try:
            url = reverse(
                "authentik_providers_oauth2:provider-root",
                kwargs={
                    "application_slug": self.application.slug,
                },
            )
            return request.build_absolute_uri(url)
        except Provider.application.RelatedObjectDoesNotExist:
            return None

    def get_canonical_issuer(self, request: HttpRequest) -> str:
        """The issuer for checks that accept a token because it names this server, such as
        an assertion's `aud`. Unlike `get_issuer`, it refuses a request host the
        administrator hasn't configured (see `authentik.providers.oauth2.issuer`), so a token
        minted for another server can't be replayed here with a spoofed `Host` header.

        Raises `UntrustedIssuer`."""
        check_issuer_host(request)
        issuer = self.get_issuer(request)
        if not issuer:
            raise UntrustedIssuer("no_issuer")
        return issuer

    @property
    def redirect_uris(self) -> list[RedirectURI]:
        uris = []
        for entry in self._redirect_uris:
            uris.append(
                from_dict(
                    RedirectURI,
                    entry,
                    config=Config(
                        type_hooks={
                            RedirectURIMatchingMode: RedirectURIMatchingMode,
                            RedirectURIType: RedirectURIType,
                        }
                    ),
                )
            )
        return uris

    @redirect_uris.setter
    def redirect_uris(self, value: list[RedirectURI]):
        cleansed = []
        for entry in value:
            cleansed.append(asdict(entry))
        self._redirect_uris = cleansed

    @property
    def authorization_redirect_uris(self) -> list[RedirectURI]:
        return [
            uri
            for uri in self.redirect_uris
            if uri.redirect_uri_type == RedirectURIType.AUTHORIZATION
        ]

    @property
    def post_logout_redirect_uris(self) -> list[RedirectURI]:
        return [
            uri for uri in self.redirect_uris if uri.redirect_uri_type == RedirectURIType.LOGOUT
        ]

    @property
    def launch_url(self) -> str | None:
        """Guess launch_url based on first redirect_uri"""
        redirects = self.authorization_redirect_uris
        if len(redirects) < 1:
            return None
        main_url = redirects[0].url
        try:
            launch_url = urlparse(main_url)._replace(path="")
            return urlunparse(launch_url)
        except ValueError as exc:
            LOGGER.warning("Failed to format launch url", exc=exc)
            return None

    @property
    def icon_url(self) -> str | None:
        return static("authentik/sources/openidconnect/light.svg")

    @property
    def component(self) -> str:
        return "ak-provider-oauth2-form"

    @property
    def serializer(self) -> type[Serializer]:
        return OAuth2ProviderSerializer

    def __str__(self):
        return f"OAuth2 Provider {self.name}"

    @active_tracer().instrument()
    def encode(self, payload: dict[str, Any], jwt_type: str | None = None) -> str:
        """Represent the ID Token as a JSON Web Token (JWT).

        :param payload The payload to encode into the JWT
        :param jwt_type The type of the JWT. This will be put in the JWT header using the `typ`
            parameter. See RFC7515 Section 4.1.9. If not set fallback to the default of `JWT`.
        """
        headers = {}
        if self.signing_key:
            headers["kid"] = self.signing_key.kid
        if jwt_type is not None:
            headers["typ"] = jwt_type
        key, alg = self.jwt_key
        encoded = encode(payload, key, algorithm=alg, headers=headers)
        if self.encryption_key:
            return self.encrypt(encoded)
        return encoded

    def encrypt(self, raw: str) -> str:
        """Encrypt JWT"""
        key = JWK.from_pem(self.encryption_key.certificate_data.encode())
        jwe = JWE(
            raw,
            json_encode(
                {
                    "alg": "RSA-OAEP-256",
                    "enc": "A256CBC-HS512",
                    "typ": "JWE",
                    "kid": self.encryption_key.kid,
                }
            ),
        )
        jwe.add_recipient(key)
        return jwe.serialize(compact=True)

    def webfinger(self, resource: str, request: HttpRequest):
        return {
            "subject": resource,
            "links": [
                {
                    "rel": "http://openid.net/specs/connect/1.0/issuer",
                    "href": request.build_absolute_uri(
                        reverse(
                            "authentik_providers_oauth2:provider-root",
                            kwargs={
                                "application_slug": self.application.slug,
                            },
                        )
                    ),
                },
            ],
        }

    class Meta:
        verbose_name = _("OAuth2/OpenID Provider")
        verbose_name_plural = _("OAuth2/OpenID Providers")


class OAuth2ProviderJWTFederationSource(SimpleThroughModel):
    oauth2_provider = models.ForeignKey(
        OAuth2Provider, on_delete=models.CASCADE, db_column="oauth2provider_id"
    )
    oauth_source = models.ForeignKey(
        OAuthSource, on_delete=models.CASCADE, db_column="oauthsource_id"
    )

    class Meta:
        db_table = "authentik_providers_oauth2_oauth2provider_jwt_federation_so2b48"
        unique_together = (("oauth2_provider", "oauth_source"),)
        verbose_name = _("OAuth2 Provider JWT Federation Source")
        verbose_name_plural = _("OAuth2 Provider JWT Federation Sources")

    def __str__(self):
        return (
            f"OAuth2ProviderJWTFederationSource for OAuth2Provider {self.oauth2_provider_id} "
            f"and OauthSource {self.oauth_source_id}."
        )


class OAuth2ProviderJWTFederationProvider(SimpleThroughModel):
    oauth2_provider = models.ForeignKey(
        OAuth2Provider,
        on_delete=models.CASCADE,
        related_name="jwt_federation_provider_m2m_objects",
        db_column="from_oauth2provider_id",
    )
    jwt_federation_provider = models.ForeignKey(
        OAuth2Provider,
        on_delete=models.CASCADE,
        related_name="oauth2_provider_m2m_objects",
        db_column="to_oauth2provider_id",
    )

    class Meta:
        db_table = "authentik_providers_oauth2_oauth2provider_jwt_federation_pr9002"
        unique_together = (("oauth2_provider", "jwt_federation_provider"),)
        verbose_name = _("OAuth2 Provider JWT Federation Provider")
        verbose_name_plural = _("OAuth2 Provider JWT Federation Providers")

    def __str__(self):
        return (
            f"OAuth2ProviderJWTFederationProvider for OAuth2Provider {self.oauth2_provider_id} "
            f"and JWTFederationProvider {self.jwt_federation_provider_id}."
        )


# Upper bound for resources stored on grants
GRANT_RESOURCE_MAX_LENGTH = 2048


def join_resources(resources: Iterable[str]) -> str | None:
    """Store the resources (RFC 8707) a grant is restricted to. Resources are URIs, which
    never contain spaces, so they are stored space-separated, like scopes."""
    return " ".join(resources) or None


def split_resources(value: str | None) -> tuple[str, ...]:
    """Resources stored with `join_resources()`"""
    return tuple(value.split()) if value else ()


@dataclass(frozen=True, slots=True)
class ClientGrantBinding:
    """Client attributes recorded on a grant, and compared when the grant is used"""

    # Exact client identifier, never normalized
    client_id: str
    # Token endpoint authentication method selected for the client
    auth_method: str


class ClientBoundModel(HashedClientIDModel):
    """Binds a grant to the exact client it was issued to, within its provider.

    Rows without a client binding were issued before grants recorded their client. They
    belong to the provider's own registered client only, never to any other client of the
    same provider. Subclasses must have a `provider` foreign key, and should index
    `("provider", "client_id_hash")`.

    Lookups narrow by `bound_to_q()`, which matches on the indexed hash and the exact
    client identifier; callers must still check `is_bound_to()` on the result, which also
    compares the authentication method."""

    provider_id: Any

    client_auth_method = models.CharField(
        max_length=64,
        null=True,
        default=None,
        verbose_name=_("Client authentication method"),
    )
    # Resources the grant is restricted to (RFC 8707), space-separated, see
    # `join_resources()`. Access tokens restricted to resources use them as their audience.
    resource = models.CharField(
        max_length=GRANT_RESOURCE_MAX_LENGTH,
        null=True,
        default=None,
        verbose_name=_("Resource"),
    )

    class Meta:
        abstract = True

    def bind_client(self, client: OAuthClientContext, *, resource: str | None = None) -> None:
        """Record the client this grant is issued to"""
        if self.provider_id is None:
            self.provider = client.provider  # type: ignore[attr-defined]
        elif self.provider_id != client.provider.pk:
            raise ValueError("Grant provider does not match client provider")
        binding = client.grant_binding
        self.client_id = binding.client_id
        self.client_id_hash = hash_client_id(binding.client_id)
        self.client_auth_method = binding.auth_method
        self.resource = resource

    @property
    def resources(self) -> tuple[str, ...]:
        """Resources the grant is restricted to, empty when it is not restricted"""
        return split_resources(self.resource)

    @property
    def is_client_bound(self) -> bool:
        """False for rows issued before grants recorded their client"""
        return self.client_id is not None

    @property
    def grant_binding(self) -> ClientGrantBinding | None:
        """Client binding recorded on this grant, None for rows without one"""
        if self.client_id is None:
            return None
        return ClientGrantBinding(
            client_id=self.client_id,
            auth_method=self.client_auth_method or "",
        )

    @property
    def bound_client_id(self) -> str:
        """Client identifier this grant was issued to. Rows without a binding belong to
        their provider's registered client."""
        if self.client_id is not None:
            return self.client_id
        return self.provider.client_id  # type: ignore[attr-defined]

    def is_bound_to(self, client: OAuthClientContext) -> bool:
        """Check whether `client` may use this grant"""
        if self.provider_id != client.provider.pk:
            return False
        binding = self.grant_binding
        if binding is None:
            return client.is_registered_client
        return client.matches_grant_binding(binding)

    def is_bound_to_registered_client(self) -> bool:
        """Check whether this grant belongs to its provider's own registered client"""
        if self.client_id is None:
            return True
        return self.client_id == self.provider.client_id  # type: ignore[attr-defined]

    @staticmethod
    def bound_to_q(client: OAuthClientContext) -> models.Q:
        """Filter for grants which may belong to `client`. Narrows by the indexed client
        hash; results must be verified with `is_bound_to()`."""
        query = models.Q(
            client_id_hash=hash_client_id(client.client_id), client_id=client.client_id
        )
        if client.is_registered_client:
            query |= models.Q(client_id__isnull=True)
        return models.Q(provider=client.provider) & query

    @staticmethod
    def registered_client_q() -> models.Q:
        """Filter for grants which belong to their provider's own registered client"""
        return models.Q(client_id__isnull=True) | models.Q(
            client_id=models.F("provider__client_id")
        )


class BaseGrantModel(ClientBoundModel):
    """Base Model for all grants"""

    provider = models.ForeignKey(OAuth2Provider, on_delete=models.CASCADE)
    user = models.ForeignKey(User, verbose_name=_("User"), on_delete=models.CASCADE)
    revoked = models.BooleanField(default=False)
    _scope = models.TextField(default="", verbose_name=_("Scopes"))
    auth_time = models.DateTimeField(verbose_name="Authentication time")
    session = models.ForeignKey(
        AuthenticatedSession, null=True, on_delete=models.CASCADE, default=None
    )
    # RFC 8693 §4.1 delegation: set when this grant was obtained via a token-exchange
    # request presenting an `actor_token` (e.g. an Actor's own API token) alongside the
    # `subject_token` -- `user` above stays the subject (unchanged), `actor` records who
    # is actually exercising the token, and is mirrored into the issued token's `act` claim.
    actor = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        related_name="actor_for_%(class)ss",
        null=True,
        blank=True,
        default=None,
    )

    class Meta:
        abstract = True

    @property
    def scope(self) -> list[str]:
        """Return scopes as list of strings"""
        return self._scope.split()

    @scope.setter
    def scope(self, value):
        self._scope = " ".join(value)


class AuthorizationCode(InternallyManagedMixin, SerializerModel, ExpiringModel, BaseGrantModel):
    """OAuth2 Authorization Code"""

    code = models.CharField(max_length=255, unique=True, verbose_name=_("Code"))
    nonce = models.TextField(null=True, default=None, verbose_name=_("Nonce"))
    code_challenge = models.CharField(max_length=255, null=True, verbose_name=_("Code Challenge"))
    code_challenge_method = models.CharField(
        max_length=255, null=True, verbose_name=_("Code Challenge Method")
    )
    dpop_jkt = models.CharField(
        max_length=255, null=True, default=None, verbose_name=_("DPoP JWK Thumbprint")
    )
    # Redirect URI the code was authorized for, where one was used
    redirect_uri = models.TextField(null=True, default=None, verbose_name=_("Redirect URI"))

    class Meta:
        verbose_name = _("Authorization Code")
        verbose_name_plural = _("Authorization Codes")
        indexes = ExpiringModel.Meta.indexes + [
            models.Index(fields=["provider", "client_id_hash"]),
        ]

    def __str__(self):
        return f"Authorization code for {self.provider_id} for user {self.user_id}"

    def bind_client(
        self,
        client: OAuthClientContext,
        *,
        resource: str | None = None,
        redirect_uri: str | None = None,
    ) -> None:
        super().bind_client(client, resource=resource)
        self.redirect_uri = redirect_uri

    @property
    def serializer(self) -> Serializer:
        return ExpiringBaseGrantModelSerializer

    @property
    def c_hash(self) -> str:
        """https://openid.net/specs/openid-connect-core-1_0.html#HybridIDToken"""
        return self.provider.token_hash(self.code)


class AccessToken(InternallyManagedMixin, SerializerModel, ExpiringModel, BaseGrantModel):
    """OAuth2 access token, non-opaque using a JWT as identifier"""

    token = models.TextField()
    _id_token = models.TextField()
    # Family of the refresh token issued alongside this token, so the access tokens are revoked
    # together with the refresh tokens when reuse is detected
    family = models.UUIDField(null=True, default=None)

    class Meta:
        indexes = ExpiringModel.Meta.indexes + [
            HashIndex(fields=["token"]),
            # Most access tokens have no family (no refresh token was issued), so only index the
            # ones that do. This keeps the index small and cheap to maintain on insert
            models.Index(
                fields=["family"],
                name="authentik_p_at_family_idx",
                condition=Q(family__isnull=False),
            ),
            models.Index(fields=["provider", "client_id_hash"]),
        ]
        verbose_name = _("OAuth2 Access Token")
        verbose_name_plural = _("OAuth2 Access Tokens")

    def __str__(self):
        return f"Access Token for {self.provider_id} for user {self.user_id}"

    @property
    def id_token(self) -> IDToken:
        """Load ID Token from json"""
        raw_token = json.loads(self._id_token)
        return from_dict(IDToken, raw_token)

    @id_token.setter
    def id_token(self, value: IDToken):
        self.token = value.to_access_token(self.provider, self)
        self._id_token = json.dumps(asdict(value))

    @property
    def at_hash(self) -> str:
        """https://openid.net/specs/openid-connect-core-1_0.html#CodeIDToken"""
        return self.provider.token_hash(self.token)

    @property
    def serializer(self) -> Serializer:
        return TokenModelSerializer


class RefreshToken(InternallyManagedMixin, SerializerModel, ExpiringModel, BaseGrantModel):
    """OAuth2 Refresh Token, opaque. Tokens are looked up by their hash, see `token`."""

    # Plaintext token column from before refresh tokens were hashed at rest. It is still written,
    # as the previous authentik version looks tokens up by it: during a rolling upgrade or after
    # a rollback, that version must be able to find tokens issued by this one, and must never
    # find a token with no plaintext when it looks up a missing token (`token=None`). A future
    # release will stop writing it, then remove it. Until then, it is also the lookup fallback
    # for tokens issued by an older version, which have no hash.
    legacy_token = models.TextField(db_column="token", null=True, default=None)
    # Tokens issued by an older version have no hash until they are next saved
    token_hash = models.TextField(null=True, default=None)
    # All refresh tokens rotated from the same authorization share a family, so that reuse of a
    # rotated token can revoke the whole chain (RFC 9700 Section 4.14.2). Tokens issued by an
    # older version have no family until they are refreshed.
    family = models.UUIDField(null=True, default=uuid4)
    rotated_at = models.DateTimeField(null=True, default=None)
    _id_token = models.TextField(verbose_name=_("ID Token"))
    dpop_jkt = models.CharField(
        max_length=255, null=True, default=None, verbose_name=_("DPoP JWK Thumbprint")
    )
    # Shadow the `session` field from `BaseGrantModel` as we want refresh tokens to persist even
    # when the session is terminated.
    session = models.ForeignKey(
        AuthenticatedSession, null=True, on_delete=models.SET_DEFAULT, default=None
    )

    _raw_token: str | None = None

    class Meta:
        indexes = ExpiringModel.Meta.indexes + [
            HashIndex(fields=["legacy_token"]),
            HashIndex(fields=["token_hash"]),
            # Tokens issued by an older version have no family, only index the ones that do
            models.Index(
                fields=["family"],
                name="authentik_p_rt_family_idx",
                condition=Q(family__isnull=False),
            ),
            models.Index(fields=["provider", "client_id_hash"]),
        ]
        verbose_name = _("OAuth2 Refresh Token")
        verbose_name_plural = _("OAuth2 Refresh Tokens")

    def __str__(self):
        return f"Refresh Token for {self.provider_id} for user {self.user_id}"

    def save(self, *args, **kwargs):
        if not self.token_hash:
            if self.legacy_token:
                # Issued by an older version, hash it so lookups don't need the fallback
                self.token_hash = hash_refresh_token(self.legacy_token)
            else:
                self.token = generate_client_secret()
        return super().save(*args, **kwargs)

    @property
    def token(self) -> str | None:
        """The raw token value. Only set on a token created in this process (to return it to
        the client), never on one loaded from the database, which is looked up by its hash."""
        return self._raw_token

    @token.setter
    def token(self, value: str | None):
        self._raw_token = value
        self.token_hash = hash_refresh_token(value) if value else None
        # Still written for the previous version, see `legacy_token`
        self.legacy_token = value

    @staticmethod
    def token_query(raw: str | None) -> Q:
        """Query matching the refresh token with the raw value `raw`"""
        if not raw:
            # Never fall through to `legacy_token=None`, which matches every hashed token
            return Q(pk__in=[])
        return Q(token_hash=hash_refresh_token(raw)) | Q(legacy_token=raw)

    @staticmethod
    def lock_family(family: UUID) -> None:
        """Lock the family `family` until the current transaction ends. Refreshing a token
        (which may issue tokens of its family), revoking a family on reuse and revoking it via
        RFC 7009 hold this lock while doing so.

        Revoking a family is an UPDATE of its tokens, and an UPDATE can't see a token inserted
        by a concurrent transaction which hasn't committed yet. Without the lock, a token issued
        concurrently (by a rotation, or within the reuse grace period) would escape the
        revocation. With it, the revocation waits until that token is committed, or the request
        issuing it waits until the revocation is committed and then sees it.

        Deleting tokens by user, session or expiry doesn't take the lock. A refresh racing with
        such a deletion either fails because its token is gone, or issues tokens which the
        deletion doesn't see."""
        if not family:
            # Every token without a family would share this lock
            raise ValueError("Tokens without a family can't be locked")
        if not connection.in_atomic_block:
            # Outside of a transaction the lock would be released immediately
            raise TransactionManagementError(
                "Refresh token families can only be locked in a transaction"
            )
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                [f"authentik_providers_oauth2.refreshtoken.family:{family}"],
            )

    def start_family(self) -> None:
        """Start a family for a token issued before refresh token families existed, and hash it.
        Concurrent requests presenting the same token may race here, so only the first one sets
        the family, and all of them use that one. Raises `DoesNotExist` when the token has been
        deleted.

        Includes expired tokens, so that a token which expired since it was loaded still gets
        its family: `refresh_from_db` would load it anyway, and a caller filtering by its unset
        family would match every token without a family."""
        if self.family:
            return
        update: dict[str, Any] = {"family": uuid4()}
        if not self.token_hash and self.legacy_token:
            update["token_hash"] = hash_refresh_token(self.legacy_token)
        RefreshToken.objects.including_expired().filter(pk=self.pk, family__isnull=True).update(
            **update
        )
        self.refresh_from_db(fields=["family", "token_hash"])

    def consume(self, now: datetime) -> bool:
        """Rotate this token: mark it as revoked, keeping it so its reuse can be detected.

        Called with the family locked (see `lock_family`). It is still a single conditional
        update, so that it fails rather than issuing a second successor when the token was
        changed by something which doesn't hold the lock (such as the previous version during a
        rolling upgrade). Then it returns False, and the request must be treated as reuse."""
        consumed = (
            RefreshToken.objects.including_expired()
            .filter(pk=self.pk, revoked=False)
            .update(revoked=True, rotated_at=now)
            == 1
        )
        if consumed:
            self.revoked = True
            self.rotated_at = now
        return consumed

    def claim_reuse_grace(self, rotated_after: datetime) -> bool:
        """Check whether this rotated token may be used again within the reuse grace period,
        because it is the most recently rotated token of a family which still has an active
        token, and it was rotated after `rotated_after`.

        Called with the family locked (see `lock_family`), so that the token issued within the
        grace period can't escape a concurrent revocation of the family. The rotation time is
        kept, so that repeated reuse can't extend the grace period."""
        if not self.family:
            # Never compare with `family=None`, which would match every token without a family
            return False
        family = RefreshToken.objects.filter(family=OuterRef("family"))
        return (
            RefreshToken.objects.including_expired()
            .filter(
                pk=self.pk,
                revoked=True,
                rotated_at__gt=rotated_after,
            )
            .filter(
                # Another token was rotated since, so this one isn't the most recently rotated
                ~Exists(family.filter(rotated_at__gt=OuterRef("rotated_at"))),
                # The family has been revoked (or its active token revoked via RFC 7009)
                Exists(family.filter(revoked=False)),
            )
            .update(rotated_at=F("rotated_at"))
            == 1
        )

    def revoke_family(self) -> None:
        """Revoke all refresh and access tokens of this token's family, when reuse of a rotated
        token is detected. The refresh tokens are kept, so that their reuse is still detected."""
        self.revoked = True
        with transaction.atomic():
            if not self.family:
                # Never filter by `family=None`, which would match every token without a family
                RefreshToken.objects.filter(pk=self.pk).update(revoked=True)
                return
            self.lock_family(self.family)
            RefreshToken.objects.including_expired().filter(
                family=self.family, revoked=False
            ).update(revoked=True)
            # Deleted rather than marked as revoked: not everything which accepts access tokens
            # checks `revoked` (API authentication, DCR, the endpoint agent, JWT federation)
            AccessToken.objects.including_expired().filter(family=self.family).delete()

    def delete_family(self) -> None:
        """Delete all refresh and access tokens of this token's family, when it is revoked by
        the client (RFC 7009 Section 2.1). This includes the other tokens issued for retries
        within the reuse grace period, which the client may not know about."""
        with transaction.atomic():
            if not self.family:
                # Issued before refresh token families existed. Start its family like a refresh
                # does, so that a concurrent refresh of this token (which may already have
                # started it, and be issuing tokens of it) is serialized with this through the
                # family's lock
                try:
                    self.start_family()
                except RefreshToken.DoesNotExist:
                    return
            if not self.family:
                # Never filter by `family=None`, which would match every token without a family
                return
            self.lock_family(self.family)
            AccessToken.objects.including_expired().filter(family=self.family).delete()
            RefreshToken.objects.including_expired().filter(family=self.family).delete()

    @property
    def id_token(self) -> IDToken:
        """Load ID Token from json"""
        raw_token = json.loads(self._id_token)
        return from_dict(IDToken, raw_token)

    @id_token.setter
    def id_token(self, value: IDToken):
        self._id_token = json.dumps(asdict(value))

    @property
    def serializer(self) -> Serializer:
        return TokenModelSerializer


class OAuth2SessionLogin(InternallyManagedMixin, models.Model):
    """Record of providers the user has logged in to this session. required for
    front/backchannel logout because tokens can expire before the RP's session ends.

    Only logins of a provider's registered client are recorded, as its configured logout
    URI is the only one front- and backchannel logout can be sent to; other clients of the
    same provider never receive logout.

    https://openid.net/specs/openid-connect-frontchannel-1_0.html#OPLogout
    https://openid.net/specs/openid-connect-backchannel-1_0.html#Tracking"""

    session = models.ForeignKey(AuthenticatedSession, on_delete=models.CASCADE)
    provider = models.ForeignKey(OAuth2Provider, on_delete=models.CASCADE)
    # Stored as issued to the RP, as the issuer can't be resolved without a request and the
    # provider's `sub_mode` might change during the lifetime of the session.
    iss = models.TextField()
    sub = models.TextField()

    class Meta:
        verbose_name = _("OAuth2 Session Login")
        verbose_name_plural = _("OAuth2 Session Logins")
        constraints = [
            models.UniqueConstraint(
                fields=("session", "provider"), name="oauth2_session_login_unique"
            ),
        ]

    def __str__(self):
        return f"Session Login for {self.provider_id} for session {self.session_id}"

    @classmethod
    def record(cls, token: BaseGrantModel, id_token: IDToken) -> None:
        """Remember that the provider of `token` has been issued `id_token` for its session,
        if `token` was issued to the provider's registered client"""
        if not token.session_id:
            return
        if not token.is_bound_to_registered_client():
            return
        cls.objects.update_or_create(
            session_id=token.session_id,
            provider=token.provider,
            defaults={"iss": id_token.iss, "sub": id_token.effective_sub},
        )


class DeviceToken(InternallyManagedMixin, ExpiringModel, ClientBoundModel):
    """Temporary device token for OAuth device flow"""

    user = models.ForeignKey(
        "authentik_core.User", default=None, on_delete=models.CASCADE, null=True
    )
    provider = models.ForeignKey(OAuth2Provider, on_delete=models.CASCADE)
    device_code = models.TextField(default=generate_key)
    user_code = models.TextField(default=generate_code_fixed_length)
    _scope = models.TextField(default="", verbose_name=_("Scopes"))
    dpop_jkt = models.CharField(
        max_length=255, null=True, default=None, verbose_name=_("DPoP JWK Thumbprint")
    )
    session = models.ForeignKey(
        AuthenticatedSession, null=True, on_delete=models.SET_DEFAULT, default=None
    )

    class Meta:
        verbose_name = _("Device Token")
        verbose_name_plural = _("Device Tokens")
        indexes = ExpiringModel.Meta.indexes + [
            models.Index(fields=["provider", "client_id_hash"]),
        ]

    def __str__(self):
        return f"Device Token for {self.provider_id}"

    @property
    def scope(self) -> list[str]:
        """Return scopes as list of strings"""
        return self._scope.split()

    @scope.setter
    def scope(self, value):
        self._scope = " ".join(value)


class OAuth2DynamicClientRegistration(SerializerModel, PolicyBindingModel):
    """Configuration for Dynamic Client Registration (RFC 7591) on an OAuth2Provider."""

    provider = models.OneToOneField(
        OAuth2Provider,
        on_delete=models.CASCADE,
        related_name="dcr_configuration",
        verbose_name=_("Provider"),
    )

    default_application_group = models.TextField(
        blank=True,
        default="",
        verbose_name=_("Default application group"),
        help_text=_("Group to assign to automatically created applications."),
    )

    override_authorization_flow = models.ForeignKey(
        "authentik_flows.Flow",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Override authorization flow"),
        help_text=_("Authorization flow applied to dynamically registered clients."),
        related_name="dcr_override_authorization_flow",
    )
    override_invalidation_flow = models.ForeignKey(
        "authentik_flows.Flow",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        verbose_name=_("Override invalidation flow"),
        related_name="dcr_override_invalidation_flow",
    )
    override_property_mappings = models.ManyToManyField(
        ScopeMapping,
        blank=True,
        verbose_name=_("Override property mappings"),
        help_text=_("Scope mappings applied to dynamically registered clients."),
        through="DynamicClientRegistrationPropertyMapping",
    )

    access_token_validity = models.TextField(
        default="hours=1",
        validators=[timedelta_string_validator],
        verbose_name=_("Access token validity"),
        help_text=_(
            "Maximum access token validity for registered clients "
            "(Format: hours=1;minutes=2;seconds=3)."
        ),
    )
    refresh_token_validity = models.TextField(
        default="days=30",
        validators=[timedelta_string_validator],
        verbose_name=_("Refresh token validity"),
        help_text=_(
            "Maximum refresh token validity for registered clients "
            "(Format: hours=1;minutes=2;seconds=3)."
        ),
    )

    allowed_grant_types = ArrayField(
        models.TextField(choices=GrantType.choices),
        default=list,
        blank=True,
        verbose_name=_("Allowed grant types"),
        help_text=_("If empty, all grant types are allowed."),
    )

    @property
    def serializer(self) -> type[Serializer]:
        return OAuth2DynamicClientRegistrationSerializer

    def __str__(self):
        return f"DCR Configuration for {self.provider_id}"

    class Meta:
        verbose_name = _("OAuth2 Dynamic Client Registration")
        verbose_name_plural = _("OAuth2 Dynamic Client Registrations")


class DynamicClientRegistrationPropertyMapping(SimpleThroughModel):
    property_mapping = models.ForeignKey(ScopeMapping, on_delete=models.CASCADE)
    dynamic_client_registration = models.ForeignKey(
        OAuth2DynamicClientRegistration, on_delete=models.CASCADE
    )

    class Meta:
        unique_together = (("property_mapping", "dynamic_client_registration"),)
        verbose_name = _("Dynamic Client Registration Property Mapping")
        verbose_name_plural = _("Dynamic Client Registration Property Mappings")

    def __str__(self):
        return (
            "DynamicClientRegistrationPropertyMapping for DCR "
            f"{self.dynamic_client_registration_id} and PropertyMapping "
            f"{self.property_mapping_id}."
        )
