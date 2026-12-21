from uuid import uuid4

from django.db import models
from django.templatetags.static import static
from django.utils.translation import gettext_lazy as _
from jwt import InvalidTokenError, PyJWTError, decode
from rest_framework.serializers import Serializer

from authentik.core.models import User, default_token_key
from authentik.crypto.models import CertificateKeyPair
from authentik.endpoints.models import (
    Connector,
    Device,
    DeviceAccessGroup,
    DeviceConnection,
    DeviceUserBinding,
)
from authentik.flows.stage import StageView
from authentik.lib.generators import generate_id, generate_key
from authentik.lib.models import (
    ExpiringModel,
    InternallyManagedMixin,
    SerializerModel,
    SimpleThroughModel,
)
from authentik.lib.utils.time import timedelta_string_validator
from authentik.stages.authenticator.models import Device as Authenticator
lazy from authentik.endpoints.connectors.agent.api.connectors import AgentConnectorSerializer
lazy from authentik.endpoints.connectors.agent.api.enrollment_tokens import (
    EnrollmentTokenSerializer,
)
lazy from authentik.endpoints.connectors.agent.controller import AgentConnectorController
lazy from authentik.endpoints.connectors.agent.stage import AuthenticatorEndpointStageView


class AgentConnector(Connector):
    """Configure authentication and add device compliance using the authentik Agent."""

    refresh_interval = models.TextField(
        default="minutes=30",
        validators=[timedelta_string_validator],
    )

    auth_session_duration = models.TextField(
        default="hours=8", validators=[timedelta_string_validator]
    )
    auth_terminate_session_on_expiry = models.BooleanField(default=False)
    authorization_flow = models.ForeignKey(
        "authentik_flows.Flow", null=True, on_delete=models.SET_DEFAULT, default=None
    )
    jwt_federation_providers = models.ManyToManyField(
        "authentik_providers_oauth2.OAuth2Provider",
        blank=True,
        default=None,
        through="AgentConnectorJWTFederationProvider",
    )

    nss_uid_offset = models.PositiveIntegerField(default=1000)
    nss_gid_offset = models.PositiveIntegerField(default=1000)

    challenge_key = models.ForeignKey(CertificateKeyPair, on_delete=models.CASCADE, null=True)
    challenge_idle_timeout = models.TextField(
        validators=[timedelta_string_validator], default="seconds=5"
    )
    challenge_trigger_check_in = models.BooleanField(default=False)

    @property
    def icon_url(self):
        return static("dist/assets/icons/icon.svg")

    @property
    def serializer(self) -> type[Serializer]:
        return AgentConnectorSerializer

    @property
    def stage(self) -> type[StageView] | None:
        return AuthenticatorEndpointStageView

    @property
    def controller(self) -> type[AgentConnectorController]:
        return AgentConnectorController

    @property
    def component(self) -> str:
        return "ak-endpoints-connector-agent-form"

    class Meta:
        verbose_name = _("Agent Connector")
        verbose_name_plural = _("Agent Connectors")


class AgentConnectorJWTFederationProvider(SimpleThroughModel):
    agent_connector = models.ForeignKey(
        AgentConnector, on_delete=models.CASCADE, db_column="agentconnector_id"
    )
    oauth2_provider = models.ForeignKey(
        "authentik_providers_oauth2.OAuth2Provider",
        on_delete=models.CASCADE,
        db_column="oauth2provider_id",
    )

    class Meta:
        db_table = "authentik_endpoints_connectors_agent_agentconnector_jwt_fed2bc6"
        unique_together = (("agent_connector", "oauth2_provider"),)
        verbose_name = _("Agent Connector JWT Federation Provider")
        verbose_name_plural = _("Agent Connector JWT Federation Providers")

    def __str__(self):
        return (
            f"AgentConnectorJWTFederationProvider for AgentConnector {self.agent_connector_id} "
            f"and OAuth2Provider {self.oauth2_provider_id}."
        )


class AgentDeviceConnection(DeviceConnection):

    apple_key_exchange_key = models.TextField()
    apple_encryption_key = models.TextField()
    apple_enc_key_id = models.TextField()
    apple_signing_key = models.TextField()
    apple_sign_key_id = models.TextField()


class AgentDeviceUserBinding(DeviceUserBinding):

    apple_secure_enclave_key = models.TextField()
    apple_enclave_key_id = models.TextField()

    class Meta:
        verbose_name = _("Agent Device User binding")
        verbose_name_plural = _("Agent Device User bindings")


