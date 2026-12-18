"""SCIM Provider API Views"""

from rest_framework.fields import SerializerMethodField
from rest_framework.viewsets import ModelViewSet

from authentik.core.api.providers import ProviderSerializer, ProviderUniqueSaveMixin
from authentik.core.api.used_by import UsedByMixin
from authentik.lib.sync.outgoing.api import OutgoingSyncProviderStatusMixin
from authentik.lib.utils.reflection import ConditionalInheritance
from authentik.providers.scim.models import SCIMProvider
from authentik.providers.scim.tasks import scim_sync, scim_sync_objects


class SCIMProviderSerializer(
    ConditionalInheritance("authentik.enterprise.providers.scim.api.SCIMProviderSerializerMixin"),
    ProviderSerializer,
):
    """SCIMProvider Serializer"""

    auth_oauth_token_last_updated = SerializerMethodField()
    auth_oauth_token_expires = SerializerMethodField()
    auth_oauth_url_callback = SerializerMethodField()
    auth_oauth_url_start = SerializerMethodField()

    class Meta:
        model = SCIMProvider
        fields = [
            "pk",
            "name",
            "property_mappings",
            "property_mappings_group",
            "component",
            "assigned_backchannel_application_slug",
            "assigned_backchannel_application_name",
            "verbose_name",
            "verbose_name_plural",
            "meta_model_name",
            "url",
            "verify_certificates",
            "token",
            "auth_mode",
            "auth_basic_user",
            "auth_basic_password",
            "auth_oauth",
            "auth_oauth_params",
            "auth_oauth_token_last_updated",
            "auth_oauth_token_expires",
            "auth_oauth_url_callback",
            "auth_oauth_url_start",
            "user_delete_action",
            "group_delete_action",
            "compatibility_mode",
            "service_provider_config_cache_timeout",
            "exclude_users_service_account",
            "sync_page_size",
            "sync_page_timeout",
            "discovery_enabled",
            "group_filters",
            "dry_run",
        ]
        extra_kwargs = {
            "token": {"write_only": True},
            "auth_basic_password": {"write_only": True},
        }


class SCIMProviderViewSet(
    ProviderUniqueSaveMixin, OutgoingSyncProviderStatusMixin, UsedByMixin, ModelViewSet
):
    """SCIMProvider Viewset"""

    queryset = SCIMProvider.objects.all()
    serializer_class = SCIMProviderSerializer
    filterset_fields = ["name", "exclude_users_service_account", "url", "group_filters"]
    search_fields = ["name", "url"]
    ordering = ["name", "url"]
    sync_task = scim_sync
    sync_objects_task = scim_sync_objects
