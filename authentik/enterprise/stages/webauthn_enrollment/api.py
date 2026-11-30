"""Delegated WebAuthn enrollment API"""

from django.utils.timezone import now
from rest_framework.fields import ChoiceField, DateTimeField

from authentik.core.api.utils import ModelSerializer
from authentik.enterprise.stages.webauthn_enrollment.models import WebAuthnEnrollment


class EnrollmentStatusField(ChoiceField):
    """Report a pending enrollment past its deadline as expired"""

    def to_representation(self, value: WebAuthnEnrollment) -> str:
        if value.status == WebAuthnEnrollment.Status.PENDING and value.enrollment_expires <= now():
            return WebAuthnEnrollment.Status.EXPIRED
        return str(value.status)


class WebAuthnEnrollmentSerializer(ModelSerializer):
    """Public status; enrollment options are returned only by begin."""

    expires = DateTimeField(source="enrollment_expires", read_only=True)
    status = EnrollmentStatusField(
        source="*", choices=WebAuthnEnrollment.Status.choices, read_only=True
    )

    class Meta:
        model = WebAuthnEnrollment
        fields = [
            "pk",
            "user",
            "stage",
            "rp_id",
            "origin",
            "status",
            "expires",
            "created",
            "completed",
            "device",
        ]
        read_only_fields = fields
