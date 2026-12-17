"""Kerberos ticket decision tasks"""

from django.core.cache import cache
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from dramatiq.actor import actor
from structlog.stdlib import get_logger

from authentik.enterprise.providers.kerberos.models import KerberosProvider
from authentik.enterprise.providers.kerberos.policy import compute_policy, save_snapshot
from authentik.outposts.tasks import outpost_send_update
from authentik.tasks.middleware import CurrentTask

LOGGER = get_logger()

# Set while a compute for the realm is queued and hasn't started. Triggers that arrive in that
# window are absorbed into the queued compute, which reads the database only after it clears
# the key. The timeout only matters if a queued task is lost; the periodic compute covers that.
CACHE_KEY_COMPUTE_PENDING = "goauthentik.io/providers/kerberos/policy/pending/%s"
COMPUTE_PENDING_TIMEOUT = 60


def schedule_policy_compute(provider_pk: int):
    """Queue a debounced compute for a realm once the current transaction commits"""

    def send():
        key = CACHE_KEY_COMPUTE_PENDING % provider_pk
        if not cache.add(key, True, timeout=COMPUTE_PENDING_TIMEOUT):
            return
        provider = KerberosProvider.objects.filter(pk=provider_pk).first()
        if not provider:
            cache.delete(key)
            return
        try:
            kerberos_policy_compute.send_with_options(
                args=(provider.pk,),
                rel_obj=provider,
                uid=provider.name,
            )
        except Exception:
            cache.delete(key)
            raise

    transaction.on_commit(send)


def update_policy(provider: KerberosProvider, push_unchanged: bool = False) -> bool:
    """Compute and store a realm's decisions, and tell its outposts to fetch them.

    Outposts are told when the version changed. With `push_unchanged` they're told anyway, so
    they pick up the new `computed_at`; without that, an outpost on its own 5 minute refresh
    could hold decisions up to about 10 minutes old, which the minimum max age would reject.
    Returns whether the version changed."""
    result = compute_policy(provider)
    snapshot, changed = save_snapshot(provider, result)
    if snapshot is None:
        LOGGER.debug("Newer Kerberos decisions already stored", provider=provider.name)
        return False
    if changed or push_unchanged:
        for outpost in provider.outpost_set.all():
            outpost_send_update.send_with_options(
                args=(outpost.pk,),
                rel_obj=outpost,
                uid=outpost.name,
            )
    return changed


@actor(description=_("Compute Kerberos ticket decisions for a realm."))
def kerberos_policy_compute(provider_pk: int):
    """Compute one realm's decisions after a change that may affect them"""
    cache.delete(CACHE_KEY_COMPUTE_PENDING % provider_pk)
    self = CurrentTask.get_task()
    provider = KerberosProvider.objects.filter(pk=provider_pk).first()
    if not provider:
        self.info("Provider no longer exists")
        return
    changed = update_policy(provider)
    self.info("Decisions changed" if changed else "Decisions unchanged")


@actor(
    description=_("Recompute Kerberos ticket decisions for every realm."),
    # The next scheduled run is the retry
    max_retries=0,
)
def kerberos_policy_compute_all():
    """Backstop for changes no signal sees: time-based or external expression policies, and
    keeping `computed_at` fresh so outposts don't treat a healthy realm as stale"""
    self = CurrentTask.get_task()
    for provider in KerberosProvider.objects.all():
        # One failing realm doesn't stop the others
        try:
            update_policy(provider, push_unchanged=True)
        except Exception as exc:  # noqa: BLE001
            self.error(exc, provider=provider.name)
