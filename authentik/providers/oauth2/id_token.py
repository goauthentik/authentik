"""id_token utils"""

from dataclasses import asdict, dataclass, field
from hashlib import sha256
from typing import Any

from django.http import HttpRequest
from django.utils import timezone

from authentik.common.oauth.constants import (
    ACR_AUTHENTIK_DEFAULT,
    AMR_MFA,
    AMR_PASSWORD,
    AMR_SMART_CARD,
    AMR_WEBAUTHN,
    SubModes,
)
from authentik.core.models import User, default_token_duration
from authentik.events.signals import get_login_event
from authentik.lib.generators import generate_id
from authentik.lib.tracing import active_tracer
from authentik.stages.password.stage import PLAN_CONTEXT_METHOD, PLAN_CONTEXT_METHOD_ARGS
lazy from authentik.providers.oauth2.models import BaseGrantModel, OAuth2Provider
lazy from authentik.providers.oauth2.views.userinfo import UserInfoView


def hash_session_key(session_key: str) -> str:
    """Hash the session key for inclusion in JWTs as `sid`"""
    return sha256(session_key.encode("ascii")).hexdigest()


def client_audience(provider: OAuth2Provider, token: BaseGrantModel) -> str:
    """The client a token was issued to: the ID token audience and the access token's
    authorized party. Grants without a client binding belong to the provider's client."""
    if token.client_id is not None:
        return token.client_id
    return provider.client_id


def resource_audience(token: BaseGrantModel) -> str | list[str] | None:
    """The resources an access token is restricted to, if the grant carries any: a single
    resource as a string, several as a list (RFC 7519 section 4.1.3). Without any, access
    tokens keep the client audience they have always had."""
    resources = token.resources
    if not resources:
        return None
    if len(resources) == 1:
        return resources[0]
    return list(resources)


