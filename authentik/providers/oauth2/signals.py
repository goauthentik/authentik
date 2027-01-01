from django.core.cache import cache
from django.db.models.signals import post_save, pre_delete
from django.dispatch import receiver
from structlog.stdlib import get_logger

from authentik.common.oauth.constants import (
    OAUTH2_BINDING,
    PLAN_CONTEXT_OIDC_LOGOUT_IFRAME_SESSIONS,
    SCOPE_OFFLINE_ACCESS,
)
from authentik.core.models import AuthenticatedSession, ProviderPropertyMapping, User
from authentik.core.signals import deactivation_token_cleanup_inhibited
from authentik.flows.models import in_memory_stage
from authentik.providers.iframe_logout import IframeLogoutStageView
from authentik.providers.oauth2.models import (
    AccessToken,
    DeviceToken,
    OAuth2LogoutMethod,
    OAuth2SessionLogin,
    RefreshToken,
    ScopeMapping,
)
from authentik.providers.oauth2.tasks import backchannel_logout_notification_dispatch
from authentik.providers.oauth2.utils import build_frontchannel_logout_url
from authentik.providers.oauth2.views.provider import claims_cache_key
from authentik.stages.user_logout.models import UserLogoutStage
from authentik.stages.user_logout.stage import flow_pre_user_logout

LOGGER = get_logger()


@receiver(flow_pre_user_logout)
def handle_flow_pre_user_logout(sender, request, user, executor, **kwargs):
    """Handle SAML and OIDC frontchannel logout when user logs out via flow"""

    # Only proceed if this is actually a UserLogoutStage
    if not isinstance(executor.current_stage, UserLogoutStage):
        return

    if not user.is_authenticated:
        return

    auth_session = AuthenticatedSession.from_request(request, user)
    if not auth_session:
        return

    oidc_logins = (
        OAuth2SessionLogin.objects.filter(
            session=auth_session,
            provider__logout_method=OAuth2LogoutMethod.FRONTCHANNEL,
        )
        .exclude(provider__logout_uri="")
        .select_related("provider")
    )

    if not oidc_logins.exists():
        LOGGER.debug("No sessions requiring IFrame frontchannel logout")
        return

    session_key = auth_session.session.session_key if auth_session.session else None
    oidc_sessions = []

    for login in oidc_logins:
        logout_url = build_frontchannel_logout_url(login.provider, request, session_key)
        if logout_url:
            oidc_sessions.append(
                {
                    "url": logout_url,
                    "provider_name": login.provider.name,
                    "binding": OAUTH2_BINDING,
                    "provider_type": (
                        f"{login.provider._meta.app_label}.{login.provider._meta.model_name}"
                    ),
                }
            )

    if oidc_sessions:
        executor.plan.context[PLAN_CONTEXT_OIDC_LOGOUT_IFRAME_SESSIONS] = oidc_sessions

        # Stage already exists, don't reinject it
        if not any(
            binding.stage.view == IframeLogoutStageView for binding in executor.plan.bindings
        ):
            iframe_stage = in_memory_stage(IframeLogoutStageView)
            executor.plan.insert_stage(iframe_stage, index=1)

        LOGGER.debug("Oauth iframe sessions gathered")


@receiver(pre_delete, sender=AuthenticatedSession)
def user_session_deleted_oauth_backchannel_logout_and_tokens_removal(
    sender, instance: AuthenticatedSession, **_
):
    """Revoke tokens upon user logout"""
    LOGGER.debug("Sending back-channel logout notifications signal!", session=instance)

    access_tokens = AccessToken.objects.select_related("provider").filter(
        user=instance.user,
        session__session__session_key=instance.session.session_key,
    )

    # Look up RPs via the session's logins and not its tokens, as the RP's own session
    # usually outlives the access token it was issued.
    # Only send backchannel logout notifications for providers that have
    # logout_uri configured and backchannel logout method set
    backchannel_tokens = [
        (
            login.provider_id,
            login.iss,
            login.sub,
            instance.session.session_key,
        )
        for login in OAuth2SessionLogin.objects.select_related("provider").filter(session=instance)
        if login.provider.logout_uri
        and login.provider.logout_method == OAuth2LogoutMethod.BACKCHANNEL
    ]

    if backchannel_tokens:
        backchannel_logout_notification_dispatch.send(revocations=backchannel_tokens)

    # Access tokens granted with offline_access are meant to outlive the
    # browser session, like the refresh token issued alongside them. Detach
    # them from the session instead of deleting them, so they stay valid
    # until their own expiry. All other access tokens are removed with
    # the session.
    offline_token_pks = [
        token.pk for token in access_tokens if SCOPE_OFFLINE_ACCESS in token.scope
    ]
    if offline_token_pks:
        AccessToken.objects.filter(pk__in=offline_token_pks).update(session=None)
    access_tokens.exclude(pk__in=offline_token_pks).delete()


@receiver(post_save, sender=User)
def user_deactivated(sender, instance: User, **_):
    """Remove user tokens when deactivated"""
    if instance.is_active:
        return
    if deactivation_token_cleanup_inhibited():
        return
    AccessToken.objects.including_expired().filter(user=instance).delete()
    RefreshToken.objects.including_expired().filter(user=instance).delete()
    DeviceToken.objects.including_expired().filter(user=instance).delete()


@receiver(post_save, sender=ScopeMapping)
@receiver(post_save, sender=ProviderPropertyMapping)
def scope_mapping_post_save_cache(sender, instance: ScopeMapping | ProviderPropertyMapping, **_):
    """Clean up provider config claims cache"""
    keys = []
    if isinstance(instance, ScopeMapping):
        for provider in instance.provider_set.all():
            keys.append(claims_cache_key(provider))
    if isinstance(instance, ProviderPropertyMapping):
        keys.append(claims_cache_key(instance.provider))
    cache.delete_many(keys)
