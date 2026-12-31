"""Patreon OAuth Views"""

from typing import Any, cast
from urllib.parse import urlencode

from authentik.sources.oauth.clients.oauth2 import UserprofileHeaderAuthClient
from authentik.sources.oauth.models import AuthorizationCodeAuthMethod, OAuthSource
from authentik.sources.oauth.types.registry import SourceType, registry
from authentik.sources.oauth.views.callback import OAuthCallback
from authentik.sources.oauth.views.redirect import OAuthRedirect


class PatreonOAuthRedirect(OAuthRedirect):
    """Patreon OAuth2 Redirect"""

    def get_additional_parameters(self, source: OAuthSource):  # pragma: no cover
        # https://docs.patreon.com/#scopes
        return {
            "scope": ["identity", "identity[email]"],
        }


class PatreonOAuthCallback(OAuthCallback):
    """Patreon OAuth2 Callback"""

    client_class = UserprofileHeaderAuthClient

    def get_user_id(self, info: dict[str, Any]) -> str | None:
        return cast(str | None, info.get("data", {}).get("id"))


@registry.register()
class PatreonType(SourceType):
    """OpenIDConnect Type definition"""

    callback_view = PatreonOAuthCallback
    redirect_view = PatreonOAuthRedirect
    verbose_name = "Patreon"
    name = "patreon"

    authorization_url = "https://www.patreon.com/oauth2/authorize"
    access_token_url = "https://www.patreon.com/api/oauth2/token"  # nosec
    profile_url = f"https://www.patreon.com/api/oauth2/v2/identity?{urlencode({
        "fields[user]": ",".join(["vanity","email","full_name"])
    })}"

    authorization_code_auth_method = AuthorizationCodeAuthMethod.POST_BODY

    def get_base_user_properties(self, info: dict[str, Any], **kwargs) -> dict[str, Any]:
        return {
            "username": info.get("data", {}).get("attributes", {}).get("vanity")
            or info.get("data", {}).get("id"),
            "email": info.get("data", {}).get("attributes", {}).get("email"),
            "name": info.get("data", {}).get("attributes", {}).get("full_name"),
        }
