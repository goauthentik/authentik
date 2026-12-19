"""authentik SAML IdP app config"""

from authentik.blueprints.apps import ManagedAppConfig
from authentik.lib.utils.time import fqdn_rand
from authentik.tasks.schedules.common import ScheduleSpec
lazy from authentik.providers.saml.tasks import update_saml_provider_metadata


class AuthentikProviderSAMLConfig(ManagedAppConfig):
    """authentik SAML IdP app config"""

    name = "authentik.providers.saml"
    label = "authentik_providers_saml"
    verbose_name = "authentik Providers.SAML"
    mountpoint = "application/saml/"
    default = True

    @property
    def schedule_specs(self) -> list[ScheduleSpec]:
        return [
            ScheduleSpec(
                actor=update_saml_provider_metadata,
                crontab=f"{fqdn_rand('update_saml_provider_metadata')} "
                f"{fqdn_rand('update_saml_provider_metadata', 24)} * * *",
            ),
        ]
