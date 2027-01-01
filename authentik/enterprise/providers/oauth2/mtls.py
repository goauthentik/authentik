"""RFC 8705 client authentication and certificate-bound tokens.

Core calls this through `authentik.providers.oauth2.mtls`, which fails closed without it.
"""

from base64 import b64decode, urlsafe_b64encode
from hmac import compare_digest
from ipaddress import ip_address
from typing import Any
from urllib.parse import SplitResult, unquote_plus, unquote_to_bytes, urlsplit

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.x509.verification import (
    ClientVerifier,
    Criticality,
    ExtensionPolicy,
    PolicyBuilder,
    Store,
    VerificationError,
)
from django.http import HttpRequest
from django.utils import timezone
from jwt import PyJWTError
from structlog.stdlib import get_logger

from authentik.enterprise.license import LicenseKey
from authentik.lib.config import CONFIG
from authentik.lib.jwt_mldsa import key_from_jwk
from authentik.providers.oauth2.mtls import PKI, SELF_SIGNED
from authentik.sources.oauth.models import OAuthSource
lazy from authentik.providers.oauth2.models import OAuth2Provider

LOGGER = get_logger()

# Where client certificates come from (`oauth2.mtls_certificate_source`).
SOURCE_TLS = "tls"
SOURCE_HEADER = "header"

# The proxy sends `oauth2.mtls_proxy_secret` in this header alongside SSL-Client-Cert.
PROXY_SECRET_HEADER = "X-Authentik-Proxy-Secret"
PROXY_SECRET_MIN_LENGTH = 32

LICENSE_REQUIRED = "Enterprise is required to use mutual TLS."

# A PKI client registers exactly one of these to name the certificate identity it owns (§2.1.2).
SUBJECT_DN = "tls_client_auth_subject_dn"
SAN_DNS = "tls_client_auth_san_dns"
SAN_URI = "tls_client_auth_san_uri"
SAN_IP = "tls_client_auth_san_ip"
SAN_EMAIL = "tls_client_auth_san_email"
PKI_IDENTITY_FIELDS = (SUBJECT_DN, SAN_DNS, SAN_URI, SAN_IP, SAN_EMAIL)
# A self-signed client registers its certificates with exactly one of these (§2.2.2).
SELF_SIGNED_IDENTITY_FIELDS = ("jwks", "jwks_uri")

# JWK members that carry private or symmetric key material (RFC 7518 §6, and "priv" for AKP).
PRIVATE_JWK_MEMBERS = ("d", "k", "p", "q", "dp", "dq", "qi", "oth", "priv")


def client_certificates(request: HttpRequest) -> list[x509.Certificate]:
    """The client's certificate chain, leaf first, from the configured source only.

    `tls` reads the chain from a TLS handshake that authentik's router terminated. The router
    removes any incoming X-Authentik-TLS-Peer header and sets it only when it writes
    X-Forwarded-Client-Cert from the handshake, so no request can supply that chain itself.

    `header` reads the leaf that a TLS-terminating proxy sends in SSL-Client-Cert. The router
    removes that header only from peers outside the trusted proxy CIDRs, which by default cover
    every private network, so the request must also carry the proxy secret. This source ignores
    the handshake, which would show a certificate the proxy presents on its own connection to
    authentik rather than the client's.

    Anything malformed counts as no certificate.
    """
    source = CONFIG.get("oauth2.mtls_certificate_source")
    try:
        if source == SOURCE_TLS:
            return _certificates_from_router(request)
        if source == SOURCE_HEADER:
            return _certificate_from_proxy(request)
    except ValueError:
        return []
    return []


def _certificates_from_router(request: HttpRequest) -> list[x509.Certificate]:
    """The handshake chain the router wrote to X-Forwarded-Client-Cert.

    The router writes one `Cert=<form-encoded PEM>` entry per certificate, separated by commas.
    """
    if request.headers.get("X-Authentik-TLS-Peer") != "1":
        return []
    chain = []
    for entry in request.headers.get("X-Forwarded-Client-Cert", "").split(","):
        name, _, value = entry.partition("=")
        if name != "Cert":
            return []
        chain.append(x509.load_pem_x509_certificate(unquote_plus(value).encode("ascii")))
    return chain


def _certificate_from_proxy(request: HttpRequest) -> list[x509.Certificate]:
    """The client's leaf from SSL-Client-Cert, a percent-encoded PEM such as nginx's
    $ssl_client_escaped_cert."""
    raw = request.headers.get("SSL-Client-Cert", "")
    # Repeated headers arrive joined by commas, which a percent-encoded PEM never contains.
    if not raw or not _sent_by_proxy(request) or "," in raw:
        return []
    certificates = x509.load_pem_x509_certificates(unquote_to_bytes(raw))
    # Only the client's own certificate is expected. More than one is ambiguous.
    return certificates if len(certificates) == 1 else []


