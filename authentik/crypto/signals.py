"""authentik crypto signals"""

from binascii import hexlify
from datetime import datetime
from ssl import CertificateError
from typing import TypedDict, cast

from cryptography.hazmat.primitives import hashes
from cryptography.x509 import Certificate
from django.db.models.signals import pre_save
from django.dispatch import receiver
from structlog.stdlib import get_logger

from authentik.crypto.apps import GAUGE_CERTIFICATE_EXPIRY
from authentik.crypto.models import (
    CertificateKeyPair,
    detect_key_type,
    fingerprint_sha256,
    generate_key_id,
    generate_key_id_legacy,
)
from authentik.root.monitoring import monitoring_set

LOGGER = get_logger()


class CertificateMetadata(TypedDict):
    """Metadata fields extracted from a certificate"""

    key_type: str | None
    cert_expiry: datetime
    cert_subject: str
    fingerprint_sha256: str
    fingerprint_sha1: str


def extract_certificate_metadata(certificate: Certificate) -> CertificateMetadata:
    """Extract all metadata fields from a certificate."""
    try:
        return CertificateMetadata(
            key_type=detect_key_type(certificate),
            cert_expiry=certificate.not_valid_after_utc,
            cert_subject=certificate.subject.rfc4514_string(),
            fingerprint_sha256=fingerprint_sha256(certificate),
            fingerprint_sha1=hexlify(certificate.fingerprint(hashes.SHA1()), ":").decode(  # nosec
                "utf-8"
            ),
        )
    except (ValueError, TypeError, AttributeError) as exc:
        raise CertificateError(f"Invalid certificate metadata: {exc}") from exc


@receiver(pre_save, sender="authentik_crypto.CertificateKeyPair")
def certificate_key_pair_pre_save(
    sender: type[CertificateKeyPair], instance: CertificateKeyPair, **_
):
    """Automatically populate certificate metadata fields before saving"""

    # Only extract metadata if certificate_data is present
    if not instance.certificate_data:
        return

    try:
        metadata = extract_certificate_metadata(instance.certificate)
    except (CertificateError, ValueError, TypeError, AttributeError) as exc:
        LOGGER.warning("Failed to extract certificate metadata", exc=exc)
        return

    instance.key_type = metadata["key_type"]
    instance.cert_expiry = metadata["cert_expiry"]
    instance.cert_subject = metadata["cert_subject"]
    instance.fingerprint_sha256 = metadata["fingerprint_sha256"]
    instance.fingerprint_sha1 = metadata["fingerprint_sha1"]

    # Generate kid if not set, or regenerate if key_data has changed
    # Preserve existing kid (MD5 or SHA512) if it matches the current key_data
    if instance.key_data:
        new_kid = generate_key_id(instance.key_data)
        legacy_kid = generate_key_id_legacy(instance.key_data)
        if instance.kid not in (new_kid, legacy_kid):
            instance.kid = new_kid


@receiver(monitoring_set)
def monitoring_set_certificates(sender, **kwargs):
    """Set certificate expiry gauge"""
    # A labelset stays in this process' mmap file under multiprocess collection until it is
    # overwritten, so pairs that were deleted or renamed are set to NaN rather than left
    # reporting their old expiry; 0 would read as a certificate that expired in 1970.
    for metric in GAUGE_CERTIFICATE_EXPIRY.collect():
        for sample in metric.samples:
            GAUGE_CERTIFICATE_EXPIRY.labels(**sample.labels).set(float("nan"))
    for kp in CertificateKeyPair.objects.filter(cert_expiry__isnull=False).only(
        "kp_uuid", "name", "cert_expiry"
    ):
        # Filtered on `cert_expiry__isnull=False` above
        cert_expiry = cast(datetime, kp.cert_expiry)
        GAUGE_CERTIFICATE_EXPIRY.labels(name=kp.name, kp_uuid=str(kp.kp_uuid)).set(
            cert_expiry.timestamp()
        )
