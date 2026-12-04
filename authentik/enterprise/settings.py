"""Enterprise additional settings"""

INSTALLED_APPS = [
    "authentik.enterprise.agents",
    "authentik.enterprise.audit",
    "authentik.enterprise.endpoints.connectors.agent",
    "authentik.enterprise.endpoints.connectors.fleet",
    "authentik.enterprise.endpoints.connectors.google_chrome",
    "authentik.enterprise.endpoints.connectors.microsoft_intune",
    "authentik.enterprise.lifecycle",
    "authentik.enterprise.policies.unique_password",
    "authentik.enterprise.providers.google_workspace",
    "authentik.enterprise.providers.microsoft_entra",
    "authentik.enterprise.providers.radius",
    "authentik.enterprise.providers.scim",
    "authentik.enterprise.providers.ssf",
    "authentik.enterprise.providers.ws_federation",
    "authentik.enterprise.reports",
    "authentik.enterprise.requests",
    "authentik.enterprise.stages.account_lockdown",
    "authentik.enterprise.stages.authenticator_endpoint_gdtc",
    "authentik.enterprise.stages.mtls",
    "authentik.enterprise.stages.source",
    "authentik.enterprise.stages.webauthn_enrollment",
]

MIDDLEWARE = [
    "authentik.enterprise.middleware.EnterpriseMiddleware",
    "authentik.enterprise.required_actions.middleware.RequiredActionsMiddleware",
]
