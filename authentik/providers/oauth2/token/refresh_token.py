from datetime import datetime
from typing import NoReturn

from django.http import HttpRequest
from django.utils import timezone

from authentik.events.models import Event, EventAction
from authentik.lib.utils.time import timedelta_from_string
from authentik.providers.oauth2.errors import TokenError
from authentik.providers.oauth2.models import RefreshToken
from authentik.providers.oauth2.mtls import client_certificate_thumbprint
from authentik.providers.oauth2.token.base import TokenRequest


class RefreshTokenTokenRequest(TokenRequest):

    refresh_token: RefreshToken | None = None

    def parse(self, request: HttpRequest) -> None:
        super().parse(request)
        raw_token = request.POST.get("refresh_token", "")
        if not raw_token:
            self.logger.warning("Missing refresh token")
            raise TokenError("invalid_grant")

        self.refresh_token = (
            RefreshToken.objects.select_related("user", "session")
            .filter(RefreshToken.token_query(raw_token), provider=self.provider)
            .first()
        )
        if not self.refresh_token:
            self.logger.warning("Refresh token does not exist")
            raise TokenError("invalid_grant")
        # A bound refresh token (a public client's, RFC 8705 §4) only works with its certificate,
        # and the tokens it's exchanged for keep that binding.
        if self.refresh_token.certificate_thumbprint:
            if client_certificate_thumbprint(request) != self.refresh_token.certificate_thumbprint:
                raise TokenError("invalid_grant")
            self.certificate_thumbprint = self.refresh_token.certificate_thumbprint
        if self.refresh_token.is_expired:
            self.logger.warning("Refresh token is expired")
            raise TokenError("invalid_grant")
        if not self.refresh_token.user.is_active:
            # A user's tokens are deleted when it is deactivated, but a refresh racing with that
            # can issue tokens which the deletion doesn't see
            self.logger.warning("Refresh token user is inactive")
            raise TokenError("invalid_grant")
        # https://datatracker.ietf.org/doc/html/rfc6749#section-6
        # Fallback to original token's scopes when none are given
        if not self.scope:
            self.scope = self.refresh_token.scope
        if self.refresh_token.dpop_jkt:
            self.validate_dpop(
                request,
                self.refresh_token.dpop_jkt,
                flow_name="refresh token",
            )

    def claim(self, now: datetime, rotate: bool) -> bool:
        """Decide whether this request may use the refresh token, and if `rotate` is set,
        consume it so that a successor may be issued. Must be called in the same transaction
        which issues the new tokens.

        The token was loaded before its family was locked, so it is loaded again under the
        lock (see `RefreshToken.lock_family`): a concurrent rotation or revocation of the family
        has either committed and is seen here, or waits until the tokens issued by this request
        are committed. Of several requests presenting the same active token, exactly one
        consumes it, and the others are handled like reuse of a rotated token (which they
        are)."""
        token = self.refresh_token
        try:
            token.start_family()
            if not token.family:
                # Never treat the token as part of the tokens without a family
                raise TokenError("invalid_grant")
            RefreshToken.lock_family(token.family)
            token.refresh_from_db(fields=["revoked", "rotated_at", "expires", "expiring"])
            if token.is_expired:
                # Expired since it was loaded, e.g. while waiting for the lock. That's not reuse
                self.logger.info("Refresh token expired during the request")
                raise TokenError("invalid_grant")
            if not token.revoked:
                if not rotate:
                    # The token stays valid, there's nothing to consume
                    return True
                # Rotated now rather than when the request started, so that waiting for the
                # lock doesn't shorten the grace period
                if token.consume(timezone.now()):
                    return True
                # Changed by something which doesn't hold the family's lock
                token.refresh_from_db(fields=["revoked", "rotated_at"])
        except RefreshToken.DoesNotExist:
            # Deleted concurrently, e.g. revoked via RFC 7009, or its user was deactivated
            self.logger.info("Refresh token was deleted")
            raise TokenError("invalid_grant") from None
        # Reuse of a rotated (or revoked) token
        return self.claim_reuse_grace(now)

    def claim_reuse_grace(self, now: datetime) -> bool:
        """Allow a rotated token to be used again within the grace period, for clients which
        retry or send concurrent refresh requests. Only when family revocation is enabled"""
        if not self.provider.refresh_token_revoke_family_on_reuse:
            return False
        grace_period = timedelta_from_string(self.provider.refresh_token_reuse_grace_period)
        if grace_period.total_seconds() <= 0:
            return False
        if not self.refresh_token.claim_reuse_grace(now - grace_period):
            return False
        self.logger.info("Rotated refresh token reused within grace period")
        return True

    def reject_reuse(self, request: HttpRequest) -> NoReturn:
        """A revoked refresh token was used, outside the grace period. This indicates the token
        may have been stolen, so revoke its family (if configured).
        https://datatracker.ietf.org/doc/html/rfc9700#section-4.14.2"""
        self.logger.warning("Refresh token is revoked")
        revoke_family = self.provider.refresh_token_revoke_family_on_reuse
        if revoke_family:
            self.refresh_token.revoke_family()
        Event.new(
            action=EventAction.SUSPICIOUS_REQUEST,
            message="Revoked refresh token was used",
            token=self.refresh_token,
            provider=self.refresh_token.provider,
            family_revoked=revoke_family,
        ).from_http(request, user=self.refresh_token.user)
        raise TokenError("invalid_grant")
