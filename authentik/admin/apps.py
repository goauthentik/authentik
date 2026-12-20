"""authentik admin app config"""

from django.db import DEFAULT_DB_ALIAS
from django.db.models.signals import post_migrate
from prometheus_client import Info
lazy from django.core.exceptions import ValidationError
lazy from packaging.version import parse

from authentik.blueprints.apps import ManagedAppConfig
from authentik.lib.config import CONFIG
from authentik.lib.utils.time import fqdn_rand
from authentik.outposts.apps import MANAGED_OUTPOST
from authentik.tasks.schedules.common import ScheduleSpec
lazy from authentik.admin.models import SystemSettings
lazy from authentik.admin.tasks import LOCAL_VERSION, update_latest_version
lazy from authentik.admin.utils import get_system_settings, normalize_base_url
lazy from authentik.events.models import EventAction, Notification
lazy from authentik.outposts.models import Outpost

PROM_INFO = Info("authentik_version", "Currently running authentik version")


def ensure_system_settings(*args, using=DEFAULT_DB_ALIAS, **kwargs):
    """Make sure the system settings exist"""
    SystemSettings.objects.using(using).get_or_create(pk=True)


class AuthentikAdminConfig(ManagedAppConfig):
    """authentik admin app config"""

    name = "authentik.admin"
    label = "authentik_admin"
    verbose_name = "authentik Admin"
    default = True

    @ManagedAppConfig.reconcile
    def system_settings(self):
        """Make sure the system settings exist, especially after a migration"""
        post_migrate.connect(ensure_system_settings)
        ensure_system_settings()
        self._backfill_base_url()

    def _backfill_base_url(self):
        """Backfill base_url when it hasn't been set yet. Sources: AUTHENTIK_WEB__BASE_URL config
        value, then the embedded outpost's configured host."""
        settings = get_system_settings()
        if settings.base_url:
            return  # Already set
        base_url = normalize_base_url(CONFIG.get("web.base_url", ""))
        if not base_url:
            outpost = Outpost.objects.filter(managed=MANAGED_OUTPOST).first()
            if outpost:
                base_url = normalize_base_url(outpost.config.authentik_host)
        if base_url:
            try:
                SystemSettings._meta.get_field("base_url").run_validators(base_url)
            except ValidationError:
                self.logger.warning("Discarding invalid base_url", base_url=base_url)
                base_url = ""
        if not base_url:  # No source available
            return
        SystemSettings.objects.filter(pk=settings.pk).update(base_url=base_url)
        self.logger.info("Backfilled base_url", base_url=base_url)

    @ManagedAppConfig.reconcile
    def clear_update_notifications(self):
        """Clear update notifications on startup if the notification was for the version
        we're running now."""
        for notification in Notification.objects.filter(event__action=EventAction.UPDATE_AVAILABLE):
            if "new_version" not in notification.event.context:
                continue
            notification_version = notification.event.context["new_version"]
            if LOCAL_VERSION >= parse(notification_version):
                notification.delete()

    @property
    def schedule_specs(self) -> list[ScheduleSpec]:
        return [
            ScheduleSpec(
                actor=update_latest_version,
                crontab=f"{fqdn_rand('admin_latest_version')} * * * *",
                paused=CONFIG.get_bool("disable_update_check"),
            ),
        ]
