"""Kerberos Provider API Views"""

from datetime import datetime, timedelta
from typing import Any

from django.db.models import Count, Q
from django.utils.timezone import now
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.fields import (
    BooleanField,
    CharField,
    DateTimeField,
    IntegerField,
    ListField,
    SerializerMethodField,
    UUIDField,
)
from rest_framework.mixins import ListModelMixin
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet, ModelViewSet

from authentik.core.api.providers import ProviderSerializer
from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import ModelSerializer, PassiveSerializer
from authentik.enterprise.api import EnterpriseRequiredMixin
from authentik.enterprise.providers.kerberos.models import (
    KERBEROS_ENCTYPES,
    KERBEROS_MASTER_KEY_TYPE,
    LIFETIME_MAX_SECONDS,
    LIFETIME_MIN_SECONDS,
    POLICY_MAX_AGE_MIN_SECONDS,
    KerberosPolicySnapshot,
    KerberosProvider,
    KerberosService,
)
from authentik.enterprise.providers.kerberos.policy import policy_payload
from authentik.lib.utils.time import timedelta_from_string
from authentik.outposts.permissions import IsOutpostServiceAccount

# Heartbeat keys a Kerberos outpost instance sends in its websocket Hello
STATE_POLICY_VERSION = "kerberosPolicyVersion"
STATE_POLICY_COMPUTED_AT = "kerberosPolicyComputedAt"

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
            "policy_max_age",
            "enctypes",
            "master_key_type",
            "outpost_set",
        ]


class KerberosPolicyErrorSerializer(PassiveSerializer):
    """A problem found while computing a realm's ticket decisions"""

    service = CharField(
        allow_null=True,
        help_text=_("Service principal the error is about, without the realm, if any."),
    )
    message = CharField()


class KerberosPolicyInstanceStatusSerializer(PassiveSerializer):
    """The decisions one outpost instance reported in its last heartbeat"""

    outpost = UUIDField()
    outpost_name = CharField()
    uid = CharField()
    hostname = CharField()
    last_seen = DateTimeField(allow_null=True)
    version = CharField(allow_null=True)
    computed_at = DateTimeField(allow_null=True)
    in_sync = BooleanField(
        help_text=_("The instance holds the decisions authentik computed last."),
    )
    stale = BooleanField(
        help_text=_(
            "The instance has no decisions, or its decisions are older than the maximum age, "
            "so it denies every ticket."
        ),
    )


class KerberosPolicyStatusSerializer(PassiveSerializer):
    """A realm's current ticket decisions, and whether its outposts hold them"""

    version = CharField(allow_null=True)
    computed_at = DateTimeField(allow_null=True)
    max_age = IntegerField()
    stale = BooleanField(
        help_text=_(
            "authentik has no decisions for this realm, or hasn't been able to compute them "
            "within the maximum age."
        ),
    )
    errors = KerberosPolicyErrorSerializer(many=True)
    instances = KerberosPolicyInstanceStatusSerializer(many=True)


def _parse_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def _is_stale(computed_at: datetime | None, max_age: int) -> bool:
    return computed_at is None or now() - computed_at > timedelta(seconds=max_age)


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

    @extend_schema(responses={200: KerberosPolicyStatusSerializer})
    @action(methods=["GET"], detail=True, pagination_class=None)
    def policy_status(self, request: Request, pk: int) -> Response:
        """Ticket decisions authentik computed for this realm, and the decisions each outpost
        instance holds"""
        provider: KerberosProvider = self.get_object()
        max_age = provider.policy_max_age_seconds
        snapshot = KerberosPolicySnapshot.objects.filter(provider=provider).first()
        instances = []
        for outpost in provider.outpost_set.all().order_by("name"):
            for state in sorted(outpost.state, key=lambda state: state.uid):
                version = state.args.get(STATE_POLICY_VERSION)
                computed_at = _parse_datetime(state.args.get(STATE_POLICY_COMPUTED_AT))
                instances.append(
                    {
                        "outpost": outpost.pk,
                        "outpost_name": outpost.name,
                        "uid": state.uid,
                        "hostname": state.hostname,
                        "last_seen": state.last_seen,
                        "version": version if isinstance(version, str) else None,
                        "computed_at": computed_at,
                        "in_sync": snapshot is not None and version == snapshot.version,
                        "stale": _is_stale(computed_at, max_age),
                    }
                )
        return Response(
            KerberosPolicyStatusSerializer(
                {
                    "version": snapshot.version if snapshot else None,
                    "computed_at": snapshot.computed_at if snapshot else None,
                    "max_age": max_age,
                    "stale": _is_stale(snapshot.computed_at if snapshot else None, max_age),
                    "errors": snapshot.errors if snapshot else [],
                    "instances": instances,
                }
            ).data
        )


