"""Token exchange of a device authentication token (OS login handoff)

When a user signs in to a device with authentik (PAM on Linux, the credential provider on
Windows), the device's agent receives a device authentication token. The agent can exchange
it once, together with its device token, for tokens of a provider federated with the
connector (the CLI provider), so the user's desktop agent gets a profile without a second
sign-in."""

from dataclasses import dataclass
from hmac import compare_digest
from typing import Any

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

    @property
    def user(self) -> User:
        return self.auth_token.user

    def mark_exchanged(self):
        self.auth_token.exchanged = True
        self.auth_token.save(update_fields=["exchanged"])

    @staticmethod
    def verify_device_auth_token(
        raw_token: str,
        device_token_key: str,
        provider: OAuth2Provider,
        request: HttpRequest,
    ) -> VerifiedDeviceAuth:
        """Verify `raw_token` was issued to the device holding `device_token_key`, for a user
        who is still allowed on that device, that it wasn't exchanged yet, and that `provider`
        is federated with its connector.

        Locks the token's row, so call it in a transaction and call `mark_exchanged()` in the
        same one: a token can then only be exchanged once, even with concurrent requests."""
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
        except ValueError:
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
        parsed_token = VerifiedDeviceAuth._verify_signature(raw_token, auth_token)

        # The exchange must come from the device the token was issued to.
        device_token = auth_token.device_token
        if not device_token_key or not compare_digest(device_token.key, device_token_key):
            LOGGER.warning("Device token does not match device authentication token")
            raise TokenExchangeError("invalid_grant").with_cause("actor_token_not_verified")
        if (
            device_token.is_expired
            or not auth_token.connector.enabled
            or auth_token.device.is_expired
        ):
            LOGGER.warning("Device or connector is no longer valid")
            raise TokenExchangeError("invalid_grant").with_cause("actor_token_not_verified")

        if not auth_token.connector.jwt_federation_providers.filter(pk=provider.pk).exists():
            LOGGER.warning("Provider is not federated with the agent connector")
            raise TokenExchangeError("invalid_grant").with_cause("provider_not_federated")

        if not auth_token.user.is_active:
            LOGGER.warning("User is not active")
            raise TokenExchangeError("invalid_grant").with_cause("user_inactive")
        # Same check as at sign-in and on every federated device authentication, so a user
        # removed from the device's access since then doesn't get tokens.
        if not check_device_policies(auth_token.device, auth_token.user, request).passing:
            LOGGER.info("Device policies denied the user")
            raise TokenExchangeError("invalid_grant").with_cause("device_policy_denied")

        return VerifiedDeviceAuth(auth_token=auth_token, parsed_token=parsed_token)

    @staticmethod
    def _verify_signature(raw_token: str, auth_token: DeviceAuthenticationToken) -> dict[str, Any]:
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
