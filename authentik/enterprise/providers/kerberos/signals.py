"""Kerberos provider signals: recompute ticket decisions when their inputs change"""

from collections.abc import Iterable
from typing import Any

from django.db.models.signals import m2m_changed, post_delete, post_save, pre_save
from django.dispatch import receiver

from authentik.core.models import Group, User
from authentik.enterprise.providers.kerberos.models import KerberosProvider, KerberosService
from authentik.enterprise.providers.kerberos.tasks import schedule_policy_compute
from authentik.policies.models import Policy, PolicyBinding

# User fields the decisions depend on: eligibility (is_active, type), the TEMPORARY username
# mapping (username), and what expression policies most commonly read (attributes). A save that
# changes none of them, such as a login writing last_login, doesn't trigger a compute.
USER_FIELDS = ("is_active", "username", "type", "attributes")
M2M_ACTIONS = ("post_add", "post_remove", "post_clear")


def _schedule(provider_pks: Iterable[int]):
    for pk in set(provider_pks):
        schedule_policy_compute(pk)


def _schedule_all(with_services: bool = False):
    providers = KerberosProvider.objects.all()
    if with_services:
        providers = providers.filter(services__isnull=False)
    _schedule(providers.values_list("pk", flat=True).distinct())


def _schedule_for_targets(target_pks: Iterable[Any]):
    _schedule(
        KerberosService.objects.filter(pk__in=list(target_pks)).values_list(
            "provider_id", flat=True
        )
    )


@receiver(post_save, sender=KerberosProvider)
def kerberos_provider_post_save(sender, instance: KerberosProvider, **_):
    """A new realm needs decisions before its outpost can issue any ticket"""
    schedule_policy_compute(instance.pk)


@receiver(post_save, sender=KerberosService)
@receiver(post_delete, sender=KerberosService)
def kerberos_service_changed(sender, instance: KerberosService, **_):
    schedule_policy_compute(instance.provider_id)


@receiver(pre_save, sender=PolicyBinding)
def kerberos_binding_pre_save(sender, instance: PolicyBinding, **_):
    """Remember the previous target, so moving a binding off a service recomputes it too"""
    instance._kerberos_previous_target_id = (
        PolicyBinding.objects.filter(pk=instance.pk).values_list("target_id", flat=True).first()
        if not instance._state.adding
        else None
    )


@receiver(post_save, sender=PolicyBinding)
@receiver(post_delete, sender=PolicyBinding)
def kerberos_binding_changed(sender, instance: PolicyBinding, **_):
    targets = {instance.target_id, getattr(instance, "_kerberos_previous_target_id", None)}
    _schedule_for_targets(target for target in targets if target)


@receiver(post_save)
def kerberos_policy_post_save(sender, instance: Any, **_):
    """A policy bound to a service changed. Deleting one deletes its bindings, which
    triggers through the binding receiver."""
    if not isinstance(instance, Policy):
        return
    _schedule_for_targets(
        PolicyBinding.objects.filter(policy_id=instance.pk).values_list("target_id", flat=True)
    )


@receiver(m2m_changed, sender=User.groups.through)
def kerberos_membership_changed(sender, action: str, **_):
    """Group membership changed, from either side"""
    if action not in M2M_ACTIONS:
        return
    _schedule_all(with_services=True)


@receiver(m2m_changed, sender=Group.parents.through)
def kerberos_group_hierarchy_changed(sender, action: str, **_):
    """Changing a group's parents changes who's in the parents' descendants"""
    if action not in M2M_ACTIONS:
        return
    _schedule_all(with_services=True)


@receiver(post_save, sender=Group)
@receiver(post_delete, sender=Group)
def kerberos_group_changed(sender, instance: Group, **_):
    _schedule_all(with_services=True)


@receiver(pre_save, sender=User)
def kerberos_user_pre_save(sender, instance: User, update_fields=None, **_):
    """Work out whether this save changes anything the decisions depend on"""
    instance._kerberos_policy_dirty = False
    if update_fields is not None and not set(update_fields) & set(USER_FIELDS):
        return
    if not KerberosProvider.objects.exists():
        return
    if instance._state.adding:
        instance._kerberos_policy_dirty = True
        return
    previous = User.objects.filter(pk=instance.pk).values(*USER_FIELDS).first()
    instance._kerberos_policy_dirty = previous is None or any(
        previous[field] != getattr(instance, field) for field in USER_FIELDS
    )


@receiver(post_save, sender=User)
def kerberos_user_post_save(sender, instance: User, **_):
    if getattr(instance, "_kerberos_policy_dirty", False):
        _schedule_all()


@receiver(post_delete, sender=User)
def kerberos_user_post_delete(sender, instance: User, **_):
    _schedule_all()
