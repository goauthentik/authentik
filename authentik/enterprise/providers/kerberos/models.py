"""Kerberos Provider"""

import re

from django.core.exceptions import ValidationError
from django.db import models
from django.templatetags.static import static
from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import Serializer

from authentik.core.models import Provider
from authentik.lib.models import SerializerModel
from authentik.lib.utils.time import timedelta_from_string, timedelta_string_validator
from authentik.outposts.models import OutpostModel
from authentik.policies.models import PolicyBindingModel

# Ticket, session and principal key enctypes are fixed to the RFC 8009 AES-SHA2 family.
# They are deliberately not model fields, so neither the API nor blueprints can loosen them.
# The outpost checks the same list before it renders the KDC config.
KERBEROS_ENCTYPES = (
    "aes256-cts-hmac-sha384-192",
    "aes128-cts-hmac-sha256-128",
)
KERBEROS_MASTER_KEY_TYPE = "aes256-cts-hmac-sha384-192"

# Upper-case labels of letters, digits and hyphens, separated by single dots. Anything else
# could break out of the generated kdc.conf.
REALM_PATTERN = re.compile(
    r"[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?)*"
)
REALM_MAX_LENGTH = 253


def validate_realm(value: str):
    """Check that a realm name is safe to render into the KDC config"""
    if len(value) > REALM_MAX_LENGTH or not REALM_PATTERN.fullmatch(value):
        raise ValidationError(
            _(
                "%(value)s is not a valid realm. Use upper-case letters, digits and hyphens, "
                "in labels separated by single dots, for example EXAMPLE.COM."
            ),
            params={"value": value},
        )


# The outpost receives lifetimes as whole seconds in a 32-bit signed integer
LIFETIME_MIN_SECONDS = 1
LIFETIME_MAX_SECONDS = 2**31 - 1


def lifetime_seconds(value: str) -> int:
    """A duration string as the whole seconds the outpost receives"""
    return int(timedelta_from_string(value).total_seconds())


def validate_lifetime(value: str):
    """Check that a duration string parses to between 1 second and 2**31-1 seconds"""
    timedelta_string_validator(value)
    seconds = lifetime_seconds(value)
    if seconds < LIFETIME_MIN_SECONDS:
        raise ValidationError(
            _("%(value)s must be at least one second."),
            params={"value": value},
        )
    if seconds > LIFETIME_MAX_SECONDS:
        raise ValidationError(
            _("%(value)s must be at most %(max)s seconds."),
            params={"value": value, "max": LIFETIME_MAX_SECONDS},
        )


# The outpost denies every ticket once its decisions are older than this. It must stay above the
# 5 minute recompute interval, or a healthy realm would flap between fresh and stale.
POLICY_MAX_AGE_MIN_SECONDS = 10 * 60


def validate_policy_max_age(value: str):
    """Check that a duration string parses to between 10 minutes and 2**31-1 seconds"""
    timedelta_string_validator(value)
    seconds = lifetime_seconds(value)
    if seconds < POLICY_MAX_AGE_MIN_SECONDS:
        raise ValidationError(
            _("%(value)s must be at least 10 minutes."),
            params={"value": value},
        )
    if seconds > LIFETIME_MAX_SECONDS:
        raise ValidationError(
            _("%(value)s must be at most %(max)s seconds."),
            params={"value": value, "max": LIFETIME_MAX_SECONDS},
        )


# Two or three components of letters, digits, dots, underscores and hyphens, without a realm.
# krb5_unparse_name prints these unescaped, so the outpost can compare strings exactly. A single
# component would print like a user principal and could collide with a username.
SERVICE_PRINCIPAL_PATTERN = re.compile(r"[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+){1,2}")
SERVICE_PRINCIPAL_MAX_LENGTH = 255
# The KDC's own principals, which must never be decided by authentik policy. Compared
# case-insensitively, so look-alikes can't be registered either.
RESERVED_SERVICE_FIRST_COMPONENTS = frozenset({"krbtgt", "kadmin", "kiprop", "wellknown"})
RESERVED_SERVICE_PRINCIPALS = frozenset({"k/m"})


def validate_service_principal(value: str):
    """Check that a service principal is safe to put in the outpost's decision set"""
    if len(value) > SERVICE_PRINCIPAL_MAX_LENGTH or not SERVICE_PRINCIPAL_PATTERN.fullmatch(value):
        raise ValidationError(
            _(
                "%(value)s is not a valid service principal. Use two or three components of "
                "letters, digits, '.', '_' and '-', separated by '/', without the realm, "
                "for example nfs/nfs.example.com."
            ),
            params={"value": value},
        )
    lowered = value.lower()
    if (
        lowered in RESERVED_SERVICE_PRINCIPALS
        or lowered.split("/")[0] in RESERVED_SERVICE_FIRST_COMPONENTS
    ):
        raise ValidationError(
            _("%(value)s is reserved for the KDC and cannot be registered as a service."),
            params={"value": value},
        )