def proxy_secret() -> str | None:
    """The secret the TLS-terminating proxy must send, or None if it's unset or too short."""
    secret = CONFIG.get("oauth2.mtls_proxy_secret", "")
    if not isinstance(secret, str) or len(secret) < PROXY_SECRET_MIN_LENGTH:
        return None
    return secret


def _sent_by_proxy(request: HttpRequest) -> bool:
    secret = proxy_secret()
    sent = request.headers.get(PROXY_SECRET_HEADER, "")
    if secret and compare_digest(sent.encode(), secret.encode()):
        return True
    LOGGER.warning(
        "Ignoring SSL-Client-Cert without a valid proxy secret",
        header=PROXY_SECRET_HEADER,
        secret_configured=secret is not None,
        secret_sent=bool(sent),
    )
    return False


def supported_auth_methods() -> list[str]:
    """Client authentication methods that can work with the configured certificate source.

    authentik's own TLS listener only accepts client certificates issued by the brand's client
    certificate authorities, so self-signed certificates need a proxy that forwards them. The
    header source needs the proxy secret. An empty list means certificates are disabled.
    """
    source = CONFIG.get("oauth2.mtls_certificate_source")
    if source == SOURCE_HEADER:
        return [PKI, SELF_SIGNED] if proxy_secret() else []
    if source == SOURCE_TLS:
        return [PKI]
    return []


def client_certificate_thumbprint(request: HttpRequest) -> str | None:
    """The `x5t#S256` of the client's leaf certificate (§3.1): the unpadded base64url SHA-256
    of its DER encoding, or None without a certificate."""
    certificates = client_certificates(request)
    if not certificates:
        return None
    digest = certificates[0].fingerprint(SHA256())
    return urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def certificate_matches(request: HttpRequest | None, expected: str | None) -> bool:
    """Whether `request` satisfies a token's certificate binding.

    `expected` is the thumbprint stored with the token. An unbound token (None) always passes.
    A bound token needs a request that presents the same certificate. Without a request, as on
    a websocket, there is no certificate, so a bound token never passes.
    """
    if expected is None:
        return True
    return request is not None and client_certificate_thumbprint(request) == expected


def _public_key_der(key: Any) -> bytes:
    return key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)


def registered_certificates(jwks: dict) -> list[x509.Certificate]:
    """The certificates a self-signed client registered in its JWKS (§2.2.2).

    Each JWK with an `x5c` contributes the first certificate in it, which must carry the JWK's
    own public key (RFC 7517 §4.7). JWKs without `x5c` are skipped. Raises ValueError for
    private key material, malformed keys, or a set without any certificate.
    """
    if not isinstance(jwks, dict) or not isinstance(jwks.get("keys"), list):
        raise ValueError("Expected a JSON Web Key Set.")
    certificates = []
    for jwk in jwks["keys"]:
        if not isinstance(jwk, dict) or any(member in jwk for member in PRIVATE_JWK_MEMBERS):
            raise ValueError("Expected a public JWK.")
        if "x5c" not in jwk:
            continue
        try:
            x5c = jwk["x5c"]
            if not isinstance(x5c, list) or not x5c or not isinstance(x5c[0], str):
                raise ValueError
            certificate = x509.load_der_x509_certificate(b64decode(x5c[0], validate=True))
            key, _ = key_from_jwk(jwk)
            if _public_key_der(key) != _public_key_der(certificate.public_key()):
                raise ValueError
        # The JWK and certificate loaders raise all of these for malformed input.
        except AttributeError, TypeError, ValueError, KeyError, PyJWTError, UnsupportedAlgorithm:
            raise ValueError("Invalid JWK or mismatched x5c certificate.") from None
        certificates.append(certificate)
    if not certificates:
        raise ValueError("At least one x5c certificate is required.")
    return certificates


def jwks_source(uri: object) -> OAuthSource | None:
    """The enabled OAuth source an admin set up for this `jwks_uri`, if any.

    authentik never fetches a client-supplied URL. A self-signed client's `jwks_uri` must be the
    JWKS URL of an OAuth source, whose regularly refreshed key cache is used instead.
    """
    if not isinstance(uri, str) or not uri.startswith("https://"):
        return None
    return OAuthSource.objects.filter(enabled=True, oidc_jwks_url=uri).order_by("pk").first()


