"""Kerberos Provider API Views"""

from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError
from rest_framework.fields import CharField, IntegerField, ListField
from rest_framework.mixins import ListModelMixin
from rest_framework.viewsets import GenericViewSet, ModelViewSet

from authentik.core.api.providers import ProviderSerializer
from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import ModelSerializer
from authentik.enterprise.api import EnterpriseRequiredMixin
from authentik.enterprise.providers.kerberos.models import (
    KERBEROS_ENCTYPES,
    KERBEROS_MASTER_KEY_TYPE,
    LIFETIME_MAX_SECONDS,
    LIFETIME_MIN_SECONDS,
    KerberosProvider,
)
from authentik.lib.utils.time import timedelta_from_string
from authentik.outposts.permissions import IsOutpostServiceAccount

# Input keys that would change the realm's cryptography. They're only accepted when they
# repeat the fixed value, so a client that sends back what it read still works.
LOCKED_INPUTS = {
    "enctypes": list(KERBEROS_ENCTYPES),
    "supported_enctypes": list(KERBEROS_ENCTYPES),
    "permitted_enctypes": list(KERBEROS_ENCTYPES),
    "master_key_type": KERBEROS_MASTER_KEY_TYPE,
}


class KerberosProviderSerializer(EnterpriseRequiredMixin, ProviderSerializer):
    """KerberosProvider Serializer"""

    enctypes = ListField(child=CharField(), read_only=True)
    master_key_type = CharField(read_only=True)
    outpost_set = ListField(child=CharField(), read_only=True, source="outpost_set.all")

    def validate_realm(self, realm: str) -> str:
        """The principal database is tied to the realm, so it can't be renamed"""
        if self.instance and self.instance.realm != realm:
            raise ValidationError(_("The realm of an existing provider cannot be changed."))
        return realm

    def validate(self, attrs: dict) -> dict:
        errors = {}
        initial = self.initial_data if isinstance(self.initial_data, dict) else {}
        for key, fixed in LOCKED_INPUTS.items():
            if key in initial and initial[key] != fixed:
                errors[key] = _("Fixed to the RFC 8009 AES-SHA2 enctypes and cannot be changed.")
        if errors:
            raise ValidationError(errors)

        def current(field: str) -> str:
            if field in attrs:
                return attrs[field]
            if self.instance:
                return getattr(self.instance, field)
            return KerberosProvider._meta.get_field(field).default

        if timedelta_from_string(current("max_renewable_lifetime")) < timedelta_from_string(
            current("max_ticket_lifetime")
        ):
            raise ValidationError(
                {
                    "max_renewable_lifetime": _(
                        "Must be at least as long as the maximum ticket lifetime."
                    )
                }
            )
        return super().validate(attrs)

    class Meta:
        model = KerberosProvider
        fields = [
            "pk",
            "name",
            "component",
            "verbose_name",
            "verbose_name_plural",
            "meta_model_name",
            "assigned_application_slug",
            "assigned_application_name",
            "realm",
            "max_ticket_lifetime",
            "max_renewable_lifetime",
            "enctypes",
            "master_key_type",
            "outpost_set",
        ]


class KerberosProviderViewSet(UsedByMixin, ModelViewSet):
    """KerberosProvider Viewset"""

    queryset = KerberosProvider.objects.all()
    serializer_class = KerberosProviderSerializer
    ordering = ["name"]
    search_fields = ["name", "realm"]
    filterset_fields = {
        "name": ["iexact"],
        "realm": ["iexact"],
    }


class KerberosOutpostConfigSerializer(ModelSerializer):
    """Realm configuration the Kerberos outpost renders into kdc.conf and krb5.conf"""

    max_ticket_lifetime = IntegerField(
        source="max_ticket_lifetime_seconds",
        min_value=LIFETIME_MIN_SECONDS,
        max_value=LIFETIME_MAX_SECONDS,
    )
    max_renewable_lifetime = IntegerField(
        source="max_renewable_lifetime_seconds",
        min_value=LIFETIME_MIN_SECONDS,
        max_value=LIFETIME_MAX_SECONDS,
    )
    enctypes = ListField(child=CharField())
    master_key_type = CharField()

    class Meta:
        model = KerberosProvider
        fields = [
            "pk",
            "name",
            "realm",
            "max_ticket_lifetime",
            "max_renewable_lifetime",
            "enctypes",
            "master_key_type",
        ]


class KerberosOutpostConfigViewSet(ListModelMixin, GenericViewSet):
    """KerberosProvider configuration for outposts"""

    # A realm isn't bound to an application, so unlike other outposts this isn't filtered on one.
    # The default object filter limits the list to providers assigned to the calling outpost.
    queryset = KerberosProvider.objects.all()
    serializer_class = KerberosOutpostConfigSerializer
    permission_classes = [IsOutpostServiceAccount]
    ordering = ["name"]
    search_fields = ["name"]
    filterset_fields = ["name"]
