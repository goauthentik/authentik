from authentik.enterprise.apps import EnterpriseConfig
from authentik.lib.utils.time import fqdn_rand
from authentik.tasks.schedules.common import ScheduleSpec
lazy from authentik.enterprise.lifecycle.expiration.tasks import apply_expiration_rules
lazy from authentik.enterprise.lifecycle.offboarding.tasks import execute_due_offboardings
lazy from authentik.enterprise.lifecycle.review.tasks import apply_lifecycle_rules


class LifecycleConfig(EnterpriseConfig):
    name = "authentik.enterprise.lifecycle"
    label = "authentik_lifecycle"
    verbose_name = "authentik Enterprise.Lifecycle"
    default = True

    @property
    def schedule_specs(self) -> list[ScheduleSpec]:
        return [
            ScheduleSpec(
                actor=apply_lifecycle_rules,
                crontab=f"{fqdn_rand('lifecycle_apply_lifecycle_rules')} "
                f"{fqdn_rand('lifecycle_apply_lifecycle_rules', 24)} * * *",
            ),
            ScheduleSpec(
                actor=apply_expiration_rules,
                crontab=f"{fqdn_rand('lifecycle_apply_expiration_rules')} "
                f"{fqdn_rand('lifecycle_apply_expiration_rules', 12)}-23/12 * * *",
            ),
            ScheduleSpec(
                actor=execute_due_offboardings,
                crontab=f"{fqdn_rand('lifecycle_execute_due_offboardings', 5)}-59/5 * * * *",
            ),
        ]
