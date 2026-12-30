"""Device authentication token exchange (OS login handoff)"""

from dataclasses import dataclass
from hmac import compare_digest
from typing import Any

from django.core.exceptions import ValidationError
from django.http import HttpRequest
from jwt import PyJWTError, decode
from structlog.stdlib import get_logger

from authentik.core.models import User
from authentik.crypto.apps import MANAGED_KEY
from authentik.crypto.models import CertificateKeyPair
from authentik.endpoints.connectors.agent.auth import PLATFORM_ISSUER, check_device_policies
from authentik.endpoints.connectors.agent.models import DeviceAuthenticationToken
from authentik.providers.oauth2.errors import TokenExchangeError
from authentik.providers.oauth2.models import JWTAlgorithms, OAuth2Provider

LOGGER = get_logger()


@dataclass(frozen=True)
class VerifiedDeviceAuth:
    """A verified device authentication token, locked for the current transaction"""

    auth_token: DeviceAuthenticationToken
    parsed_token: dict[str, Any]
    user: User

    def mark_exchanged(self) -> None:
        """Mark the token as used, in the transaction that verified it"""
        self.auth_token.exchanged = True
        self.auth_token.save(update_fields=["exchanged"])

    @staticmethod
    def _parse_device_auth_token(raw_token: str) -> DeviceAuthenticationToken | None:
        try:
            unverified = decode(raw_token, options={"verify_signature": False})
        except PyJWTError as exc:
            LOGGER.warning("Failed to decode device authentication token", exc=exc)
            raise TokenExchangeError("invalid_grant").with_cause(
                "subject_token_not_verified"
            ) from None
        jti = unverified.get("jti")
        if not isinstance(jti, str) or not jti:
            LOGGER.warning("Device authentication token has no jti")
            raise TokenExchangeError("invalid_grant").with_cause("subject_token_not_verified")
        try:
            auth_token = (
                DeviceAuthenticationToken.objects.filter(identifier=jti)
                .select_related("device", "device_token__device", "connector", "user")
                .select_for_update(of=("self",))
                .first()
            )
        except ValueError, ValidationError:
            # Not a UUID
            auth_token = None
        # The stored token is the exact one issued at the end of the flow; a row without one
        # belongs to a flow that never finished.
        if (
            not auth_token
            or not auth_token.token
            or not auth_token.user
            or not compare_digest(auth_token.token, raw_token)
        ):
            LOGGER.warning("Device authentication token not found")
            raise TokenExchangeError("invalid_grant").with_cause("subject_token_not_verified")
        if auth_token.exchanged:
            LOGGER.warning("Device authentication token was already exchanged")
            raise TokenExchangeError("invalid_grant").with_cause("subject_token_already_exchanged")
        return auth_token

    @staticmethod
    def verify_device_auth_token(
        raw_token: str,
        device_token_key: str,
        provider: OAuth2Provider,
        request: HttpRequest,
    ) -> VerifiedDeviceAuth:
        """Verify a device authentication token for exchange and lock its row; call
        `mark_exchanged()` in the same transaction"""
        auth_token = VerifiedDeviceAuth._parse_device_auth_token(raw_token)
        parsed_token = VerifiedDeviceAuth._verify_signature(raw_token, auth_token)

        # The exchange must come from the device the token was issued to.
        device_token = auth_token.device_token
        try:
            if not device_token_key or not compare_digest(device_token.key, device_token_key):
                LOGGER.warning("Device token does not match device authentication token")
                raise TokenExchangeError("invalid_grant").with_cause("actor_token_not_verified")
        except TypeError as exc:
            raise TokenExchangeError("invalid_grant").with_cause(
                "device_token_invalid_type"
            ) from exc
        if (
            device_token.is_expired
            or not auth_token.connector.enabled
            or auth_token.device.is_expired
        ):
            LOGGER.warning("Device or connector is no longer valid")
            raise TokenExchangeError("invalid_grant").with_cause("actor_token_not_verified")

        # Federation
        if not auth_token.connector.jwt_federation_providers.filter(pk=provider.pk).exists():
            LOGGER.warning("Provider is not federated with the agent connector")
            raise TokenExchangeError("invalid_grant").with_cause("provider_not_federated")

        # User & access
        if not auth_token.user:
            LOGGER.warning("Auth token does not have a user")
            raise TokenExchangeError("invalid_grant").with_cause("no_user")
        if not auth_token.user.is_active:
            LOGGER.warning("User is not active")
            raise TokenExchangeError("invalid_grant").with_cause("user_inactive")
        # Same check as at sign-in and on every federated device authentication, so a user
        # removed from the device's access since then doesn't get tokens.
        if not check_device_policies(auth_token.device, auth_token.user, request).passing:
            LOGGER.info("Device policies denied the user")
            raise TokenExchangeError("invalid_grant").with_cause("device_policy_denied")

        return VerifiedDeviceAuth(
            auth_token=auth_token,
            parsed_token=parsed_token,
            user=auth_token.user,
        )

    @staticmethod
    def _verify_signature(raw_token: str, auth_token: DeviceAuthenticationToken) -> dict[str, Any]:
        """Verify the token's signature, audience and issuer"""
        keypair = CertificateKeyPair.objects.filter(managed=MANAGED_KEY).first()
        if not keypair or not keypair.public_key:
            LOGGER.warning("No managed key to verify device authentication token")
            raise TokenExchangeError("invalid_grant").with_cause("subject_token_not_verified")
        try:
            return decode(
                raw_token,
                keypair.public_key,
                algorithms=[JWTAlgorithms.from_public_key(keypair.public_key)],
                audience=str(auth_token.device.pk),
                issuer=PLATFORM_ISSUER,
            )
        except (PyJWTError, ValueError, TypeError) as exc:
            LOGGER.warning("Failed to verify device authentication token", exc=exc)
            raise TokenExchangeError("invalid_grant").with_cause(
                "subject_token_not_verified"
            ) from None
