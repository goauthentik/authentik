"""WebAuthn stage"""

from ipaddress import ip_address
from re import fullmatch
from urllib.parse import urlparse
from uuid import uuid4

from cryptography.x509 import Certificate, load_pem_x509_certificate
from django.contrib.auth import get_user_model
from django.contrib.postgres.fields.array import ArrayField
from django.core.exceptions import ValidationError
from django.core.validators import validate_domain_name
from django.db import models
from django.utils.timezone import now
from django.utils.translation import gettext_lazy as _
from django.views import View
from rest_framework.serializers import BaseSerializer, Serializer
from webauthn.helpers.base64url_to_bytes import base64url_to_bytes
from webauthn.helpers.structs import PublicKeyCredentialDescriptor

from authentik.core.types import UserSettingSerializer
from authentik.flows.models import ConfigurableStage, FriendlyNamedStage, Stage
from authentik.lib.models import InternallyManagedMixin, SerializerModel, SimpleThroughModel
from authentik.stages.authenticator.models import Device
from authentik.stages.authenticator_webauthn.utils import validate_webauthn_origin

UNKNOWN_DEVICE_TYPE_AAGUID = "00000000-0000-0000-0000-000000000000"

ANDROID_ORIGIN_PREFIX = "android:apk-key-hash:"
HTTPS_DEFAULT_PORT = 443


def validate_rp_origin(origin: str):
    """Validate a single WebAuthn origin: either an exact `https://` web origin
    (no path, no wildcards) or an Android APK key hash origin."""
    if origin.startswith(ANDROID_ORIGIN_PREFIX):
        key_hash = origin.removeprefix(ANDROID_ORIGIN_PREFIX)
        if not fullmatch(r"[A-Za-z0-9_-]+={0,2}", key_hash):
            raise ValidationError(
                _("Invalid Android origin, expected android:apk-key-hash:<base64url>.")
            )
        return
    parsed = urlparse(origin)
    if parsed.scheme != "https":
        raise ValidationError(
            _("Origin must be an https:// origin or an android:apk-key-hash: origin.")
        )
    if not parsed.netloc or parsed.path or parsed.params or parsed.query or parsed.fragment:
        raise ValidationError(
            _("Origin must not contain a path, query or fragment (e.g. https://sso.example.com).")
        )
    if "*" in parsed.netloc:
        raise ValidationError(_("Wildcards are not allowed in origins."))
    if parsed.username is not None or parsed.password is not None:
        raise ValidationError(_("Origins must not contain credentials."))
    try:
        port = parsed.port
    except ValueError:
        raise ValidationError(_("Origin contains an invalid port.")) from None
    if not parsed.hostname:
        raise ValidationError(_("Origin must contain a host."))
    # Browsers serialize origins without the default port; an explicit :443 never matches
    if port == HTTPS_DEFAULT_PORT:
        raise ValidationError(_("Origins must not contain the default port (443)."))
    try:
        ip_address(parsed.hostname)
    except ValueError:
        pass
    else:
        raise ValidationError(
            _("IP addresses are not allowed in origins, as RP IDs must be domain names.")
        )
    if origin != origin.lower():
        raise ValidationError(_("Origin must be lowercase."))


class WebAuthnRPConfig(SerializerModel):
    """WebAuthn Relying Party configuration. When assigned to one or more brands, WebAuthn
    ceremonies on those brands use a fixed RP ID and an explicit list of allowed origins
    instead of deriving both from the request, enabling one passkey to be shared across
    several domains via Related Origin Requests (WebAuthn Level 3)."""

    rp_config_uuid = models.UUIDField(primary_key=True, editable=False, default=uuid4)

    name = models.TextField(unique=True)
    rp_id = models.TextField(
        unique=True,
        validators=[validate_domain_name],
        help_text=_(
            "WebAuthn Relying Party ID that credentials are bound to. "
            "Cannot be changed after creation, as doing so invalidates all "
            "credentials registered for it."
        ),
    )
    origins = ArrayField(
        models.TextField(),
        default=list,
        help_text=_(
            "Origins allowed to perform WebAuthn ceremonies for this RP ID. "
            "Web origins are listed in the Related Origin Requests document served at "
            "https://<RP ID>/.well-known/webauthn. Entries must be exact https:// origins "
            "or android:apk-key-hash: origins; browsers only honor origins whose count of "
            "distinct registrable-domain labels is at most 5."
        ),
    )

    @property
    def serializer(self) -> type[BaseSerializer]:
        from authentik.stages.authenticator_webauthn.api.rp_configs import (
            WebAuthnRPConfigSerializer,
        )

        return WebAuthnRPConfigSerializer

    def __str__(self) -> str:
        return f"WebAuthn RP Config {self.name} ({self.rp_id})"

    class Meta:
        verbose_name = _("WebAuthn RP Config")
        verbose_name_plural = _("WebAuthn RP Configs")


