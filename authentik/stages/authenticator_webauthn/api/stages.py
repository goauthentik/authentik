"""AuthenticatorWebAuthnStage API Views"""

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.viewsets import ModelViewSet

from authentik.core.api.used_by import UsedByMixin
from authentik.flows.api.stages import StageSerializer
from authentik.stages.authenticator_webauthn.api.device_types import WebAuthnDeviceTypeSerializer
from authentik.stages.authenticator_webauthn.models import AuthenticatorWebAuthnStage


class AuthenticatorWebAuthnStageSerializer(StageSerializer):
    """AuthenticatorWebAuthnStage Serializer"""

    device_type_restrictions_obj = WebAuthnDeviceTypeSerializer(
        source="device_type_restrictions", many=True, read_only=True
    )

    class Meta:
        model = AuthenticatorWebAuthnStage
        fields = StageSerializer.Meta.fields + [
            "configure_flow",
            "friendly_name",
            "user_verification",
            "delegated_enrollment_timeout",
            "authenticator_attachment",
            "resident_key_requirement",
            "hints",
            "additional_accepted_origins",
            "device_type_restrictions",
            "device_type_restrictions_obj",
            "max_attempts",
        ]


class AuthenticatorWebAuthnStageViewSet(UsedByMixin, ModelViewSet):
    """AuthenticatorWebAuthnStage Viewset"""

    queryset = AuthenticatorWebAuthnStage.objects.all()
    serializer_class = AuthenticatorWebAuthnStageSerializer
    filterset_fields = [
        "name",
        "configure_flow",
        "user_verification",
        "authenticator_attachment",
        "resident_key_requirement",
        "device_type_restrictions",
        "max_attempts",
    ]
    ordering = ["name"]
    search_fields = ["name"]

    def perform_destroy(self, instance):
        # Serialize deletion with enterprise delegated enrollment begin before Django collects
        # related records. A late insertion must not escape the collector's SET_NULL update.
        with transaction.atomic():
            instance = get_object_or_404(self.get_queryset().select_for_update(), pk=instance.pk)
            super().perform_destroy(instance)