def certificate_is_current(cert: x509.Certificate) -> bool:
    """Whether `cert` is within its validity period right now.

    Chain verification checks this for the PKI method. The self-signed method verifies
    nothing, so it has to check the validity the certificate carries itself; without
    this, a decommissioned certificate would keep authenticating forever.
    """
    now = timezone.now()
    return cert.not_valid_before_utc <= now <= cert.not_valid_after_utc


def validate_client_metadata(metadata: dict) -> None:
    """Check a provider's `mtls_client_metadata`, raising ValueError if it's unusable.

    Empty metadata means the client doesn't use certificates. Otherwise it must be exactly one
    of:
    - `tls_client_auth` with one PKI identity field;
    - `self_signed_tls_client_auth` with `jwks`, none of whose certificates have expired;
    - `self_signed_tls_client_auth` with a `jwks_uri` that `jwks_source` approves.
    """
    if not isinstance(metadata, dict):
        raise ValueError("Expected a client metadata object.")
    if not metadata:
        return
    method = metadata.get("token_endpoint_auth_method")
    fields = set(metadata) - {"token_endpoint_auth_method"}
    if method == PKI and len(fields) == 1 and fields <= set(PKI_IDENTITY_FIELDS):
        name = fields.pop()
        value = metadata[name]
        if not isinstance(value, str) or not value:
            raise ValueError("The certificate subject must be a nonempty string.")
        if name == SUBJECT_DN:
            x509.Name.from_rfc4514_string(value)
        if name == SAN_IP:
            ip_address(value)
        return
    if method == SELF_SIGNED and fields == {"jwks"}:
        certificates = registered_certificates(metadata["jwks"])
        # A not-yet-valid certificate may be registered ahead of a rotation, but an
        # expired one is dead on arrival. Authentication re-checks the whole window.
        if any(cert.not_valid_after_utc <= timezone.now() for cert in certificates):
            raise ValueError("The registered certificate has expired.")
        return
    if method == SELF_SIGNED and fields == {"jwks_uri"} and jwks_source(metadata["jwks_uri"]):
        return
    raise ValueError("Specify exactly one PKI subject, or a self-signed JWKS or approved JWKS URI.")


def authenticate_certificate(request: HttpRequest, provider: OAuth2Provider) -> bool:
    """Whether the request authenticates as `provider`'s client by certificate (§2).

    The certificate is the only credential: the client sends `client_id` in the body, and
    neither a client secret nor an Authorization header. This doesn't depend on whether the
    provider binds its tokens to the certificate.
    """
    if (
        request.POST.getlist("client_id") != [provider.client_id]
        or "client_secret" in request.POST
        or request.headers.get("Authorization")
    ):
        return False
    certificates = client_certificates(request)
    if not certificates:
        return False
    leaf, *intermediates = certificates
    metadata = provider.mtls_client_metadata
    try:
        method = metadata["token_endpoint_auth_method"]
        if method == SELF_SIGNED:
            return _authenticate_self_signed(leaf, metadata)
        if method == PKI:
            return _authenticate_pki(leaf, intermediates, provider, metadata)
    # Raised for malformed metadata or certificates, and when the chain doesn't verify.
    except (
        ValueError,
        TypeError,
        KeyError,
        VerificationError,
        x509.ExtensionNotFound,
        x509.UnsupportedGeneralNameType,
        x509.DuplicateExtension,
        UnsupportedAlgorithm,
    ):
        return False
    return False


def _authenticate_self_signed(leaf: x509.Certificate, metadata: dict) -> bool:
    """§2.2: the leaf must be one of the client's registered certificates. Nothing vouches for
    a self-signed certificate, so its validity period is checked here."""
    if "jwks_uri" in metadata:
        source = jwks_source(metadata["jwks_uri"])
        if source is None:
            return False
        jwks = source.oidc_jwks
    else:
        jwks = metadata["jwks"]
    return certificate_is_current(leaf) and leaf in registered_certificates(jwks)


def _authenticate_pki(
    leaf: x509.Certificate,
    intermediates: list[x509.Certificate],
    provider: OAuth2Provider,
    metadata: dict,
) -> bool:
    """§2.1: the chain must verify against the provider's trusted CAs, and the leaf must carry
    the registered identity. Any certificate with that identity works, so clients can renew."""
    roots = [pair.certificate for pair in provider.mtls_trusted_cas.all()]
    # Raises VerificationError, or ValueError without any roots.
    _client_verifier(roots).verify(leaf, intermediates)
    return _has_registered_identity(leaf, metadata)