class UserVerification(models.TextChoices):
    """The degree to which the Relying Party wishes to verify a user's identity.

    Members:
        `REQUIRED`: User verification must occur
        `PREFERRED`: User verification would be great, but if not that's okay too
        `DISCOURAGED`: User verification should not occur, but it's okay if it does

    https://www.w3.org/TR/webauthn-2/#enumdef-userverificationrequirement
    """

    REQUIRED = "required"
    PREFERRED = "preferred"
    DISCOURAGED = "discouraged"


class ResidentKeyRequirement(models.TextChoices):
    """The Relying Party's preference for the authenticator to create a dedicated "client-side"
    credential for it. Requiring an authenticator to store a dedicated credential should not be
    done lightly due to the limited storage capacity of some types of authenticators.

    Members:
        `DISCOURAGED`: The authenticator should not create a dedicated credential
        `PREFERRED`: The authenticator can create and store a dedicated credential, but if it
            doesn't that's alright too
        `REQUIRED`: The authenticator MUST create a dedicated credential. If it cannot, the RP
            is prepared for an error to occur.

    https://www.w3.org/TR/webauthn-2/#enum-residentKeyRequirement
    """

    DISCOURAGED = "discouraged"
    PREFERRED = "preferred"
    REQUIRED = "required"


class AuthenticatorAttachment(models.TextChoices):
    """How an authenticator is connected to the client/browser.

    Members:
        `PLATFORM`: A non-removable authenticator, like TouchID or Windows Hello
        `CROSS_PLATFORM`: A "roaming" authenticator, like a YubiKey

    https://www.w3.org/TR/webauthn-2/#enumdef-authenticatorattachment
    """

    PLATFORM = "platform"
    CROSS_PLATFORM = "cross-platform"


class WebAuthnHint(models.TextChoices):
    """Hints to guide the browser in prioritizing the preferred authenticator during
    WebAuthn registration and authentication. Unlike authenticatorAttachment, hints are
    advisory and browsers may ignore them.

    Members:
        `SECURITY_KEY`: A portable FIDO2 authenticator, like a YubiKey
        `CLIENT_DEVICE`: The device WebAuthn is being called on, like TouchID or Windows Hello
        `HYBRID`: A platform authenticator on a mobile device, accessed via QR code

    https://w3c.github.io/webauthn/#enumdef-publickeycredentialhint
    """

    SECURITY_KEY = "security-key"
    CLIENT_DEVICE = "client-device"
    HYBRID = "hybrid"


class AuthenticatorWebAuthnStage(ConfigurableStage, FriendlyNamedStage, Stage):
    """Setup WebAuthn-based authentication for the user."""

    user_verification = models.TextField(
        choices=UserVerification.choices,
        default=UserVerification.PREFERRED,
    )
    resident_key_requirement = models.TextField(
        choices=ResidentKeyRequirement.choices,
        default=ResidentKeyRequirement.PREFERRED,
    )
    authenticator_attachment = models.TextField(  # noqa: DJ001
        choices=AuthenticatorAttachment.choices, default=None, null=True
    )

    hints = ArrayField(
        models.TextField(choices=WebAuthnHint.choices),
        default=list,
        blank=True,
    )

    device_type_restrictions = models.ManyToManyField(
        "WebAuthnDeviceType", blank=True, through="AuthenticatorWebAuthnStageDeviceTypeRestriction"
    )

    max_attempts = models.PositiveIntegerField(default=0)

    additional_accepted_origins = ArrayField(
        models.TextField(validators=[validate_webauthn_origin]),
        default=list,
        db_default=[],
        blank=True,
        help_text=_("Additional trusted origins for WebAuthn registration. Matched exactly."),
    )

    @property
    def serializer(self) -> type[BaseSerializer]:
        from authentik.stages.authenticator_webauthn.api.stages import (
            AuthenticatorWebAuthnStageSerializer,
        )

        return AuthenticatorWebAuthnStageSerializer

    @property
    def view(self) -> type[View]:
        from authentik.stages.authenticator_webauthn.stage import AuthenticatorWebAuthnStageView

        return AuthenticatorWebAuthnStageView

    @property
    def component(self) -> str:
        return "ak-stage-authenticator-webauthn-form"

    def ui_user_settings(self) -> UserSettingSerializer | None:
        return UserSettingSerializer(
            data={
                "title": self.friendly_name or str(self._meta.verbose_name),
                "component": "ak-user-settings-authenticator-webauthn",
            }
        )

    def __str__(self) -> str:
        return f"WebAuthn Authenticator Setup Stage {self.name}"

    class Meta:
        verbose_name = _("WebAuthn Authenticator Setup Stage")
        verbose_name_plural = _("WebAuthn Authenticator Setup Stages")