@dataclass(slots=True)
class IDToken:
    """The primary extension that OpenID Connect makes to OAuth 2.0 to enable End-Users to be
    Authenticated is the ID Token data structure. The ID Token is a security token that contains
    Claims about the Authentication of an End-User by an Authorization Server when using a Client,
    and potentially other requested Claims. The ID Token is represented as a
    JSON Web Token (JWT) [JWT].

    https://openid.net/specs/openid-connect-core-1_0.html#IDToken
    https://www.iana.org/assignments/jwt/jwt.xhtml"""

    # Issuer, https://www.rfc-editor.org/rfc/rfc7519.html#section-4.1.1
    iss: str | None = None
    # Subject, https://www.rfc-editor.org/rfc/rfc7519.html#section-4.1.2
    sub: str | None = None
    # Audience, https://www.rfc-editor.org/rfc/rfc7519.html#section-4.1.3
    aud: str | list[str] | None = None
    # Expiration time, https://www.rfc-editor.org/rfc/rfc7519.html#section-4.1.4
    exp: int | None = None
    # Issued at, https://www.rfc-editor.org/rfc/rfc7519.html#section-4.1.6
    iat: int | None = None
    # Time when the authentication occurred,
    # https://openid.net/specs/openid-connect-core-1_0.html#IDToken
    auth_time: int | None = None
    # Authentication Context Class Reference,
    # https://openid.net/specs/openid-connect-core-1_0.html#IDToken
    acr: str | None = ACR_AUTHENTIK_DEFAULT
    # Authentication Methods References,
    # https://openid.net/specs/openid-connect-core-1_0.html#IDToken
    amr: list[str] | None = None
    # Code hash value, http://openid.net/specs/openid-connect-core-1_0.html
    c_hash: str | None = None
    # Value used to associate a Client session with an ID Token,
    # http://openid.net/specs/openid-connect-core-1_0.html
    nonce: str | None = None
    # Access Token hash value, http://openid.net/specs/openid-connect-core-1_0.html
    at_hash: str | None = None
    # Session ID, https://openid.net/specs/openid-connect-frontchannel-1_0.html#ClaimsContents
    sid: str | None = None
    # JWT ID, https://www.rfc-editor.org/rfc/rfc7519.html#section-4.1.7
    jti: str | None = None
    # Confirmation JWK, https://datatracker.ietf.org/doc/html/rfc7800#section-3
    cnf: dict | None = None
    # Authorized Actor, RFC 8693 §4.1 delegation -- present when this token was issued
    # via token exchange with an `actor_token` (e.g. an Actor acting for `sub`).
    # https://datatracker.ietf.org/doc/html/rfc8693#section-4.1
    act: dict | None = None

    claims: dict[str, Any] = field(default_factory=dict)

    @staticmethod
    @active_tracer().instrument()
    def new(
        provider: OAuth2Provider, token: BaseGrantModel, request: HttpRequest, **kwargs
    ) -> IDToken:
        """Create ID Token"""
        id_token = IDToken(provider, token, **kwargs)
        id_token.exp = int(
            (token.expires if token.expires is not None else default_token_duration()).timestamp()
        )
        id_token.iss = provider.get_issuer(request)
        id_token.jti = generate_id()
        id_token.aud = client_audience(provider, token)
        id_token.claims = {}

        id_token.sub = id_token._resolve_sub(provider, token.user)

        # Convert datetimes into timestamps.
        now = timezone.now()
        id_token.iat = int(now.timestamp())
        id_token.auth_time = int(token.auth_time.timestamp())
        if token.session:
            id_token.sid = hash_session_key(token.session.session.session_key)

        # We use the timestamp of the user's last successful login (EventAction.LOGIN) for auth_time
        auth_event = get_login_event(token.session)
        if auth_event:
            # Also check which method was used for authentication
            method = auth_event.context.get(PLAN_CONTEXT_METHOD, "")
            method_args = auth_event.context.get(PLAN_CONTEXT_METHOD_ARGS, {})
            amr = []
            if method == "password":
                amr.append(AMR_PASSWORD)
            if method == "auth_webauthn_pwl":
                amr.append(AMR_WEBAUTHN)
            if "certificate" in method_args:
                amr.append(AMR_SMART_CARD)
            if "mfa_devices" in method_args:
                amr.append(AMR_MFA)
            if amr:
                id_token.amr = amr

        # Include (or not) user standard claims in the id_token.
        if provider.include_claims_in_id_token:
            user_info = UserInfoView()
            user_info.request = request
            id_token.claims = user_info.get_claims(token.provider, token)

        # RFC 8693 §4.1 delegation: `sub` above stays the subject (unchanged); `act`
        # records who is actually exercising the token (e.g. an Actor acting for a
        # human), when the token-exchange request presented an `actor_token`.
        # A delegation chain the subject token already carried (passed in as `act`) is
        # nested under the new actor, or kept as-is when there is no new actor.
        actor = getattr(token, "actor", None)
        if actor:
            act = {"sub": id_token._resolve_sub(provider, actor)}
            if id_token.act:
                act["act"] = id_token.act
            id_token.act = act
        return id_token

    def _resolve_sub(self, provider: OAuth2Provider, user: User) -> str:
        """Resolve a `sub`-shaped identifier for `user`, per `provider.sub_mode`."""
        if provider.sub_mode == SubModes.HASHED_USER_ID:
            return user.uid
        if provider.sub_mode == SubModes.USER_ID:
            return str(user.pk)
        if provider.sub_mode == SubModes.USER_UUID:
            return str(user.uuid)
        if provider.sub_mode == SubModes.USER_EMAIL:
            return user.email
        if provider.sub_mode == SubModes.USER_USERNAME:
            return user.username
        if provider.sub_mode == SubModes.USER_UPN:
            return user.attributes.get("upn", user.uid)
        raise ValueError(f"Provider {provider} has invalid sub_mode selected: {provider.sub_mode}")

    @property
    def effective_sub(self) -> str | None:
        """The `sub` as issued to the RP, which a scope mapping might have overridden"""
        return self.claims.get("sub", self.sub)

    def to_dict(self) -> dict[str, Any]:
        """Convert dataclass to dict, and update with keys from `claims`"""
        id_dict = asdict(self)
        # All items without a value should be removed instead being set to None/null
        # https://openid.net/specs/openid-connect-core-1_0.html#JSONSerialization
        for key in list(id_dict.keys()):
            if id_dict[key] is None:
                id_dict.pop(key)
        id_dict.pop("claims")
        id_dict.update(self.claims)
        return id_dict

    def to_access_token(self, provider: OAuth2Provider, token: BaseGrantModel) -> str:
        """Encode id_token for use as access token, adding fields"""
        final = self.to_dict()
        # Access tokens remain bearer tokens not DPoP, should not have key-binding cnf
        final.pop("cnf", None)
        client_id = client_audience(provider, token)
        resource = resource_audience(token)
        if resource is not None:
            # Restricted to a resource: the resource is the audience, and the client is
            # identified separately (RFC 8707 section 2, RFC 9068 section 2.2)
            final["aud"] = resource
            final["client_id"] = client_id
        final["azp"] = client_id
        final["uid"] = generate_id()
        final.setdefault("scope", " ".join(token.scope))
        return provider.encode(final)

    def to_jwt(self, provider: OAuth2Provider, jwt_type: str | None = None) -> str:
        """Shortcut to encode id_token to jwt, signed by self.provider"""
        return provider.encode(self.to_dict(), jwt_type=jwt_type)
