"""webauthn utils"""

from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import validate_domain_name
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from authentik.stages.authenticator_webauthn.models import WebAuthnRPConfig

HTTPS_DEFAULT_PORT = 443


def validate_webauthn_origin(value: str) -> None:
    """Reject ambiguous configuration; the WebAuthn library matches origins exactly."""
    if not value or value == "null" or "*" in value or any(char.isspace() for char in value):
        raise ValidationError(
            _(
                "Enter a non-empty origin without whitespace or wildcards. "
                "The value 'null' is not allowed."
            )
        )


def validate_related_origin(value: str) -> None:
    """Related origins are compared exactly against the origin the browser serializes:
    `https://`, a lowercase ASCII domain name and a port only when it isn't 443."""
    if not value.isascii():
        raise ValidationError(
            _(
                "Enter internationalized domain names in their punycode (xn--) form, which is "
                "how browsers send them."
            )
        )
    try:
        parsed = urlsplit(value)
        port = parsed.port
        validate_domain_name(parsed.hostname or "")
    except ValueError, ValidationError:
        valid = False
    else:
        canonical = f"https://{parsed.hostname}"
        if port and port != HTTPS_DEFAULT_PORT:
            canonical += f":{port}"
        valid = parsed.scheme == "https" and value == canonical
    if not valid:
        raise ValidationError(
            _(
                "Enter an origin such as https://login.example.net: https, a lowercase domain "
                "name, and no path, wildcard or default port."
            )
        )


def related_origin_for_domain(domain: str) -> str | None:
    """The origin a browser sends on a brand's `domain`, a host with an optional port, or None
    when that origin can't be a related origin"""
    origin = f"https://{domain.lower()}"
    try:
        validate_related_origin(origin)
    except ValidationError:
        return None
    return origin


REQUEST_KEY_RP_CONFIG = "_authentik_webauthn_rp_config"


def get_rp_config(request: HttpRequest) -> WebAuthnRPConfig | None:
    """Get the WebAuthn RP config of the request's brand, but only when the request's host is
    exactly the brand's domain.

    The origin a ceremony is verified against is built from the request's host, which the client
    chooses. A brand also matches subdomains of its domain, and the default brand matches every
    host, so using the config on those hosts would let a page on any of them, such as a subdomain
    serving user content, request an assertion for the shared RP ID and relay it to authentik.
    On a brand's own domain, the origin is one an administrator configured.

    The brand's domain and config are read from the database rather than from the cached brand,
    so changes apply immediately. The result is memoized on the request."""
    from authentik.stages.authenticator_webauthn.models import WebAuthnRPConfig

    if hasattr(request, REQUEST_KEY_RP_CONFIG):
        return getattr(request, REQUEST_KEY_RP_CONFIG)
    config = None
    brand_pk = getattr(getattr(request, "brand", None), "pk", None)
    if brand_pk:
        config = WebAuthnRPConfig.objects.filter(
            brands__pk=brand_pk, brands__domain__iexact=request.get_host()
        ).first()
    setattr(request, REQUEST_KEY_RP_CONFIG, config)
    return config


def get_request_host(request: HttpRequest) -> str:
    """Get hostname from http request, without port"""
    host = request.get_host()
    if ":" in host:
        return host.split(":")[0]
    return host


def get_rp_id(request: HttpRequest) -> str:
    """Get the WebAuthn RP ID for the request: the RP ID of the brand's WebAuthn RP config on the
    brand's own domain (see `get_rp_config`), otherwise the request's hostname."""
    host = get_request_host(request)
    config = get_rp_config(request)
    # Brand validation keeps the brand's domain under the RP ID or among its related origins.
    # Check again in case the data bypassed it, as the browser would reject the RP ID.
    if config and (
        config.is_valid_rp_id_for(host) or config.is_related_origin(get_origin(request))
    ):
        return config.rp_id
    return host


def get_origin(request: HttpRequest) -> str:
    """Return Origin by building an absolute URL and removing the
    trailing slash"""
    full_url = request.build_absolute_uri("/")
    return full_url[:-1]


def get_expected_origins(request: HttpRequest, additional_origins: list[str]) -> list[str]:
    """Retain the request origin and add explicitly trusted ceremony origins."""
    return list(dict.fromkeys([get_origin(request), *additional_origins]))
