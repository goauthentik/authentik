"""Outpost API Views"""

from dacite.core import from_dict
from dacite.exceptions import DaciteError
from django.db import transaction
from django.utils.translation import gettext_lazy as _
from django_filters.filters import ModelMultipleChoiceFilter
from django_filters.filterset import FilterSet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.fields import BooleanField, CharField, DateTimeField, SerializerMethodField
from rest_framework.permissions import IsAuthenticated
from rest_framework.relations import PrimaryKeyRelatedField
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from authentik import authentik_build_hash
from authentik.admin.api.system import fips_enabled
from authentik.core.api.providers import ProviderSerializer
from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import JSONDictField, ModelSerializer, PassiveSerializer
from authentik.core.models import Provider
from authentik.lib.config import CONFIG
from authentik.lib.utils.time import timedelta_from_string, timedelta_string_validator
from authentik.outposts.api.service_connections import ServiceConnectionSerializer
from authentik.outposts.apps import MANAGED_OUTPOST, MANAGED_OUTPOST_NAME
from authentik.outposts.models import (
    OUR_VERSION,
    Outpost,
    OutpostConfig,
    OutpostType,
    default_outpost_config,
)
from authentik.outposts.tasks import controller_uses_persistent_volume
from authentik.providers.ldap.models import LDAPProvider
from authentik.providers.proxy.models import ProxyProvider
from authentik.providers.rac.models import RACProvider
from authentik.providers.radius.models import RadiusProvider
from authentik.rbac.decorators import permission_required

try:
    from authentik.enterprise.providers.kerberos.models import KerberosProvider
except ImportError:
    KerberosProvider = None


def outpost_provider_types() -> dict[str, type[Provider]]:
    """Which provider type each outpost type serves"""
    type_map: dict[str, type[Provider]] = {
        OutpostType.LDAP: LDAPProvider,
        OutpostType.PROXY: ProxyProvider,
        OutpostType.RADIUS: RadiusProvider,
        OutpostType.RAC: RACProvider,
    }
    # Only available with the enterprise package
    if KerberosProvider is not None:
        type_map[OutpostType.KERBEROS] = KerberosProvider
    return type_map


