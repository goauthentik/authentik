"""Mutual TLS fields of the OAuth2 provider API"""

from django.utils.translation import gettext as _
from rest_framework.exceptions import ValidationError

from authentik.crypto.models import CertificateKeyPair
from authentik.enterprise.license import LicenseKey
from authentik.enterprise.providers.oauth2.mtls import (
    SOURCE_HEADER,
    supported_auth_methods,
    validate_client_metadata,
)
from authentik.lib.config import CONFIG
from authentik.providers.oauth2.models import ClientType
from authentik.providers.oauth2.mtls import SELF_SIGNED


def _require_license() -> None:
    if not LicenseKey.cached_summary().status.is_valid:
        raise ValidationError(_("Enterprise is required to use mutual TLS."))


class OAuth2ProviderSerializerMixin:
    """Validate the RFC 8705 fields of OAuth2ProviderSerializer. Setting any of them requires a
    license."""

    def validate_mtls_client_metadata(self, value: dict) -> dict:
        if value:
            _require_license()
        try:
            validate_client_metadata(value)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        method = value.get("token_endpoint_auth_method")
        if value and method not in supported_auth_methods():
            if CONFIG.get("oauth2.mtls_certificate_source") == SOURCE_HEADER:
                raise ValidationError(
                    _(
                        "Set AUTHENTIK_OAUTH2__MTLS_PROXY_SECRET to a random value of at least 32 "
                        "characters, and configure your proxy to send it in the "
                        "X-Authentik-Proxy-Secret header."
                    )
                )
            if method == SELF_SIGNED:
                raise ValidationError(
                    _(
                        "Self-signed client certificates need "
                        "AUTHENTIK_OAUTH2__MTLS_CERTIFICATE_SOURCE set to header. authentik's own "
                        "TLS listener only accepts certificates issued by the brand's client "
                        "certificate authorities."
                    )
                )
            raise ValidationError(
                _("Set AUTHENTIK_OAUTH2__MTLS_CERTIFICATE_SOURCE to tls or header.")
            )
        return value

    def validate_tls_client_certificate_bound_access_tokens(self, value: bool) -> bool:
        if value:
            _require_license()
        return value

    def validate_mtls_trusted_cas(
        self, value: list[CertificateKeyPair]
    ) -> list[CertificateKeyPair]:
        if value:
            _require_license()
        return value

    def validate(self, attrs: dict) -> dict:
        attrs = super().validate(attrs)  # type: ignore[misc]
        instance = getattr(self, "instance", None)
        metadata = attrs.get("mtls_client_metadata", getattr(instance, "mtls_client_metadata", {}))
        client_type = attrs.get(
            "client_type", getattr(instance, "client_type", ClientType.CONFIDENTIAL)
        )
        if metadata and client_type != ClientType.CONFIDENTIAL:
            raise ValidationError(
                {
                    "mtls_client_metadata": _(
                        "Certificate authentication requires a confidential client."
                    )
                }
            )
        return attrs
