"""authentik delegated WebAuthn enrollment app config"""

from authentik.enterprise.apps import EnterpriseConfig


class AuthentikEnterpriseStageWebAuthnEnrollmentConfig(EnterpriseConfig):
    """authentik delegated WebAuthn enrollment app config"""

    name = "authentik.enterprise.stages.webauthn_enrollment"
    label = "authentik_stages_webauthn_enrollment"
    verbose_name = "authentik Enterprise.Stages.WebAuthn Enrollment"
    default = True