class WebAuthnDevice(SerializerModel, Device):
    """WebAuthn Device for a single user"""

    user = models.ForeignKey(get_user_model(), on_delete=models.CASCADE)

    name = models.TextField(max_length=200)
    credential_id = models.TextField(unique=True)
    public_key = models.TextField()
    sign_count = models.IntegerField(default=0)
    rp_id = models.CharField(max_length=253)

    created_on = models.DateTimeField(auto_now_add=True)
    last_t = models.DateTimeField(default=now)

    attestation_certificate_pem = models.TextField(null=True, default=None)
    attestation_certificate_fingerprint = models.TextField(null=True, default=None)
    aaguid = models.TextField(default=UNKNOWN_DEVICE_TYPE_AAGUID)
    device_type = models.ForeignKey(
        "WebAuthnDeviceType", on_delete=models.SET_DEFAULT, null=True, default=None
    )

    @property
    def descriptor(self) -> PublicKeyCredentialDescriptor:
        """Get a publickeydescriptor for this device"""
        return PublicKeyCredentialDescriptor(id=base64url_to_bytes(self.credential_id))

    @property
    def attestation_certificate(self) -> Certificate | None:
        if not self.attestation_certificate_pem:
            return None
        return load_pem_x509_certificate(self.attestation_certificate_pem.encode())

    def set_sign_count(self, sign_count: int) -> None:
        """Set the sign_count and update the last_t datetime."""
        self.sign_count = sign_count
        self.last_t = now()
        self.save()

    @property
    def serializer(self) -> Serializer:
        from authentik.stages.authenticator_webauthn.api.devices import WebAuthnDeviceSerializer

        return WebAuthnDeviceSerializer

    def __str__(self):
        return str(self.name) or str(self.user_id)

    class Meta:
        verbose_name = _("WebAuthn Device")
        verbose_name_plural = _("WebAuthn Devices")


class WebAuthnDeviceType(InternallyManagedMixin, SerializerModel):
    """WebAuthn device type, used to restrict which device types are allowed"""

    aaguid = models.UUIDField(primary_key=True, unique=True)

    description = models.TextField()
    icon = models.TextField(null=True)

    @property
    def serializer(self) -> Serializer:
        from authentik.stages.authenticator_webauthn.api.device_types import (
            WebAuthnDeviceTypeSerializer,
        )

        return WebAuthnDeviceTypeSerializer

    class Meta:
        verbose_name = _("WebAuthn Device type")
        verbose_name_plural = _("WebAuthn Device types")

    def __str__(self) -> str:
        return f"WebAuthn device type {self.description} ({self.aaguid})"


class AuthenticatorWebAuthnStageDeviceTypeRestriction(SimpleThroughModel):
    authenticator_webauthn_stage = models.ForeignKey(
        AuthenticatorWebAuthnStage,
        on_delete=models.CASCADE,
        db_column="authenticatorwebauthnstage_id",
    )
    device_type_restriction = models.ForeignKey(
        WebAuthnDeviceType,
        on_delete=models.CASCADE,
        db_column="webauthndevicetype_id",
    )

    class Meta:
        db_table = "authentik_stages_authenticator_webauthn_authenticatorwebaute3a7"
        unique_together = (("authenticator_webauthn_stage", "device_type_restriction"),)
        verbose_name = _("Authenticator WebAuthn Stage Device Type Restriction")
        verbose_name_plural = _("Authenticator WebAuthn Stage Device Type Restrictions")

    def __str__(self):
        return (
            "AuthenticatorWebAuthnStageDeviceTypeRestriction for AuthenticatorWebAuthnStage "
            f"{self.authenticator_webauthn_stage_id} "
            f"and WebAuthnDeviceType {self.device_type_restriction_id}."
        )
