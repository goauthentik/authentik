"""AppliveryConnector API Views"""

from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError
from rest_framework.viewsets import ModelViewSet

from authentik.core.api.used_by import UsedByMixin
from authentik.endpoints.api.connectors import ConnectorSerializer
from authentik.enterprise.api import EnterpriseRequiredMixin
from authentik.enterprise.endpoints.connectors.applivery.models import AppliveryConnector


class AppliveryConnectorSerializer(EnterpriseRequiredMixin, ConnectorSerializer):
    """AppliveryConnector Serializer"""

    def validate_organization_id(self, value: str) -> str:
        cleaned = value.strip()
        if (
            not cleaned
            or any(ch in cleaned for ch in ("/", "@", "?", "#"))
            or any(ch.isspace() for ch in cleaned)
        ):
            raise ValidationError(
                _(
                    "Organization ID must be a single path segment without spaces or "
                    "special characters (do not paste the full Service Account email)."
                )
            )
        return cleaned

    class Meta(ConnectorSerializer.Meta):
        model = AppliveryConnector
        fields = ConnectorSerializer.Meta.fields + [
            "url",
            "organization_id",
            "token",
            "headers_mapping",
            "map_users",
            "map_segments_access_group",
            "include_raw_payload",
            "certificate_authorities",
        ]
        extra_kwargs = {
            "token": {"write_only": True},
        }


class AppliveryConnectorViewSet(UsedByMixin, ModelViewSet):
    """AppliveryConnector Viewset"""

    queryset = AppliveryConnector.objects.all()
    serializer_class = AppliveryConnectorSerializer
    filterset_fields = ["name"]
    search_fields = ["name"]
    ordering = ["name"]
