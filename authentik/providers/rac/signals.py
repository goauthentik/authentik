"""RAC Signals"""

from channels.layers import get_channel_layer
from django.core.cache import cache
from django.db.models import Model
from django.db.models.signals import m2m_changed, post_delete, post_save, pre_delete
from django.dispatch import receiver

from authentik.core.models import Application, AuthenticatedSession, Group, User
from authentik.endpoints.models import Device, DeviceAccessGroup
from authentik.policies.models import Policy, PolicyBinding
from authentik.providers.rac.api.devices import DEVICE_ACCESS_CACHE_PREFIX
from authentik.providers.rac.consumer_client import (
    build_rac_client_group_session,
    build_rac_client_group_token,
)
from authentik.providers.rac.models import ConnectionToken, RACProvider

DEVICE_ACCESS_MODELS = (
    Application,
    Device,
    DeviceAccessGroup,
    Group,
    Policy,
    PolicyBinding,
    RACProvider,
    User,
)


@receiver(pre_delete, sender=AuthenticatedSession)
def user_session_deleted(sender, instance: AuthenticatedSession, **_):
    layer = get_channel_layer()
    layer.group_send_blocking(
        build_rac_client_group_session(instance.session.session_key),
        {"type": "event.disconnect", "reason": "session_logout"},
    )


@receiver(pre_delete, sender=ConnectionToken)
def pre_delete_connection_token_disconnect(sender, instance: ConnectionToken, **_):
    """Disconnect session when connection token is deleted"""
    layer = get_channel_layer()
    layer.group_send_blocking(
        build_rac_client_group_token(instance.token),
        {"type": "event.disconnect", "reason": "token_delete"},
    )


@receiver([post_save, post_delete])
@receiver(m2m_changed, sender=User.groups.through)
@receiver(m2m_changed, sender=Group.parents.through)
def clear_device_access_cache(sender: type[Model], instance: Model, update_fields=None, **_):
    """Clear the cached device list when anything that decides device access changes"""
    # Not filtered by sender, as signals for policies and bindings are sent by their subclasses
    if not isinstance(instance, DEVICE_ACCESS_MODELS):
        return
    # Saved on every login, and doesn't affect access
    if isinstance(instance, User) and update_fields and set(update_fields) <= {"last_login"}:
        return
    # A single trailing wildcard is a prefix match; more wildcards would scan the cache with a regex
    keys = cache.keys(f"{DEVICE_ACCESS_CACHE_PREFIX}*")
    cache.delete_many(keys)
