"""authentik OAuth2 Token views"""

from base64 import b64encode
from copy import copy
from datetime import datetime
from typing import Any, cast
from uuid import uuid4

from django.db import transaction
from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views import View
from django.views.decorators.csrf import csrf_exempt
from structlog.stdlib import get_logger

from authentik.common.oauth.constants import (
    GRANT_TYPE_AUTHORIZATION_CODE,
    GRANT_TYPE_CLIENT_CREDENTIALS,
    GRANT_TYPE_DEVICE_CODE,
    GRANT_TYPE_PASSWORD,
    GRANT_TYPE_REFRESH_TOKEN,
    GRANT_TYPE_TOKEN_EXCHANGE,
    JWT_TYPE_DPOP_ID_TOKEN,
    SCOPE_OFFLINE_ACCESS,
    TOKEN_TYPE,
    TOKEN_TYPE_URI_SAML2,
)
from authentik.core.middleware import CTX_AUTH_VIA
from authentik.core.models import User, UserActivity
from authentik.events.signals import get_login_event
from authentik.lib.tracing import active_tracer
from authentik.lib.utils.time import timedelta_from_string
from authentik.providers.oauth2.errors import (
    DeviceCodeError,
    TokenError,
    UserAuthError,
)
from authentik.providers.oauth2.id_token import IDToken
from authentik.providers.oauth2.models import (
    AccessToken,
    OAuth2Provider,
    OAuth2SessionLogin,
    RefreshToken,
)
from authentik.providers.oauth2.token.authorization_code import AuthorizationCodeTokenRequest
from authentik.providers.oauth2.token.base import TokenRequest
from authentik.providers.oauth2.token.base_fed import FederatedTokenRequest
from authentik.providers.oauth2.token.device_code import DeviceCodeTokenRequest
from authentik.providers.oauth2.token.refresh_token import RefreshTokenTokenRequest
from authentik.providers.oauth2.token.router import parse_token_request
from authentik.providers.oauth2.token.token_exchange import TokenExchangeTokenRequest
from authentik.providers.oauth2.utils import (
    TokenResponse,
    cors_allow,
    extract_client_auth,
)
from authentik.providers.saml.models import SAMLProvider
from authentik.providers.saml.processors.assertion import AssertionProcessor
from authentik.providers.saml.processors.authn_request_parser import AuthNRequest

LOGGER = get_logger()


