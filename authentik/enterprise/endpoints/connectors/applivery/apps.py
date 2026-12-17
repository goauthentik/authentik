"""authentik endpoints app config"""

from authentik.enterprise.apps import EnterpriseConfig


class AuthentikEnterpriseEndpointsConnectorAppliveryAppConfig(EnterpriseConfig):
    """authentik endpoints app config"""

    name = "authentik.enterprise.endpoints.connectors.applivery"
    label = "authentik_endpoints_connectors_applivery"
    verbose_name = "authentik Enterprise.Endpoints.Connectors.Applivery"
    default = True
