"""OpenID Connect OAuth Views"""

from typing import Any

from jwt import PyJWTError, decode, get_unverified_header
from requests.auth import AuthBase, HTTPBasicAuth

from authentik.lib.jwt_mldsa import key_from_jwk
from authentik.sources.oauth.clients.oauth2 import UserprofileHeaderAuthClient
from authentik.sources.oauth.models import AuthorizationCodeAuthMethod, OAuthSource
from authentik.sources.oauth.types.registry import SourceType, registry
from authentik.sources.oauth.views.callback import OAuthCallback
from authentik.sources.oauth.views.redirect import OAuthRedirect


class OpenIDConnectOAuthRedirect(OAuthRedirect):
    """OpenIDConnect OAuth2 Redirect"""

    def get_additional_parameters(self, source: OAuthSource):  # pragma: no cover
        return {
            "scope": ["openid", "email", "profile"],
        }


class OpenIDConnectClient(UserprofileHeaderAuthClient):
    def get_access_token_args(self, callback: str | None, code: str | None) -> dict[str, Any]:
        args = super().get_access_token_args(callback, code)
        client_id = self.get_client_id()
        client_secret = self.get_client_secret()
        if self.source.authorization_code_auth_method == AuthorizationCodeAuthMethod.POST_BODY:
            args["client_id"] = client_id
            if client_secret:
                args["client_secret"] = client_secret
        elif client_secret:
            # Basic auth, credentials are sent in the header
            args.pop("client_id", None)
            args.pop("client_secret", None)
        return args

    def get_access_token_auth(self) -> AuthBase | None:
        client_secret = self.get_client_secret()
        if (
            self.source.authorization_code_auth_method == AuthorizationCodeAuthMethod.BASIC_AUTH
            and client_secret
        ):
            return HTTPBasicAuth(self.get_client_id(), client_secret)
        return None

    def get_profile_info(self, token: dict[str, str]) -> dict[str, Any] | None:
        profile = super().get_profile_info(token)
        if profile:
            return profile
        if "id_token" not in token:
            self.logger.warning("no id_token given")
            return None
        id_token = token["id_token"]
        try:
            raw = get_unverified_header(id_token)
            jwk = [
                key for key in self.source.oidc_jwks.get("keys", []) if key.get("kid") == raw["kid"]
            ][0]
            key, _ = key_from_jwk(jwk)
            return decode(
                id_token,
                key=key,
                algorithms=[raw["alg"]],
                audience=self.get_client_id(),
                options={"verify_iss": False},
            )
        except (PyJWTError, IndexError, ValueError) as exc:
            self.logger.warning("Failed to decode id_token", exc=exc)
            return None


class OpenIDConnectOAuth2Callback(OAuthCallback):
    """OpenIDConnect OAuth2 Callback"""

    client_class = OpenIDConnectClient

    def get_user_id(self, info: dict[str, str]) -> str:
        return str(info.get("sub") or info.get("id"))


@registry.register()
class OpenIDConnectType(SourceType):
    """OpenIDConnect Type definition"""

    callback_view = OpenIDConnectOAuth2Callback
    redirect_view = OpenIDConnectOAuthRedirect
    verbose_name = "OpenID Connect"
    name = "openidconnect"

    urls_customizable = True
    requires_client_secret = False

    def get_base_user_properties(self, info: dict[str, Any], **kwargs) -> dict[str, Any]:
        return {
            "username": info.get("nickname", info.get("preferred_username")),
            "email": info.get("email"),
            "name": info.get("name"),
            "groups": info.get("groups", []),
        }
