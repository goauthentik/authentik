"""Kerberos provider app config"""

from authentik.enterprise.apps import EnterpriseConfig
from authentik.lib.utils.time import fqdn_rand
from authentik.tasks.schedules.common import ScheduleSpec


class AuthentikEnterpriseProviderKerberos(EnterpriseConfig):
    """authentik enterprise Kerberos provider app config"""

    name = "authentik.enterprise.providers.kerberos"
    label = "authentik_providers_kerberos"
    verbose_name = "authentik Enterprise.Providers.Kerberos"
    default = True

    @property
    def schedule_specs(self) -> list[ScheduleSpec]:
        from authentik.enterprise.providers.kerberos.tasks import kerberos_policy_compute_all

        return [
            ScheduleSpec(
                actor=kerberos_policy_compute_all,
                # Every 5 minutes. Outposts deny everything once decisions are older than the
                # provider's policy_max_age (at least 10 minutes).
                crontab=f"{fqdn_rand('providers_kerberos_policy', 5)}-59/5 * * * *",
                send_on_startup=True,
            ),
        ]
