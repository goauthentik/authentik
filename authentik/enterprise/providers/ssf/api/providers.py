"""SSF Provider API Views"""

from django.urls import reverse
from rest_framework.fields import SerializerMethodField
from rest_framework.request import Request
from rest_framework.viewsets import ModelViewSet

from authentik.core.api.providers import ProviderSerializer
from authentik.core.api.tokens import TokenSerializer
from authentik.core.api.used_by import UsedByMixin
from authentik.crypto.validators import JWT_EC_CURVES, JWT_SIGNING_KEY_TYPES, KeyTypeValidator
from authentik.enterprise.api import EnterpriseRequiredMixin
from authentik.enterprise.providers.ssf.models import SSFProvider


class SSFProviderSerializer(EnterpriseRequiredMixin, ProviderSerializer):
    """SSFProvider Serializer"""

    ssf_url = SerializerMethodField()
    token_obj = TokenSerializer(source="token", required=False, read_only=True)

    oidc_auth_providers_obj = ProviderSerializer(
        read_only=True, source="oidc_auth_providers", many=True
    )

    def get_ssf_url(self, instance: SSFProvider) -> str | None:
        request: Request = self._context.get("request")
        if not request:
            return None
        if not instance.backchannel_application:
            return None
        return request.build_absolute_uri(
            reverse(
                "authentik_providers_ssf:configuration",
                kwargs={
                    "application_slug": instance.backchannel_application.slug,
                },
            )
        )

    class Meta:
        model = SSFProvider
        fields = [
            "pk",
            "name",
            "component",
            "verbose_name",
            "verbose_name_plural",
            "meta_model_name",
            "signing_key",
            "token_obj",
            "oidc_auth_providers",
            "oidc_auth_providers_obj",
            "ssf_url",
            "event_retention",
            "push_verify_certificates",
        ]
        extra_kwargs = {
            "signing_key": {
                "validators": [KeyTypeValidator(*JWT_SIGNING_KEY_TYPES, ec_curves=JWT_EC_CURVES)]
            },
        }


class SSFProviderViewSet(UsedByMixin, ModelViewSet):
    """SSFProvider Viewset"""

    queryset = SSFProvider.objects.all().prefetch_related("oidc_auth_providers")
    serializer_class = SSFProviderSerializer
    filterset_fields = {
        "application": ["isnull"],
        "name": ["iexact"],
    }
    search_fields = ["name"]
    ordering = ["name"]