def _client_verifier(roots: list[x509.Certificate]) -> ClientVerifier:
    """Checks the chain, the validity periods, and the extensions."""
    return (
        PolicyBuilder()
        .store(Store(roots))
        .extension_policies(
            ca_policy=ExtensionPolicy.webpki_defaults_ca(),
            # The web PKI defaults require a SAN, which a client identified by its subject DN
            # doesn't need.
            ee_policy=ExtensionPolicy.webpki_defaults_ee().may_be_present(
                x509.SubjectAlternativeName, Criticality.AGNOSTIC, None
            ),
        )
        .build_client_verifier()
    )


def _has_registered_identity(leaf: x509.Certificate, metadata: dict) -> bool:
    """Compare the leaf with the one registered identity field, using that field's matching
    rule."""
    if SUBJECT_DN in metadata:
        # Compared as parsed names, so formatting differences in the string don't matter.
        return leaf.subject == x509.Name.from_rfc4514_string(metadata[SUBJECT_DN])
    sans = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    if SAN_DNS in metadata:
        # DNS names are case-insensitive.
        dns_names = [name.lower() for name in sans.get_values_for_type(x509.DNSName)]
        return metadata[SAN_DNS].lower() in dns_names
    if SAN_IP in metadata:
        # Compared as addresses, so different spellings of one IPv6 address match.
        return ip_address(metadata[SAN_IP]) in sans.get_values_for_type(x509.IPAddress)
    if SAN_URI in metadata:
        return metadata[SAN_URI] in sans.get_values_for_type(x509.UniformResourceIdentifier)
    if SAN_EMAIL in metadata:
        return metadata[SAN_EMAIL] in sans.get_values_for_type(x509.RFC822Name)
    return False


def client_registration(metadata: dict, auth_method: str, parent: OAuth2Provider) -> dict:
    """The `mtls_client_metadata` for a client registering through `parent`'s DCR endpoint
    (RFC 7591 with RFC 8705 §2.1.2 and §2.2.2 metadata).

    Called for certificate authentication methods and for certificate-bound tokens, which are
    returned as empty metadata for other methods. Raises ValueError if the registration can't
    use them.
    """
    if not LicenseKey.cached_summary().status.is_valid:
        raise ValueError(LICENSE_REQUIRED)
    if auth_method not in (PKI, SELF_SIGNED):
        return {}
    if auth_method not in supported_auth_methods():
        raise ValueError(f"{auth_method} isn't supported by this server.")
    # Keep only the fields that identify the certificate. A tls_client_auth client may also
    # register jwks or jwks_uri for other purposes, such as signed request objects.
    identity = PKI_IDENTITY_FIELDS if auth_method == PKI else SELF_SIGNED_IDENTITY_FIELDS
    mtls = {"token_endpoint_auth_method": auth_method} | {
        key: metadata[key] for key in identity if key in metadata
    }
    validate_client_metadata(mtls)
    if not _parent_supports(auth_method, parent):
        raise ValueError(f"{auth_method} isn't enabled for this registration endpoint.")
    return mtls


def _parent_supports(auth_method: str, parent: OAuth2Provider) -> bool:
    """Certificate clients never receive a client secret, so their tokens are signed with the
    parent's signing key, and a PKI client verifies its chain against the parent's CAs."""
    if not parent.signing_key_id:
        LOGGER.warning("DCR: certificate authentication needs a signing key", provider=parent.name)
        return False
    if auth_method == PKI and not parent.mtls_trusted_cas.exists():
        LOGGER.warning(
            "DCR: tls_client_auth needs trusted certificate authorities", provider=parent.name
        )
        return False
    return True


# Discovery entries a client may also call on the mutual TLS hostname (§5).
MTLS_ENDPOINTS = (
    "token_endpoint",
    "revocation_endpoint",
    "introspection_endpoint",
    "device_authorization_endpoint",
    "registration_endpoint",
    "userinfo_endpoint",
)


def mtls_endpoint_origin() -> SplitResult | None:
    """`oauth2.mtls_endpoint_origin` if it's a bare `https://host[:port]` origin, else None."""
    origin = CONFIG.get("oauth2.mtls_endpoint_origin", "")
    if not origin:
        return None
    parsed = urlsplit(origin)
    if parsed.scheme != "https" or not parsed.hostname:
        return None
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        return None
    if parsed.path.strip("/"):
        return None
    return parsed


def mtls_endpoint_aliases(config: dict) -> dict[str, str]:
    """The discovery endpoints on the dedicated mutual TLS hostname, which serves the same paths
    (§5). Empty without one."""
    origin = mtls_endpoint_origin()
    if origin is None:
        return {}
    return {
        key: origin._replace(path=urlsplit(config[key]).path).geturl()
        for key in MTLS_ENDPOINTS
        if key in config
    }
