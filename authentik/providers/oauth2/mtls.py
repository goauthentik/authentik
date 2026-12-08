"""RFC 8705 client authentication and certificate-bound tokens."""

from base64 import b64decode, urlsafe_b64encode
from hmac import compare_digest
from ipaddress import ip_address
from urllib.parse import unquote_to_bytes

from cryptography import x509
from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives.hashes import SHA256
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from cryptography.x509.verification import (
    Criticality,
    ExtensionPolicy,
    PolicyBuilder,
    Store,
    VerificationError,
)
from django.http import HttpRequest
from jwt import PyJWTError
from structlog.stdlib import get_logger

from authentik.lib.config import CONFIG
from authentik.lib.jwt_mldsa import key_from_jwk

LOGGER = get_logger()

# Where client certificates come from (`oauth2.mtls_certificate_source`).
SOURCE_TLS = "tls"
SOURCE_HEADER = "header"

# The proxy sends `oauth2.mtls_proxy_secret` in this header alongside SSL-Client-Cert.
PROXY_SECRET_HEADER = "X-Authentik-Proxy-Secret"
PROXY_SECRET_MIN_LENGTH = 32

PKI = "tls_client_auth"
SELF_SIGNED = "self_signed_tls_client_auth"
SUBJECT_DN = "tls_client_auth_subject_dn"
SAN_TYPES = {
    "tls_client_auth_san_dns": x509.DNSName,
    "tls_client_auth_san_uri": x509.UniformResourceIdentifier,
    "tls_client_auth_san_ip": x509.IPAddress,
    "tls_client_auth_san_email": x509.RFC822Name,
}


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
    """
    source = CONFIG.get("oauth2.mtls_certificate_source")
    try:
        if source == SOURCE_TLS:
            if request.headers.get("X-Authentik-TLS-Peer") != "1":
                return []
            chain = []
            for entry in request.headers.get("X-Forwarded-Client-Cert", "").split(","):
                prefix, _, value = entry.partition("=")
                if prefix != "Cert":
                    return []
                chain.append(
                    x509.load_pem_x509_certificate(unquote_to_bytes(value.replace("+", " ")))
                )
            return chain
        if source == SOURCE_HEADER:
            raw = request.headers.get("SSL-Client-Cert", "")
            if not raw or not _sent_by_proxy(request) or "," in raw:
                return []
            leaves = x509.load_pem_x509_certificates(unquote_to_bytes(raw))
            return leaves if len(leaves) == 1 else []
    except ValueError:
        return []
    return []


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
    header source needs the proxy secret.
    """
    source = CONFIG.get("oauth2.mtls_certificate_source")
    if source == SOURCE_HEADER:
        return [PKI, SELF_SIGNED] if proxy_secret() else []
    if source == SOURCE_TLS:
        return [PKI]
    return []


def client_certificate_thumbprint(request: HttpRequest) -> str | None:
    certificates = client_certificates(request)
    if not certificates:
        return None
    digest = certificates[0].fingerprint(SHA256())
    return urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def certificate_matches(request: HttpRequest | None, expected: str | None) -> bool:
    return expected is None or (
        request is not None and expected == client_certificate_thumbprint(request)
    )


def registered_certificates(jwks: dict) -> list[x509.Certificate]:
    """Validate the public key and x5c leaf together (RFC 8705 §2.2.2)."""
    if not isinstance(jwks, dict) or not isinstance(jwks.get("keys"), list):
        raise ValueError("Expected a JSON Web Key Set.")
    certificates = []
    for jwk in jwks["keys"]:
        if not isinstance(jwk, dict) or any(
            k in jwk for k in ("d", "k", "p", "q", "dp", "dq", "qi", "oth", "priv")
        ):
            raise ValueError("Expected a public JWK.")
        if "x5c" not in jwk:
            continue
        try:
            chain = jwk["x5c"]
            if not isinstance(chain, list) or not chain or not isinstance(chain[0], str):
                raise ValueError
            cert = x509.load_der_x509_certificate(b64decode(chain[0], validate=True))
            key, _ = key_from_jwk(jwk)
            if key.public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo) != (
                cert.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
            ):
                raise ValueError
        except AttributeError, TypeError, ValueError, KeyError, PyJWTError, UnsupportedAlgorithm:
            raise ValueError("Invalid JWK or mismatched x5c certificate.") from None
        certificates.append(cert)
    if not certificates:
        raise ValueError("At least one x5c certificate is required.")
    return certificates


def jwks_source(uri):
    """Use the admin-approved HTTPS sources and their regularly refreshed JWKS cache."""
    from authentik.sources.oauth.models import OAuthSource

    if not isinstance(uri, str) or not uri.startswith("https://"):
        return None
    return OAuthSource.objects.filter(enabled=True, oidc_jwks_url=uri).order_by("pk").first()


def validate_client_metadata(metadata: dict) -> None:
    if not isinstance(metadata, dict):
        raise ValueError("Expected a client metadata object.")
    if not metadata:
        return
    method = metadata.get("token_endpoint_auth_method")
    keys = set(metadata) - {"token_endpoint_auth_method"}
    if method == PKI and len(keys) == 1 and keys <= {SUBJECT_DN, *SAN_TYPES}:
        name = next(iter(keys))
        value = metadata[name]
        if not isinstance(value, str) or not value:
            raise ValueError("The certificate subject must be a nonempty string.")
        if name == SUBJECT_DN:
            x509.Name.from_rfc4514_string(value)
        if name == "tls_client_auth_san_ip":
            ip_address(value)
        return
    if method == SELF_SIGNED and keys == {"jwks"}:
        registered_certificates(metadata["jwks"])
        return
    if method == SELF_SIGNED and keys == {"jwks_uri"} and jwks_source(metadata["jwks_uri"]):
        return
    raise ValueError("Specify exactly one PKI subject, or a self-signed JWKS or approved JWKS URI.")


def authenticate_certificate(request: HttpRequest, provider) -> bool:
    """Authenticate the identified client independently of the token-binding option."""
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
            jwks = metadata.get("jwks")
            if "jwks_uri" in metadata:
                source = jwks_source(metadata["jwks_uri"])
                jwks = source.oidc_jwks if source else None
            return leaf in registered_certificates(jwks)
        if method != PKI:
            return False
        roots = [pair.certificate for pair in provider.mtls_trusted_cas.all()]
        verifier = (
            PolicyBuilder()
            .store(Store(roots))
            .extension_policies(
                ca_policy=ExtensionPolicy.webpki_defaults_ca(),
                ee_policy=ExtensionPolicy.webpki_defaults_ee().may_be_present(
                    x509.SubjectAlternativeName, Criticality.AGNOSTIC, None
                ),
            )
            .build_client_verifier()
        )
        verifier.verify(leaf, intermediates)
        if SUBJECT_DN in metadata:
            return leaf.subject == x509.Name.from_rfc4514_string(metadata[SUBJECT_DN])
        names = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        for name, cls in SAN_TYPES.items():
            if name in metadata:
                expected = metadata[name]
                values = names.get_values_for_type(cls)
                if cls is x509.IPAddress:
                    return ip_address(expected) in values
                if cls is x509.DNSName:
                    return expected.lower() in [value.lower() for value in values]
                return expected in values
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