@method_decorator(csrf_exempt, name="dispatch")
class TokenView(View):
    """Generate tokens for clients"""

    provider: OAuth2Provider | None = None
    provider_class = OAuth2Provider

    def dispatch(self, request: HttpRequest, *args: Any, **kwargs: Any) -> HttpResponse:
        response = super().dispatch(request, *args, **kwargs)
        cors_allow(self.request, response, self.provider.redirect_uris if self.provider else [])
        return response

    def options(self, request: HttpRequest) -> HttpResponse:
        return TokenResponse({})

    def post(self, request: HttpRequest) -> HttpResponse:
        """Generate tokens for clients"""
        try:
            with active_tracer().start_span(
                op="authentik.providers.oauth2.post.parse",
            ):
                client_id, client_secret = extract_client_auth(request)
                self.provider = (
                    self.provider_class.objects.select_related("application", "signing_key")
                    .filter(client_id=client_id)
                    .first()
                )
                if not self.provider:
                    LOGGER.warning("OAuth2Provider does not exist", client_id=client_id)
                    raise TokenError("invalid_client")
                provider = self.provider
                params = parse_token_request(request, provider, client_id, client_secret)
                CTX_AUTH_VIA.set("oauth_client_secret")

            with active_tracer().start_span(
                op="authentik.providers.oauth2.post.response",
            ):
                if params.grant_type == GRANT_TYPE_AUTHORIZATION_CODE:
                    LOGGER.debug("Converting authorization code to access token")
                    return TokenResponse(self.create_code_response(provider, params))
                if params.grant_type == GRANT_TYPE_REFRESH_TOKEN:
                    LOGGER.debug("Refreshing refresh token")
                    return TokenResponse(self.create_refresh_response(provider, params))
                if params.grant_type in [GRANT_TYPE_CLIENT_CREDENTIALS, GRANT_TYPE_PASSWORD]:
                    LOGGER.debug("Client credentials/password grant")
                    return TokenResponse(self.create_client_credentials_response(provider, params))
                if params.grant_type == GRANT_TYPE_DEVICE_CODE:
                    LOGGER.debug("Device code grant")
                    return TokenResponse(self.create_device_code_response(provider, params))
                if params.grant_type == GRANT_TYPE_TOKEN_EXCHANGE:
                    LOGGER.debug("Token exchange grant")
                    return TokenResponse(self.create_token_exchange_response(provider, params))
                raise TokenError("unsupported_grant_type")
        except TokenError as error:
            return TokenResponse(error.create_dict(request), status=400)
        except UserAuthError as error:
            return TokenResponse(error.create_dict(request), status=403)

    def _get_id_token_jwt_type(self, params: TokenRequest) -> str | None:
        """Return dpop+id_token if key binding is active, else None"""
        if params.dpop_jwk is not None:
            return JWT_TYPE_DPOP_ID_TOKEN
        return None

    def _add_cnf_to_id_token(self, id_token: IDToken, params: TokenRequest) -> None:
        """Add cnf claim to ID Token when key binding is active"""
        if params.dpop_jwk is not None:
            id_token.cnf = {"jwk": params.dpop_jwk}

    def create_code_response(
        self,
        provider: OAuth2Provider,
        params: TokenRequest,
    ) -> dict[str, Any]:
        """See https://datatracker.ietf.org/doc/html/rfc6749#section-4.1"""
        # `route_token_request` picked this class from params.grant_type
        if not isinstance(params, AuthorizationCodeTokenRequest):
            raise TokenError("invalid_grant")
        code = params.authorization_code
        now = timezone.now()
        access_token_expiry = now + timedelta_from_string(provider.access_token_validity)
        # Shared by the access and refresh token, so both are revoked when reuse is detected
        family = uuid4() if SCOPE_OFFLINE_ACCESS in code.scope else None
        access_token = AccessToken(
            provider=provider,
            user=code.user,
            expires=access_token_expiry,
            # Keep same scopes as previous token
            scope=code.scope,
            auth_time=code.auth_time,
            session=code.session,
            family=family,
        )
        access_id_token = IDToken.new(
            provider,
            access_token,
            self.request,
        )
        access_id_token.nonce = code.nonce
        self._add_cnf_to_id_token(access_id_token, params)
        access_token.id_token = access_id_token
        access_token.save()
        OAuth2SessionLogin.record(access_token, access_id_token)

        id_token_jwt_type = self._get_id_token_jwt_type(params)
        response = {
            "access_token": access_token.token,
            "token_type": TOKEN_TYPE,
            "scope": " ".join(access_token.scope),
            "expires_in": int(
                timedelta_from_string(provider.access_token_validity).total_seconds()
            ),
            "id_token": access_token.id_token.to_jwt(provider, jwt_type=id_token_jwt_type),
        }

        if SCOPE_OFFLINE_ACCESS in code.scope:
            refresh_token_expiry = now + timedelta_from_string(provider.refresh_token_validity)
            refresh_token = RefreshToken(
                user=code.user,
                scope=code.scope,
                expires=refresh_token_expiry,
                provider=provider,
                auth_time=code.auth_time,
                session=code.session,
                dpop_jkt=code.dpop_jkt,
                family=family,
            )
            id_token = IDToken.new(
                provider,
                refresh_token,
                self.request,
            )
            id_token.nonce = code.nonce
            id_token.at_hash = access_token.at_hash
            self._add_cnf_to_id_token(id_token, params)
            refresh_token.id_token = id_token
            refresh_token.save()
            response["refresh_token"] = refresh_token.token

        # Delete old code
        code.delete()
        return response

    def create_refresh_response(
        self,
        provider: OAuth2Provider,
        params: TokenRequest,
    ) -> dict[str, Any]:
        """See https://datatracker.ietf.org/doc/html/rfc6749#section-6"""
        # `route_token_request` picked this class from params.grant_type
        if not isinstance(params, RefreshTokenTokenRequest):
            raise TokenError("invalid_grant")
        unauthorized_scopes = set(params.scope) - set(params.refresh_token.scope)
        if unauthorized_scopes:
            raise TokenError("invalid_scope")
        if SCOPE_OFFLINE_ACCESS not in params.scope:
            raise TokenError("invalid_scope")
        old_token = params.refresh_token
        now = timezone.now()
        refresh_token_threshold = timedelta_from_string(provider.refresh_token_threshold)
        rotate = (
            refresh_token_threshold.total_seconds() == 0
            # Refresh tokens are always issued with an expiry
            or (cast(datetime, old_token.expires) - now) < refresh_token_threshold
        )
        # Consuming the old token and issuing the new ones happen in one transaction, which
        # holds the family's lock, so that a concurrent request rotating or revoking the family
        # waits for this one to commit and then sees the tokens it issued
        with transaction.atomic():
            if params.claim(now, rotate):
                return self._issue_refresh_response(provider, params, old_token, now, rotate)
        # Outside of the transaction, so that the family revocation is kept
        params.reject_reuse(self.request)

    def _issue_refresh_response(
        self,
        provider: OAuth2Provider,
        params: RefreshTokenTokenRequest,
        old_token: RefreshToken,
        now: datetime,
        rotate: bool,
    ) -> dict[str, Any]:
        """Issue a new access token, and a new refresh token if `rotate` is set, for a refresh
        token which has been claimed"""
        access_token_expiry = now + timedelta_from_string(provider.access_token_validity)
        access_token = AccessToken(
            provider=provider,
            user=old_token.user,
            expires=access_token_expiry,
            # Keep same scopes as previous token
            scope=old_token.scope,
            auth_time=old_token.auth_time,
            session=old_token.session,
            family=old_token.family,
        )
        access_id_token = IDToken.new(
            provider,
            access_token,
            self.request,
        )
        self._add_cnf_to_id_token(access_id_token, params)
        access_token.id_token = access_id_token
        access_token.save()
        OAuth2SessionLogin.record(access_token, access_id_token)

        id_token_jwt_type = self._get_id_token_jwt_type(params)
        response = {
            "access_token": access_token.token,
            "token_type": TOKEN_TYPE,
            "scope": " ".join(access_token.scope),
            "expires_in": int(
                timedelta_from_string(provider.access_token_validity).total_seconds()
            ),
            "id_token": access_token.id_token.to_jwt(provider, jwt_type=id_token_jwt_type),
        }

        if rotate:
            refresh_token_expiry = now + timedelta_from_string(provider.refresh_token_validity)
            refresh_token = RefreshToken(
                user=old_token.user,
                scope=old_token.scope,
                expires=refresh_token_expiry,
                provider=provider,
                auth_time=old_token.auth_time,
                session=old_token.session,
                dpop_jkt=old_token.dpop_jkt,
                family=old_token.family,
            )
            id_token = IDToken.new(
                provider,
                refresh_token,
                self.request,
            )
            id_token.nonce = old_token.id_token.nonce
            id_token.at_hash = access_token.at_hash
            self._add_cnf_to_id_token(id_token, params)
            refresh_token.id_token = id_token
            refresh_token.save()
            # The old token was already marked as rotated by `claim`
            response["refresh_token"] = refresh_token.token

        # Refreshes come from the client without a browser session, so check the session
        # the token was issued from. During impersonation it belongs to the admin.
        token = params.refresh_token
        if token.session is None or token.session.user_id == token.user_id:
            UserActivity.objects.record(token.user_id, now)

        return response

    def create_client_credentials_response(
        self,
        provider: OAuth2Provider,
        params: TokenRequest,
    ) -> dict[str, Any]:
        """See https://datatracker.ietf.org/doc/html/rfc6749#section-4.4"""
        # `route_token_request` picked this class from params.grant_type
        if not isinstance(params, FederatedTokenRequest):
            raise TokenError("invalid_grant")
        now = timezone.now()
        access_token_expiry = now + timedelta_from_string(provider.access_token_validity)
        access_token = AccessToken(
            provider=provider,
            user=params.user,
            expires=access_token_expiry,
            scope=params.scope,
            auth_time=now,
        )
        access_token.id_token = IDToken.new(
            provider,
            access_token,
            self.request,
        )
        access_token.save()
        return {
            "access_token": access_token.token,
            "token_type": TOKEN_TYPE,
            "scope": " ".join(access_token.scope),
            "expires_in": int(
                timedelta_from_string(provider.access_token_validity).total_seconds()
            ),
            "id_token": access_token.id_token.to_jwt(provider),
        }

    def create_device_code_response(
        self,
        provider: OAuth2Provider,
        params: TokenRequest,
    ) -> dict[str, Any]:
        """See https://datatracker.ietf.org/doc/html/rfc8628"""
        # `route_token_request` picked this class from params.grant_type
        if not isinstance(params, DeviceCodeTokenRequest):
            raise TokenError("invalid_grant")
        device_code = params.device_code
        if not device_code.user:
            raise DeviceCodeError("authorization_pending")
        now = timezone.now()
        access_token_expiry = now + timedelta_from_string(provider.access_token_validity)
        auth_event = get_login_event(device_code.session)
        # Shared by the access and refresh token, so both are revoked when reuse is detected
        family = uuid4() if SCOPE_OFFLINE_ACCESS in device_code.scope else None
        access_token = AccessToken(
            provider=provider,
            user=device_code.user,
            expires=access_token_expiry,
            scope=device_code.scope,
            auth_time=auth_event.created if auth_event else now,
            session=device_code.session,
            family=family,
        )
        access_id_token = IDToken.new(
            provider,
            access_token,
            self.request,
        )
        self._add_cnf_to_id_token(access_id_token, params)
        access_token.id_token = access_id_token
        access_token.save()
        OAuth2SessionLogin.record(access_token, access_id_token)

        id_token_jwt_type = self._get_id_token_jwt_type(params)
        response = {
            "access_token": access_token.token,
            "token_type": TOKEN_TYPE,
            "scope": " ".join(access_token.scope),
            "expires_in": int(
                timedelta_from_string(provider.access_token_validity).total_seconds()
            ),
            "id_token": access_token.id_token.to_jwt(provider, jwt_type=id_token_jwt_type),
        }

        if SCOPE_OFFLINE_ACCESS in device_code.scope:
            refresh_token_expiry = now + timedelta_from_string(provider.refresh_token_validity)
            refresh_token = RefreshToken(
                user=device_code.user,
                scope=device_code.scope,
                expires=refresh_token_expiry,
                provider=provider,
                auth_time=auth_event.created if auth_event else now,
                dpop_jkt=device_code.dpop_jkt,
                family=family,
            )
            id_token = IDToken.new(
                provider,
                refresh_token,
                self.request,
            )
            id_token.at_hash = access_token.at_hash
            self._add_cnf_to_id_token(id_token, params)
            refresh_token.id_token = id_token
            refresh_token.save()
            response["refresh_token"] = refresh_token.token

        # Delete device code
        device_code.delete()
        return response

    def create_saml_token_exchange_response(
        self, params: TokenExchangeTokenRequest
    ) -> dict[str, Any]:
        """IdP-initiated SAML Response for the federated SAML provider, base64-encoded
        like the SAMLResponse form field, so it can be passed on as-is
        (e.g. to AWS STS AssumeRoleWithSAML)."""
        # Checked by create_token_exchange_response()
        if not isinstance(params.saml_provider, SAMLProvider):
            raise TokenError("invalid_target")
        provider = params.saml_provider
        request = copy(self.request)
        request.user = cast(User, params.user)
        response = AssertionProcessor(provider, request, AuthNRequest()).build_response()
        return {
            "access_token": b64encode(response.encode()).decode(),
            "issued_token_type": TOKEN_TYPE_URI_SAML2,
            # RFC 8693 §2.2.1: the issued token is not an OAuth access token
            "token_type": "N_A",
            "expires_in": int(
                timedelta_from_string(provider.assertion_valid_not_on_or_after).total_seconds()
            ),
        }

    def create_agent_device_auth_exchange_response(
        self,
        provider: OAuth2Provider,
        params: TokenExchangeTokenRequest,
    ) -> dict[str, Any]:
        """Token exchange of an agent's device authentication token, with a refresh token"""
        now = timezone.now()
        # Shared by the access and refresh token, so both are revoked when reuse is detected
        family = uuid4() if SCOPE_OFFLINE_ACCESS in params.scope else None
        access_token = AccessToken(
            provider=provider,
            user=params.user,
            expires=now + timedelta_from_string(provider.access_token_validity),
            scope=params.scope,
            auth_time=now,
            family=family,
        )
        access_id_token = IDToken.new(provider, access_token, self.request)
        self._add_cnf_to_id_token(access_id_token, params)
        access_token.id_token = access_id_token
        access_token.save()

        response = {
            "access_token": access_token.token,
            "issued_token_type": params.requested_token_type,
            "token_type": TOKEN_TYPE,
            "scope": " ".join(access_token.scope),
            "expires_in": int(
                timedelta_from_string(provider.access_token_validity).total_seconds()
            ),
        }
        if SCOPE_OFFLINE_ACCESS in params.scope:
            refresh_token = RefreshToken(
                user=params.user,
                scope=params.scope,
                expires=now + timedelta_from_string(provider.refresh_token_validity),
                provider=provider,
                auth_time=now,
                dpop_jkt=params.dpop_jkt,
                family=family,
            )
            id_token = IDToken.new(provider, refresh_token, self.request)
            id_token.at_hash = access_token.at_hash
            self._add_cnf_to_id_token(id_token, params)
            refresh_token.id_token = id_token
            refresh_token.save()
            response["refresh_token"] = refresh_token.token
        return response

    def create_token_exchange_response(
        self,
        provider: OAuth2Provider,
        params: TokenRequest,
    ) -> dict[str, Any]:
        """See https://datatracker.ietf.org/doc/html/rfc8693#section-2.2.1"""
        # `route_token_request` picked this class from params.grant_type
        if not isinstance(params, TokenExchangeTokenRequest):
            raise TokenError("invalid_grant")
        if params.saml_provider:
            return self.create_saml_token_exchange_response(params)
        if params.agent_device_auth:
            return self.create_agent_device_auth_exchange_response(provider, params)
        # Issued on the `audience` target, else on the client's own provider
        provider = params.token_provider
        now = timezone.now()
        access_token_expiry = now + timedelta_from_string(provider.access_token_validity)
        access_token = AccessToken(
            provider=provider,
            user=params.user,
            actor=params.actor,
            expires=access_token_expiry,
            scope=params.scope,
            auth_time=now,
        )
        access_token.id_token = IDToken.new(
            provider,
            access_token,
            self.request,
            act=params.prior_act,
        )
        access_token.save()

        return {
            "access_token": access_token.token,
            # Access tokens are themselves JWTs, so the issued token satisfies either
            # identifier the client may have requested.
            "issued_token_type": params.requested_token_type,
            "token_type": TOKEN_TYPE,
            "scope": " ".join(access_token.scope),
            "expires_in": int(
                timedelta_from_string(provider.access_token_validity).total_seconds()
            ),
        }
