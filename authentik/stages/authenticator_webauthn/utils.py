"""webauthn utils"""

from typing import TYPE_CHECKING

from django.core.exceptions import ValidationError
from django.http import HttpRequest
from django.utils.translation import gettext_lazy as _

if TYPE_CHECKING:
    from authentik.stages.authenticator_webauthn.models import WebAuthnRPConfig


def validate_webauthn_origin(value: str) -> None:
    """Reject ambiguous configuration; the WebAuthn library matches origins exactly."""
    if not value or value == "null" or "*" in value or any(char.isspace() for char in value):
        raise ValidationError(
            _(
                "Enter a non-empty origin without whitespace or wildcards. "
                "The value 'null' is not allowed."
            )
        )


def get_rp_config(request: HttpRequest) -> WebAuthnRPConfig | None:
    """Get the WebAuthn RP config of the request's brand. It's read from the database rather
    than through the cached brand, so changes to the config apply immediately."""
    from authentik.stages.authenticator_webauthn.models import WebAuthnRPConfig

    config_id = getattr(getattr(request, "brand", None), "webauthn_rp_config_id", None)
    if not config_id:
        return None
    return WebAuthnRPConfig.objects.filter(pk=config_id).first()


def get_request_host(request: HttpRequest) -> str:
    """Get hostname from http request, without port"""
    host = request.get_host()
    if ":" in host:
        return host.split(":")[0]
    return host


def get_rp_id(request: HttpRequest) -> str:
    """Get the WebAuthn RP ID for the request: the RP ID of the brand's WebAuthn RP config when
    the browser accepts it on this host, otherwise the request's hostname. Falling back keeps
    the default brand, which serves every host, from sending an RP ID the browser rejects."""
    host = get_request_host(request)
    config = get_rp_config(request)
    if config and config.is_valid_rp_id_for(host):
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