class KerberosServiceSerializer(EnterpriseRequiredMixin, ModelSerializer):
    """KerberosService Serializer"""

    full_principal = SerializerMethodField()
    binding_count = SerializerMethodField()

    def get_full_principal(self, instance: KerberosService) -> str:
        """The principal with the realm, as clients and the KDC see it"""
        return instance.full_principal()

    def get_binding_count(self, instance: KerberosService) -> int:
        """Number of enabled policy, group and user bindings. With none, nobody can get
        tickets for the service."""
        # Dry-run bindings only report and never decide access, so they aren't counted
        count = getattr(instance, "binding_count_annotated", None)
        if count is None:
            count = instance.bindings.filter(enabled=True, dry_run=False).count()
        return count

    def validate_provider(self, provider: KerberosProvider) -> KerberosProvider:
        """A service's keys and bindings belong to one realm"""
        if self.instance and self.instance.provider_id != provider.pk:
            raise ValidationError(_("The provider of an existing service cannot be changed."))
        return provider

    class Meta:
        model = KerberosService
        fields = [
            "pk",
            "pbm_uuid",
            "provider",
            "name",
            "principal",
            "full_principal",
            "policy_engine_mode",
            "binding_count",
        ]


class KerberosServiceViewSet(UsedByMixin, ModelViewSet):
    """KerberosService Viewset"""

    queryset = KerberosService.objects.select_related("provider").annotate(
        binding_count_annotated=Count(
            "bindings", filter=Q(bindings__enabled=True, bindings__dry_run=False)
        )
    )
    serializer_class = KerberosServiceSerializer
    ordering = ["name"]
    ordering_fields = ["name", "principal"]
    search_fields = ["name", "principal"]
    filterset_fields = ["provider", "name", "principal", "pbm_uuid"]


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


class KerberosPolicyServiceSerializer(PassiveSerializer):
    """Users allowed to get tickets for one registered service"""

    principal = CharField(help_text=_("Service principal, with the realm."))
    allowed = ListField(
        child=IntegerField(min_value=0),
        help_text=_("Indexes into principals."),
    )


class KerberosPolicySerializer(PassiveSerializer):
    """Ticket decisions for a realm, as the outpost enforces them"""

    version = CharField(
        help_text=_("Lowercase hex sha256 of the decision content, without computed_at."),
    )
    computed_at = DateTimeField(
        help_text=_("When the decisions were computed. They expire max_age seconds later."),
    )
    max_age = IntegerField(
        min_value=POLICY_MAX_AGE_MIN_SECONDS,
        max_value=LIFETIME_MAX_SECONDS,
        help_text=_("Seconds after computed_at when the outpost must deny every ticket."),
    )
    principals = ListField(
        child=CharField(),
        help_text=_("Client principals of users, with the realm."),
    )
    eligible = ListField(
        child=IntegerField(min_value=0),
        help_text=_("Indexes into principals of users who may get initial tickets and renew."),
    )
    machines = ListField(
        child=CharField(),
        help_text=_("Every registered service principal, which may also act as a client."),
    )
    services = KerberosPolicyServiceSerializer(many=True)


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

    @extend_schema(
        responses={
            200: KerberosPolicySerializer,
            404: OpenApiResponse(description="No decisions have been computed yet"),
        }
    )
    @action(methods=["GET"], detail=True, pagination_class=None)
    def policy(self, request: Request, pk: int) -> Response:
        """Ticket decisions for the outpost's realm"""
        provider: KerberosProvider = self.get_object()
        snapshot = KerberosPolicySnapshot.objects.filter(provider=provider).first()
        if not snapshot:
            raise NotFound(_("No decisions have been computed yet."))
        return Response(KerberosPolicySerializer(policy_payload(provider, snapshot)).data)