class DeviceToken(InternallyManagedMixin, ExpiringModel):
    """Per-device token used for authentication."""

    token_uuid = models.UUIDField(primary_key=True, default=uuid4)
    device = models.ForeignKey(AgentDeviceConnection, on_delete=models.CASCADE)
    key = models.TextField(default=generate_key)

    class Meta:
        verbose_name = _("Device Token")
        verbose_name_plural = _("Device Tokens")
        indexes = ExpiringModel.Meta.indexes + [
            models.Index(fields=["key"]),
        ]

    @classmethod
    def decode_device_jwt(
        cls, raw: str, device: Device, connector: Connector, required: list[str]
    ) -> dict:
        """Decode a JWT signed by `device` with any of its tokens for `connector`,
        raises the last validation error if no token validates it"""
        last_exc: PyJWTError = InvalidTokenError("No device token for connector")
        for key in cls.objects.filter(
            device__device=device,
            device__connector=connector,
        ).values_list("key", flat=True):
            try:
                return decode(
                    raw,
                    key=key,
                    algorithms=["HS512"],
                    issuer=device.identifier,
                    audience="goauthentik.io/platform/endpoint",
                    options={"require": required},
                )
            except PyJWTError as exc:
                last_exc = exc
        raise last_exc


class EnrollmentToken(ExpiringModel, SerializerModel):
    """Token used during enrollment, a device will receive
    a device token for further authentication"""

    token_uuid = models.UUIDField(primary_key=True, editable=False, default=uuid4)
    name = models.TextField()
    key = models.TextField(default=default_token_key)
    connector = models.ForeignKey(AgentConnector, on_delete=models.CASCADE)
    device_group = models.ForeignKey(
        DeviceAccessGroup, on_delete=models.SET_DEFAULT, default=None, null=True
    )

    @property
    def serializer(self) -> type[Serializer]:
        return EnrollmentTokenSerializer

    class Meta:
        verbose_name = _("Enrollment Token")
        verbose_name_plural = _("Enrollment Tokens")
        indexes = ExpiringModel.Meta.indexes + [
            models.Index(fields=["key"]),
        ]
        permissions = [
            ("view_enrollment_token_key", _("View token's key")),
        ]


class DeviceAuthenticationToken(InternallyManagedMixin, ExpiringModel):

    identifier = models.UUIDField(default=uuid4, primary_key=True)
    device = models.ForeignKey(Device, on_delete=models.CASCADE)
    device_token = models.ForeignKey(DeviceToken, on_delete=models.CASCADE)
    connector = models.ForeignKey(AgentConnector, on_delete=models.CASCADE)
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, default=None)
    token = models.TextField()
    exchanged = models.BooleanField(
        default=False,
        db_default=False,
        help_text=_(
            "Set once the token was exchanged for tokens of a federated provider (OS login"
            "handoff to the desktop agent), so it can only be exchanged once. The row itself stays,"
            "since Platform SSO keeps using it as its refresh token."
        ),
    )

    def __str__(self):
        return f"Device authentication token {self.identifier}"

    class Meta(ExpiringModel.Meta):
        verbose_name = _("Device authentication token")
        verbose_name_plural = _("Device authentication tokens")


class AppleNonce(InternallyManagedMixin, ExpiringModel):
    nonce = models.TextField()
    device_token = models.ForeignKey(DeviceToken, on_delete=models.CASCADE)

    class Meta(ExpiringModel.Meta):
        verbose_name = _("Apple Nonce")
        verbose_name_plural = _("Apple Nonces")


class AppleAuthorizationCode(InternallyManagedMixin, ExpiringModel):
    """Short-lived code issued by the authorize endpoint, exchanged for tokens."""

    code = models.TextField(default=generate_id)
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    connector = models.ForeignKey("AgentConnector", on_delete=models.CASCADE)
    # The device the code was issued to, it is the only one allowed to redeem it
    device_connection = models.ForeignKey(AgentDeviceConnection, on_delete=models.CASCADE)
    state = models.TextField(default="")
    scope = models.TextField()

    class Meta(ExpiringModel.Meta):
        verbose_name = _("Apple Authorization Code")
        verbose_name_plural = _("Apple Authorization Codes")
        indexes = ExpiringModel.Meta.indexes + [
            models.Index(fields=["code"]),
        ]


class AppleUnlockKey(InternallyManagedMixin, ExpiringModel):
    """Server-provisioned EC256 key for Platform SSO v2.0 user_unlock."""

    identifier = models.UUIDField(primary_key=True, default=uuid4)
    device_user = models.ForeignKey(AgentDeviceUserBinding, on_delete=models.CASCADE)
    private_key = models.TextField()
    certificate_der = models.TextField(default="")

    class Meta(ExpiringModel.Meta):
        verbose_name = _("Apple Unlock Key")
        verbose_name_plural = _("Apple Unlock Keys")


class AppleIndependentSecureEnclave(Authenticator):
    """A device-independent secure enclave key, used by Tap-to-login"""

    uuid = models.UUIDField(primary_key=True, default=uuid4)

    apple_secure_enclave_key = models.TextField()
    apple_enclave_key_id = models.TextField()
    device_type = models.TextField()

    class Meta:
        verbose_name = _("Apple Independent Secure Enclave")
        verbose_name_plural = _("Apple Independent Secure Enclaves")