class OutpostSerializer(ModelSerializer):
    """Outpost Serializer"""

    config = JSONDictField(source="_config")
    # Need to set allow_empty=True for the embedded outpost with no providers
    # is checked for other providers in the API Viewset
    providers = PrimaryKeyRelatedField(
        allow_empty=True,
        many=True,
        queryset=Provider.objects.select_subclasses().all(),
    )
    providers_obj = ProviderSerializer(source="providers", many=True, read_only=True)
    service_connection_obj = ServiceConnectionSerializer(
        source="service_connection",
        read_only=True,
        allow_null=True,
    )
    refresh_interval_s = SerializerMethodField()

    def get_refresh_interval_s(self, obj: Outpost) -> int:
        return int(timedelta_from_string(obj.config.refresh_interval).total_seconds())

    def validate_name(self, name: str) -> str:
        """Validate name (especially for embedded outpost)"""
        if not self.instance:
            return name
        if self.instance.managed == MANAGED_OUTPOST and name != MANAGED_OUTPOST_NAME:
            raise ValidationError("Embedded outpost's name cannot be changed")
        if self.instance.name == MANAGED_OUTPOST_NAME:
            self.instance.managed = MANAGED_OUTPOST
        return name

    def _outpost_type(self) -> str | None:
        """The outpost's type after this request: from the request, or the existing outpost's"""
        if "type" in self.initial_data:
            return self.initial_data["type"]
        return self.instance.type if self.instance else None

    def _check_providers(self, providers: list[Provider], outpost_type: str | None):
        """Check that all providers match the type of the outpost"""
        provider_type = outpost_provider_types().get(outpost_type) if outpost_type else Provider
        for provider in providers:
            if provider_type is None or not isinstance(provider, provider_type):
                raise ValidationError(
                    f"Outpost type {outpost_type} can't be used with "
                    f"{provider.__class__.__name__} providers."
                )
        if outpost_type == OutpostType.KERBEROS:
            # A Kerberos outpost runs a single KDC with its own principal database and master
            # key, so a realm must be served by exactly one outpost.
            if len(providers) > 1:
                raise ValidationError("A Kerberos outpost can only serve one realm.")
            for provider in providers:
                others = provider.outpost_set.all()
                if self.instance:
                    others = others.exclude(pk=self.instance.pk)
                if others.exists():
                    raise ValidationError(
                        f"Provider {provider.name} is already served by another Kerberos outpost."
                    )

    def validate_providers(self, providers: list[Provider]) -> list[Provider]:
        self._check_providers(providers, self._outpost_type())
        # The emptiness check only applies to the providers given in the request; a PATCH that
        # doesn't touch providers (for example one that only changes the type) doesn't have to
        # give the outpost a non-empty list.
        if self.instance and self.instance.managed == MANAGED_OUTPOST:
            return providers
        if len(providers) < 1:
            raise ValidationError("This list may not be empty.")
        return providers

    def validate(self, attrs: dict) -> dict:
        # Changing only the type must still match the providers the outpost already has
        if self.instance and "type" in attrs and "providers" not in attrs:
            try:
                self._check_providers(
                    list(self.instance.providers.select_subclasses()), attrs["type"]
                )
            except ValidationError as exc:
                raise ValidationError({"providers": exc.detail}) from exc
        # Changing the namespace re-creates the deployment; a persistent volume stays in the
        # old namespace, so the outpost would come up against an empty volume. Refuse instead
        # of silently replacing state the outpost can't recreate.
        if self.instance and "_config" in attrs:
            self._check_namespace_change(attrs["_config"])
        return super().validate(attrs)

    def _check_namespace_change(self, config: dict):
        """Reject namespace changes on outposts whose controller declares a persistent volume"""
        new_namespace = from_dict(OutpostConfig, config).kubernetes_namespace
        if new_namespace == self.instance.config.kubernetes_namespace:
            return
        if controller_uses_persistent_volume(self.instance):
            raise ValidationError(
                {
                    "config": _(
                        "The Kubernetes namespace cannot be changed for outposts with a "
                        "persistent volume: the volume stays in the old namespace, and the "
                        "outpost would start against an empty one, losing access to its "
                        "existing state. Create a new outpost in the target namespace and "
                        "move the data over deliberately instead."
                    )
                }
            )

    def validate_config(self, config) -> dict:
        """Check that the config has all required fields"""
        try:
            parsed = from_dict(OutpostConfig, config)
            timedelta_string_validator(parsed.refresh_interval)
        except DaciteError as exc:
            raise ValidationError(f"Failed to validate config: {str(exc)}") from exc
        return config

    def _lock_realms(self, providers: list[Provider]) -> list[Provider]:
        """Lock the realm providers so the one-outpost-per-realm check is atomic.

        The validation in _check_providers can pass for two concurrent requests that both
        assign the same realm. Locking the KerberosProvider rows serializes them: the loser
        waits for the winner's transaction to commit, then the re-check in create/update
        sees the winner's assignment and fails instead of creating a second KDC for the
        realm with an independent master key."""
        kerberos_provider = KerberosProvider
        if kerberos_provider is None:
            raise AssertionError("Kerberos provider model unavailable")
        return [
            kerberos_provider.objects.select_for_update().get(pk=provider.pk)
            for provider in providers
        ]

    def create(self, validated_data: dict) -> Outpost:
        providers = validated_data.get("providers") or []
        if (
            KerberosProvider is not None
            and validated_data.get("type") == OutpostType.KERBEROS
            and providers
        ):
            with transaction.atomic():
                # Re-check under the lock, against committed data
                self._check_providers(self._lock_realms(providers), validated_data["type"])
                return super().create(validated_data)
        return super().create(validated_data)

    def update(self, instance: Outpost, validated_data: dict) -> Outpost:
        providers = validated_data.get("providers")
        outpost_type = validated_data.get("type", instance.type)
        if KerberosProvider is not None and providers and outpost_type == OutpostType.KERBEROS:
            with transaction.atomic():
                # Re-check under the lock, against committed data
                self._check_providers(self._lock_realms(providers), outpost_type)
                return super().update(instance, validated_data)
        return super().update(instance, validated_data)

    class Meta:
        model = Outpost
        fields = [
            "pk",
            "name",
            "type",
            "providers",
            "providers_obj",
            "service_connection",
            "service_connection_obj",
            "refresh_interval_s",
            "token_identifier",
            "config",
            "managed",
        ]
        extra_kwargs = {"type": {"required": True}}


