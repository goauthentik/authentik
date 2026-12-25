"""RFC 8705 mutual TLS, an enterprise feature: the functions core calls.

The implementation lives in `authentik.enterprise.providers.oauth2.mtls`. Without it, every
function here fails closed: certificate client authentication fails, certificate-bound tokens
are rejected, and no certificate methods are offered.

The license is checked when mutual TLS is configured, not here, so the binding of existing
tokens is still enforced after a license expires.
"""

from functools import cache
from importlib import import_module

from django.http import HttpRequest
from structlog.stdlib import get_logger

lazy from authentik.enterprise.providers.oauth2 import mtls as enterprise
lazy from authentik.providers.oauth2.models import OAuth2Provider

LOGGER = get_logger()

# Client authentication methods (§2.1 and §2.2).
PKI = "tls_client_auth"
SELF_SIGNED = "self_signed_tls_client_auth"


@cache
def available() -> bool:
    """Whether the enterprise implementation can be imported.

    Checked once per process, so that authentik running without it doesn't retry the import on
    every request."""
    try:
        import_module("authentik.enterprise.providers.oauth2.mtls")
    except ImportError:
        LOGGER.warning("Mutual TLS is unavailable without authentik.enterprise")
        return False
    return True


def supported_auth_methods() -> list[str]:
    """Certificate authentication methods that can work on this server. Empty when certificates
    are disabled."""
    return enterprise.supported_auth_methods() if available() else []


def client_certificate_thumbprint(request: HttpRequest) -> str | None:
    """The `x5t#S256` of the client's certificate (§3.1), or None without one."""
    return enterprise.client_certificate_thumbprint(request) if available() else None


def certificate_matches(request: HttpRequest | None, expected: str | None) -> bool:
    """Whether `request` satisfies a token's certificate binding.

    `expected` is the thumbprint stored with the token. An unbound token (None) always passes.
    A bound token needs a request that presents the same certificate. Without a request, as on
    a websocket, there is no certificate, so a bound token never passes.
    """
    if expected is None:
        return True
    return request is not None and client_certificate_thumbprint(request) == expected


def authenticate_certificate(request: HttpRequest, provider: OAuth2Provider) -> bool:
    """Whether the request authenticates as `provider`'s client by certificate (§2)."""
    return available() and enterprise.authenticate_certificate(request, provider)


def client_registration(metadata: dict, auth_method: str, parent: OAuth2Provider) -> dict:
    """The `mtls_client_metadata` for a client registering through `parent`'s DCR endpoint.

    Raises ValueError if the registration can't use mutual TLS."""
    if not available():
        raise ValueError("Mutual TLS isn't available on this server.")
    return enterprise.client_registration(metadata, auth_method, parent)


def mtls_endpoint_aliases(config: dict) -> dict[str, str]:
    """Discovery's `mtls_endpoint_aliases` (§5), or nothing without a mutual TLS hostname."""
    return enterprise.mtls_endpoint_aliases(config) if available() else {}
