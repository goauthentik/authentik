"""WebAuthnRPConfig API Views"""

from typing import Any

from django.db import transaction
from django.utils.translation import gettext_lazy as _
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import ValidationError
from rest_framework.viewsets import ModelViewSet

from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import ModelSerializer
from authentik.stages.authenticator_webauthn.models import WebAuthnRPConfig
from authentik.stages.authenticator_webauthn.utils import related_origin_for_domain


class WebAuthnRPConfigSerializer(ModelSerializer):
    """WebAuthnRPConfig Serializer"""

    def validate_rp_id(self, rp_id: str) -> str:
        # Authenticators hash the RP ID byte for byte, and browsers compare it against the
        # lowercase ASCII hostname, so reject forms that can never match.
        rp_id = rp_id.lower()
        if rp_id.endswith("."):
            raise ValidationError(_("RP ID must not end with a dot."))
        if not rp_id.isascii():
            raise ValidationError(
                _(
                    "RP ID must be ASCII. Use the punycode (xn--) form for "
                    "internationalized domains."
                )
            )
        if self.instance and self.instance.rp_id != rp_id:
            raise ValidationError(
                _(
                    "RP ID cannot be changed after creation, as all credentials "
                    "registered for it would be invalidated."
                )
            )
        # The unique constraint is case-sensitive and runs on the value before it's lowercased
        others = WebAuthnRPConfig.objects.filter(rp_id__iexact=rp_id)
        if self.instance:
            others = others.exclude(pk=self.instance.pk)
        if others.exists():
            raise ValidationError(_("A WebAuthn RP config with this RP ID already exists."))
        return rp_id

    def validate_origins(self, origins: list[str]) -> list[str]:
        """Keep every brand using this config, the default brand included, on a domain the
        browser accepts the RP ID for"""
        if not self.instance:
            return origins
        # Keep brands from being assigned to this config until these origins are saved
        WebAuthnRPConfig.get_locked(self.instance.pk)
        rp_config = WebAuthnRPConfig(rp_id=self.instance.rp_id, origins=origins)
        uncovered = [
            brand.domain
            for brand in self.instance.brands.order_by("domain")
            if not rp_config.is_valid_for_domain(brand.domain)
        ]
        if uncovered:
            raise ValidationError(
                _("These brands use this config and need their origin listed: {origins}").format(
                    origins=", ".join(
                        related_origin_for_domain(domain) or domain for domain in uncovered
                    )
                )
            )
        return origins

    class Meta:
        model = WebAuthnRPConfig
        fields = [
            "rp_config_uuid",
            "name",
            "rp_id",
            "origins",
        ]


class WebAuthnRPConfigViewSet(UsedByMixin, ModelViewSet):
    """WebAuthnRPConfig Viewset"""

    queryset = WebAuthnRPConfig.objects.all()
    serializer_class = WebAuthnRPConfigSerializer
    filterset_fields = ["name", "rp_id"]
    search_fields = ["name", "rp_id"]
    ordering = ["name"]

    # Validating origins locks the config until they're saved
    @transaction.atomic
    def update(self, request: Request, *args: Any, **kwargs: Any) -> Response:
        return super().update(request, *args, **kwargs)
