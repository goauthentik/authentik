"""Kerberos Provider"""

import re

from django.core.exceptions import ValidationError
from django.db import models
from django.templatetags.static import static
from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import Serializer

from authentik.core.models import Provider
from authentik.lib.utils.time import timedelta_from_string, timedelta_string_validator
from authentik.outposts.models import OutpostModel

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
