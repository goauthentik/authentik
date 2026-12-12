"""Kerberos provider app config"""

from authentik.enterprise.apps import EnterpriseConfig


class AuthentikEnterpriseProviderKerberos(EnterpriseConfig):
    """authentik enterprise Kerberos provider app config"""

    name = "authentik.enterprise.providers.kerberos"
    label = "authentik_providers_kerberos"
    verbose_name = "authentik Enterprise.Providers.Kerberos"
    default = True
