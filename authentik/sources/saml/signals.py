"""authentik saml source signal listener"""

from django.contrib.auth.signals import user_logged_out
from django.db.models.signals import pre_delete
from django.dispatch import receiver
from django.http import HttpRequest
from structlog.stdlib import get_logger

from authentik.core.models import USER_ATTRIBUTE_DELETE_ON_LOGOUT, User
from authentik.crypto.models import CertificateKeyPairRing
from authentik.sources.saml.models import SAMLSource

LOGGER = get_logger()


@receiver(user_logged_out)
def on_user_logged_out(sender, request: HttpRequest, user: User, **_):
    """Delete temporary user if the `delete_on_logout` flag is enabled"""
    if not user:
        return
    if user.attributes.get(USER_ATTRIBUTE_DELETE_ON_LOGOUT, False):
        LOGGER.debug("Deleted temporary user", user=user)
        user.delete()


@receiver(pre_delete, sender=SAMLSource)
def delete_source_keyrings(sender, instance: SAMLSource, **_):
    """Delete the key rings owned by the source. The keys themselves are kept: they can be
    shared and are needed for audit, so only the ring and its bindings go away."""
    ring_ids = [
        instance.verification_kp_ring_id,
        instance.signing_kp_ring_id,
        instance.encryption_kp_ring_id,
    ]
    ring_ids = [rid for rid in ring_ids if rid]
    if ring_ids:
        CertificateKeyPairRing.objects.filter(ring_uuid__in=ring_ids).delete()
