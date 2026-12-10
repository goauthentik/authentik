"""Delegated WebAuthn enrollment models"""

from uuid import uuid4

from django.contrib.auth import get_user_model
from django.db import models
from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import Serializer

from authentik.lib.models import ExpiringModel, InternallyManagedMixin, SerializerModel
from authentik.stages.authenticator_webauthn.models import (
    AuthenticatorWebAuthnStage,
    WebAuthnDevice,
)


class WebAuthnEnrollment(InternallyManagedMixin, ExpiringModel, SerializerModel):
    """A server-to-server WebAuthn enrollment ceremony for a credential.

    This is deliberately separate from ``WebAuthnDevice`` CRUD. A device is only
    created after a matching, one-time registration response has been verified.
    """

    class Status(models.TextChoices):
        PENDING = "pending"
        COMPLETED = "completed"
        CANCELLED = "cancelled"
        EXPIRED = "expired"

    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    user = models.ForeignKey(get_user_model(), on_delete=models.CASCADE)
    requested_by = models.ForeignKey(
        get_user_model(),
        on_delete=models.SET_NULL,
        null=True,
        related_name="webauthn_enrollment_requests",
    )
    stage = models.ForeignKey(AuthenticatorWebAuthnStage, on_delete=models.SET_NULL, null=True)
    challenge = models.TextField()
    registration_options = models.JSONField(default=dict)
    response_digest = models.CharField(max_length=64, blank=True)
    device = models.ForeignKey(WebAuthnDevice, on_delete=models.SET_NULL, null=True, default=None)
    rp_id = models.CharField(max_length=253)
    origin = models.TextField()
    # SHA-256 hex keeps the caller-supplied key out of the unique index.
    idempotency_key_digest = models.CharField(max_length=64)
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.PENDING)
    enrollment_expires = models.DateTimeField()
    created = models.DateTimeField(auto_now_add=True)
    completed = models.DateTimeField(null=True, default=None)

    class Meta(ExpiringModel.Meta):
        verbose_name = _("WebAuthn enrollment")
        verbose_name_plural = _("WebAuthn enrollments")
        constraints = [
            models.UniqueConstraint(
                fields=["requested_by", "idempotency_key_digest"],
                name="webauthn_enrollment_caller_idempotency",
            )
        ]

    def __str__(self) -> str:
        return f"WebAuthn enrollment for {self.user_id} ({self.status})"

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.enterprise.stages.webauthn_enrollment.api import (
            WebAuthnEnrollmentSerializer,
        )

        return WebAuthnEnrollmentSerializer
