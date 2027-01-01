"""Short-lived TLS identities for the RFC 8705 endpoint and proxy tests."""

from base64 import b64encode, urlsafe_b64encode
from contextlib import contextmanager
from datetime import timedelta
from unittest.mock import PropertyMock, patch
from urllib.parse import quote, quote_plus

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding
from django.utils import timezone
from jwt.algorithms import ECAlgorithm

from authentik.enterprise.providers.oauth2.mtls import PROXY_SECRET_HEADER, SOURCE_HEADER
from authentik.lib.config import CONFIG

PROXY_SECRET = "test-proxy-secret-0123456789abcdef"


@contextmanager
def header_source():
    """Read certificates from SSL-Client-Cert, sent by a proxy that knows the secret."""
    with (
        CONFIG.patch("oauth2.mtls_certificate_source", SOURCE_HEADER),
        CONFIG.patch("oauth2.mtls_proxy_secret", PROXY_SECRET),
    ):
        yield


def issue_certificate(
    name,
    issuer=None,
    *,
    authority=False,
    names=(),
    not_valid_before=None,
    not_valid_after=None,
):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name.from_rfc4514_string(f"CN={name}")
    issuer_key, issuer_name = (issuer[0], issuer[1].subject) if issuer else (key, subject)
    now = timezone.now()
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer_name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(not_valid_before or now - timedelta(days=1))
        .not_valid_after(not_valid_after or now + timedelta(days=2))
        .add_extension(x509.BasicConstraints(ca=authority, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(True, False, False, False, False, authority, authority, False, False),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer_key.public_key()),
            critical=False,
        )
    )
    if names:
        builder = builder.add_extension(x509.SubjectAlternativeName(names), critical=False)
    return key, builder.sign(issuer_key, hashes.SHA256())


def as_jwks(cert):
    jwk = ECAlgorithm.to_jwk(cert.public_key(), as_dict=True)
    jwk["x5c"] = [b64encode(cert.public_bytes(Encoding.DER)).decode()]
    return {"keys": [jwk]}


def thumbprint(cert):
    """RFC 8705 §3.1 x5t#S256 of a certificate."""
    return urlsafe_b64encode(cert.fingerprint(hashes.SHA256())).rstrip(b"=").decode()


def tls_peer_headers(*chain):
    """Headers the router sets after a TLS handshake with this chain, leaf first."""
    return {
        "X-Authentik-TLS-Peer": "1",
        "X-Forwarded-Client-Cert": ",".join(
            "Cert=" + quote_plus(cert.public_bytes(Encoding.PEM)) for cert in chain
        ),
    }


def proxy_headers(cert, secret=PROXY_SECRET):
    """The headers nginx sets from $ssl_client_escaped_cert and the configured proxy secret."""
    headers = {"SSL-Client-Cert": quote(cert.public_bytes(Encoding.PEM), safe="")}
    if secret is not None:
        headers[PROXY_SECRET_HEADER] = secret
    return headers


def certificate_headers(cert):
    """Headers carrying `cert` from the configured certificate source."""
    if CONFIG.get("oauth2.mtls_certificate_source") == SOURCE_HEADER:
        return proxy_headers(cert)
    return tls_peer_headers(cert)


def enterprise_license():
    """Treat the instance as licensed, which configuring mutual TLS requires. Use as a decorator
    or context manager."""
    return patch(
        "authentik.enterprise.models.LicenseUsageStatus.is_valid",
        PropertyMock(return_value=True),
    )