class OutpostDefaultConfigSerializer(PassiveSerializer):
    """Global default outpost config"""

    config = JSONDictField(read_only=True)


class OutpostHealthSerializer(PassiveSerializer):
    """Outpost health status"""

    uid = CharField(read_only=True)
    last_seen = DateTimeField(read_only=True)
    version = CharField(read_only=True)
    golang_version = CharField(read_only=True)
    openssl_enabled = BooleanField(read_only=True)
    openssl_version = CharField(read_only=True)
    fips_enabled = SerializerMethodField()

    version_should = CharField(read_only=True)
    version_outdated = BooleanField(read_only=True)

    build_hash = CharField(read_only=True, required=False)
    build_hash_should = CharField(read_only=True, required=False)

    hostname = CharField(read_only=True, required=False)

    def get_fips_enabled(self, obj: dict) -> bool | None:
        """Get FIPS enabled"""
        if not fips_enabled():
            return None
        return obj["fips_enabled"]


class OutpostFilter(FilterSet):
    """Filter for Outposts"""

    providers_by_pk = ModelMultipleChoiceFilter(
        field_name="providers",
        queryset=Provider.objects.all(),
    )

    class Meta:
        model = Outpost
        fields = {
            "providers": ["isnull"],
            "name": ["iexact", "icontains"],
            "service_connection__name": ["iexact", "icontains"],
            "managed": ["iexact", "icontains"],
        }


class OutpostViewSet(UsedByMixin, ModelViewSet):
    """Outpost Viewset"""

    queryset = Outpost.objects.all()
    serializer_class = OutpostSerializer
    filterset_class = OutpostFilter
    search_fields = [
        "name",
        "providers__name",
    ]
    ordering = ["name", "service_connection__name"]

    @extend_schema(responses={200: OutpostHealthSerializer(many=True)})
    @action(methods=["GET"], detail=True, pagination_class=None)
    def health(self, request: Request, pk: int) -> Response:
        """Get outposts current health"""
        outpost: Outpost = self.get_object()
        states = []
        for state in outpost.state:
            states.append(
                {
                    "uid": state.uid,
                    "last_seen": state.last_seen,
                    "version": state.version,
                    "version_should": OUR_VERSION,
                    "version_outdated": state.version_outdated,
                    "build_hash": state.build_hash,
                    "golang_version": state.golang_version,
                    "openssl_enabled": state.openssl_enabled,
                    "openssl_version": state.openssl_version,
                    "fips_enabled": state.fips_enabled,
                    "hostname": state.hostname,
                    "build_hash_should": authentik_build_hash(),
                }
            )
        return Response(OutpostHealthSerializer(states, many=True).data)

    @permission_required("authentik_outposts.change_outpost")
    @extend_schema(
        request=OpenApiTypes.NONE,
        responses={204: OpenApiResponse(description="Permissions rebuilt")},
    )
    @action(
        detail=True,
        methods=["POST"],
        pagination_class=None,
        filter_backends=[],
        permission_classes=[IsAuthenticated],
    )
    def rebuild_permissions(self, request: Request, pk: str) -> Response:
        """Delete and recreate all permissions of the outpost's service account"""
        outpost: Outpost = self.get_object()
        outpost.build_user_permissions(outpost.user, rebuild=True)
        return Response(status=204)

    @extend_schema(responses={200: OutpostDefaultConfigSerializer(many=False)})
    @action(detail=False, methods=["GET"])
    def default_settings(self, request: Request) -> Response:
        """Global default outpost config"""
        host = self.request.build_absolute_uri(CONFIG.get("web.path", "/"))
        return Response({"config": default_outpost_config(host)})