class KerberosProvider(OutpostModel, Provider):
    """Run a Kerberos KDC for a realm managed by authentik."""

    realm = models.TextField(
        unique=True,
        validators=[validate_realm],
        help_text=_("Kerberos realm name, for example EXAMPLE.COM. Cannot be changed later."),
    )
    max_ticket_lifetime = models.TextField(
        default="hours=10",
        validators=[validate_lifetime],
        help_text=_("Maximum lifetime of a ticket (Format: hours=1;minutes=2;seconds=3)."),
    )
    max_renewable_lifetime = models.TextField(
        default="days=7",
        validators=[validate_lifetime],
        help_text=_(
            "Maximum renewable lifetime of a ticket (Format: hours=1;minutes=2;seconds=3)."
        ),
    )
    policy_max_age = models.TextField(
        default="minutes=30",
        db_default="minutes=30",
        validators=[validate_policy_max_age],
        help_text=_(
            "How old the outpost's ticket decisions may get before it denies every ticket. "
            "At least 10 minutes (Format: hours=1;minutes=2;seconds=3)."
        ),
    )

    @property
    def enctypes(self) -> list[str]:
        """Enctypes the KDC allows. Fixed, see KERBEROS_ENCTYPES."""
        return list(KERBEROS_ENCTYPES)

    @property
    def master_key_type(self) -> str:
        """Enctype of the realm master key. Fixed, see KERBEROS_MASTER_KEY_TYPE."""
        return KERBEROS_MASTER_KEY_TYPE

    @property
    def max_ticket_lifetime_seconds(self) -> int:
        return lifetime_seconds(self.max_ticket_lifetime)

    @property
    def max_renewable_lifetime_seconds(self) -> int:
        return lifetime_seconds(self.max_renewable_lifetime)

    @property
    def policy_max_age_seconds(self) -> int:
        return lifetime_seconds(self.policy_max_age)

    @property
    def launch_url(self) -> str | None:
        """A realm has no launch URL"""
        return None

    @property
    def component(self) -> str:
        return "ak-provider-kerberos-form"

    @property
    def icon_url(self) -> str | None:
        return static("authentik/sources/kerberos/light.png")

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.enterprise.providers.kerberos.api import KerberosProviderSerializer

        return KerberosProviderSerializer

    def clean(self):
        cleaned_data = super().clean()
        try:
            ticket = lifetime_seconds(self.max_ticket_lifetime)
            renewable = lifetime_seconds(self.max_renewable_lifetime)
        except ValueError, OverflowError:
            # Unparseable durations are rejected by the field validators
            return cleaned_data
        # The serializer enforces this too, but direct ORM writes must not be able to
        # store a renewable lifetime shorter than the ticket lifetime.
        if renewable < ticket:
            raise ValidationError(
                {
                    "max_renewable_lifetime": _(
                        "Must be at least as long as the maximum ticket lifetime."
                    )
                }
            )
        return cleaned_data

    def __str__(self):
        return f"Kerberos Provider {self.name}"

    class Meta:
        verbose_name = _("Kerberos Provider")
        verbose_name_plural = _("Kerberos Providers")


class KerberosService(SerializerModel, PolicyBindingModel):
    """A service in a Kerberos realm. Policies bound to it decide which users may get
    tickets for it. A service with no bindings can't be used by anyone."""

    provider = models.ForeignKey(
        KerberosProvider, on_delete=models.CASCADE, related_name="services"
    )
    name = models.TextField(help_text=_("Display name."))
    principal = models.TextField(
        validators=[validate_service_principal],
        help_text=_("Service principal without the realm, for example nfs/nfs.example.com."),
    )

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.enterprise.providers.kerberos.api import KerberosServiceSerializer

        return KerberosServiceSerializer

    def full_principal(self) -> str:
        """The principal as krb5_unparse_name prints it"""
        return f"{self.principal}@{self.provider.realm}"

    def __str__(self):
        return f"Kerberos Service {self.name} ({self.principal})"

    class Meta:
        verbose_name = _("Kerberos Service")
        verbose_name_plural = _("Kerberos Services")
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "principal"],
                name="unique_kerberos_service_principal",
            ),
        ]


class KerberosPolicySnapshot(models.Model):
    """Precomputed ticket decisions for a realm, served to its outpost.

    A separate model so saving it doesn't re-trigger provider signals. Only written by the
    compute task, never by the API."""

    provider = models.OneToOneField(
        KerberosProvider,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="policy_snapshot",
    )
    # sha256 of the canonical decision content, see policy.canonical_version
    version = models.CharField(max_length=64)
    # When the compute that produced this snapshot started reading. Decisions are at least
    # this old, and the outpost's max age counts from it.
    computed_at = models.DateTimeField()
    data = models.JSONField()
    errors = models.JSONField(default=list)

    class Meta:
        verbose_name = _("Kerberos Policy Snapshot")
        verbose_name_plural = _("Kerberos Policy Snapshots")
        default_permissions = ()

    def __str__(self):
        return f"Kerberos policy snapshot for {self.provider_id} ({self.version[:12]})"
