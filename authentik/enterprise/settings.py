"""Enterprise additional settings"""

INSTALLED_APPS = [
    "authentik.enterprise.agents.apps.AuthentikEnterpriseAgentsConfig",
    "authentik.enterprise.audit.apps.AuthentikEnterpriseAuditConfig",
    "authentik.enterprise.endpoints.connectors.agent.apps.AuthentikEnterpriseEndpointsConnectorAgentAppConfig",
    "authentik.enterprise.endpoints.connectors.applivery.apps.AuthentikEnterpriseEndpointsConnectorAppliveryAppConfig",
    "authentik.enterprise.endpoints.connectors.fleet.apps.AuthentikEnterpriseEndpointsConnectorFleetAppConfig",
    "authentik.enterprise.endpoints.connectors.google_chrome.apps.AuthentikEndpointsConnectorGoogleChromeAppConfig",
    "authentik.enterprise.endpoints.connectors.microsoft_intune.apps.AuthentikEnterpriseEndpointsConnectorMicrosoftIntuneAppConfig",
    "authentik.enterprise.lifecycle.apps.LifecycleConfig",
    "authentik.enterprise.policies.unique_password.apps.AuthentikEnterprisePoliciesUniquePasswordConfig",
    "authentik.enterprise.providers.google_workspace.apps.AuthentikEnterpriseProviderGoogleConfig",
    "authentik.enterprise.providers.microsoft_entra.apps.AuthentikEnterpriseProviderMicrosoftEntraConfig",
    "authentik.enterprise.providers.radius.apps.AuthentikEnterpriseProviderRadiusConfig",
    "authentik.enterprise.providers.scim.apps.AuthentikEnterpriseProviderSCIMConfig",
    "authentik.enterprise.providers.ssf.apps.AuthentikEnterpriseProviderSSF",
    "authentik.enterprise.providers.ws_federation.apps.AuthentikEnterpriseProviderWSFederatopm",
    "authentik.enterprise.reports.apps.ReportsConfig",
    "authentik.enterprise.requests.apps.AuthentikEnterpriseRequestsConfig",
    "authentik.enterprise.stages.account_lockdown.apps.AuthentikEnterpriseStageAccountLockdownConfig",
    "authentik.enterprise.stages.authenticator_endpoint_gdtc.apps.AuthentikStageAuthenticatorEndpointConfig",
    "authentik.enterprise.stages.mtls.apps.AuthentikEnterpriseStageMTLSConfig",
    "authentik.enterprise.stages.source.apps.AuthentikEnterpriseStageSourceConfig",
]

MIDDLEWARE = [
    "authentik.enterprise.middleware.EnterpriseMiddleware",
    "authentik.enterprise.required_actions.middleware.RequiredActionsMiddleware",
]
