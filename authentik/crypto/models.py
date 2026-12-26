"""authentik crypto models"""

from base64 import urlsafe_b64encode  # noqa: I001
from binascii import hexlify
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from hashlib import md5, sha512
from ssl import PEM_FOOTER, PEM_HEADER
from textwrap import wrap
from uuid import uuid4

from cryptography.hazmat.backends import default_backend
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric.dsa import DSAPublicKey
from cryptography.hazmat.primitives.asymmetric.ec import EllipticCurvePublicKey
from cryptography.hazmat.primitives.asymmetric.ed448 import Ed448PublicKey
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.mldsa import (
    MLDSA44PublicKey,
    MLDSA65PublicKey,
    MLDSA87PublicKey,
)
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicKey
from cryptography.hazmat.primitives.asymmetric.types import PrivateKeyTypes, PublicKeyTypes
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from cryptography.x509 import Certificate, load_pem_x509_certificate
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import Serializer
from structlog.stdlib import get_logger


from authentik.blueprints.models import ManagedModel
from authentik.lib.jwt_mldsa import KEY_LOAD_ERRORS
from authentik.lib.models import CreatedUpdatedModel, SerializerModel
lazy from authentik.crypto.api import CertificateKeyPairSerializer
lazy from authentik.crypto.api import CertificateKeyPairRingSerializer

LOGGER = get_logger()


@lru_cache(maxsize=128)
def _load_certificate(certificate_data: str) -> Certificate:
    """Load a PEM certificate."""
    return load_pem_x509_certificate(certificate_data.encode("utf-8"), default_backend())


@lru_cache(maxsize=128)
def _load_private_key(key_data: str) -> PrivateKeyTypes:
    """Load and validate a normalized PEM private key."""
    return load_pem_private_key(
        key_data.encode("utf-8"),
        password=None,
        backend=default_backend(),
    )


@lru_cache(maxsize=128)
def _load_public_key(key_data: str) -> PublicKeyTypes:
    """Load the public key of a normalized PEM private key.

    Loading an RSA private key normally checks its private components, including that both
    primes are prime, which takes tens of milliseconds for a 3072-bit key and more for a 4096-bit
    one. That check protects signing, and every path that stores a key already ran it. The public
    key is only the modulus and exponent, so this skips the check and returns nothing that can
    sign. Keep the unvalidated private key inside this function."""
    return load_pem_private_key(
        key_data.encode("utf-8"),
        password=None,
        backend=default_backend(),
        unsafe_skip_rsa_key_validation=True,
    ).public_key()


def format_cert(raw_pam: str) -> str:
    """Format a PEM certificate that is either missing its header/footer or is in a single line"""
    return "\n".join([PEM_HEADER, *wrap(raw_pam.replace("\n", ""), 64), PEM_FOOTER])


class KeyType(models.TextChoices):
    """Cryptographic key algorithm types"""

    RSA = "rsa", _("RSA")
    EC = "ec", _("Elliptic Curve")
    DSA = "dsa", _("DSA")
    ED25519 = "ed25519", _("Ed25519")
    ED448 = "ed448", _("Ed448")
    MLDSA44 = "mldsa44", _("ML-DSA-44")
    MLDSA65 = "mldsa65", _("ML-DSA-65")
    MLDSA87 = "mldsa87", _("ML-DSA-87")


def fingerprint_sha256(cert: Certificate) -> str:
    """Get SHA256 Fingerprint of certificate"""
    return hexlify(cert.fingerprint(hashes.SHA256()), ":").decode("utf-8")


def detect_key_type(certificate: Certificate) -> str | None:
    """Detect the key algorithm type by parsing the certificate's public key"""
    try:
        public_key = certificate.public_key()
        if isinstance(public_key, RSAPublicKey):
            return KeyType.RSA
        if isinstance(public_key, EllipticCurvePublicKey):
            return KeyType.EC
        if isinstance(public_key, DSAPublicKey):
            return KeyType.DSA
        if isinstance(public_key, Ed25519PublicKey):
            return KeyType.ED25519
        if isinstance(public_key, Ed448PublicKey):
            return KeyType.ED448
        if isinstance(public_key, MLDSA44PublicKey):
            return KeyType.MLDSA44
        if isinstance(public_key, MLDSA65PublicKey):
            return KeyType.MLDSA65
        if isinstance(public_key, MLDSA87PublicKey):
            return KeyType.MLDSA87
    except (ValueError, TypeError, AttributeError) as exc:
        LOGGER.warning("Failed to detect key type", exc=exc)
    return None


def generate_key_id(key_data: str) -> str:
    """Generate Key ID using SHA512 + urlsafe_b64encode."""
    if not key_data:
        return ""
    return urlsafe_b64encode(sha512(key_data.encode("utf-8")).digest()).decode("utf-8").rstrip("=")


def generate_key_id_legacy(key_data: str) -> str:
    """Generate Key ID using MD5 (legacy format for backwards compatibility)."""
    if not key_data:
        return ""
    return md5(key_data.encode("utf-8"), usedforsecurity=False).hexdigest()  # nosec


class CertificateKeyPair(SerializerModel, ManagedModel, CreatedUpdatedModel):
    """CertificateKeyPair that can be used for signing or encrypting if `key_data`
    is set, otherwise it can be used to verify remote data."""

    kp_uuid = models.UUIDField(primary_key=True, editable=False, default=uuid4)

    name = models.TextField(unique=True)
    certificate_data = models.TextField(help_text=_("PEM-encoded Certificate data"))
    key_data = models.TextField(
        help_text=_(
            "Optional Private Key. If this is set, you can use this keypair for encryption."
        ),
        blank=True,
        default="",
    )
    key_type = models.CharField(
        max_length=16,
        choices=KeyType.choices,
        null=True,
        blank=True,
        help_text=_("Key algorithm type detected from the certificate's public key"),
    )
    cert_expiry = models.DateTimeField(
        null=True,
        blank=True,
        help_text=_("Certificate expiry date"),
    )
    cert_subject = models.TextField(
        null=True,
        blank=True,
        help_text=_("Certificate subject as RFC4514 string"),
    )
    fingerprint_sha256 = models.CharField(
        max_length=95,
        null=True,
        blank=True,
        help_text=_("SHA256 fingerprint of the certificate"),
    )
    fingerprint_sha1 = models.CharField(
        max_length=59,
        null=True,
        blank=True,
        help_text=_("SHA1 fingerprint of the certificate"),
    )
    kid = models.CharField(
        max_length=128,
        null=True,
        blank=True,
        help_text=_("Key ID generated from private key"),
    )

    _cert: Certificate | None = None
    _private_key: PrivateKeyTypes | None = None
    _public_key: PublicKeyTypes | None = None

    @property
    def serializer(self) -> Serializer:
        return CertificateKeyPairSerializer

    @property
    def certificate(self) -> Certificate:
        """Get python cryptography Certificate instance"""
        if not self._cert:
            self._cert = _load_certificate(self.certificate_data)
        return self._cert

    @property
    def public_key(self) -> PublicKeyTypes | None:
        """Get public key of the private key, without loading the private key for signing"""
        if not self._public_key:
            self._public_key = self._load_key(_load_public_key, "public")
        return self._public_key

    @property
    def private_key(
        self,
    ) -> PrivateKeyTypes | None:
        """Get python cryptography PrivateKey instance"""
        if not self._private_key:
            self._private_key = self._load_key(_load_private_key, "private")
        return self._private_key

    def _load_key[T](self, loader: Callable[[str], T], kind: str) -> T | None:
        if self.key_data == "":
            return None
        try:
            return loader("\n".join(x.strip() for x in self.key_data.split("\n")))
        except KEY_LOAD_ERRORS as exc:
            # InternalError/UnsupportedAlgorithm: OpenSSL has no implementation for the key's
            # algorithm in the current configuration (e.g. ML-DSA under a FIPS provider that
            # predates it), so treat the key as unusable rather than failing the caller
            LOGGER.warning(f"Failed to load {kind} key", exc=exc)
            return None

    def __str__(self) -> str:
        return f"Certificate-Key Pair {self.name}"

    class Meta:
        verbose_name = _("Certificate-Key Pair")
        verbose_name_plural = _("Certificate-Key Pairs")
        permissions = [
            ("view_certificatekeypair_certificate", _("View Certificate-Key pair's certificate")),
            ("view_certificatekeypair_key", _("View Certificate-Key pair's private key")),
        ]


@dataclass(frozen=True, slots=True)
class KeyPairRef:
    keypair: CertificateKeyPair
    order: int


class CertificateKeyPairRing(SerializerModel, ManagedModel, CreatedUpdatedModel):
    ring_uuid = models.UUIDField(primary_key=True, editable=False, default=uuid4)
    name = models.TextField(blank=True, default="")

    keypairs = models.ManyToManyField(
        "CertificateKeyPair",
        through="CertificateKeyPairRingBinding",
        related_name="rings",
        blank=True,
    )

    @property
    def serializer(self) -> type[Serializer]:
        return CertificateKeyPairRingSerializer

    def ordered_bindings(self):
        return self.bindings.select_related("keypair").order_by("order", "keypair__kp_uuid")

    @transaction.atomic
    def sync_membership(
        self, items: list[tuple[int, str]], *, key_name_prefix: str | None = None
    ) -> None:
        """Replace membership with provided ordered PEM cert list.

        New keys are named `<key_name_prefix> <fingerprint>` when a prefix is given, so the
        key list shows which provider or source imported it. Without a prefix they are named
        `Imported <fingerprint> (<uuid>)`."""
        norm_in = [(int(o), (pem or "").strip()) for (o, pem) in items]
        norm_in.sort(key=lambda x: x[0])

        prev: int | None = None
        seen_fp: set[str] = set()
        resolved: list[KeyPairRef] = []

        for o, pem in norm_in:
            if o < 0:
                raise ValidationError("order must be >= 0")
            if prev is not None and o == prev:
                raise ValidationError(f"duplicate order={o}")
            prev = o
            if not pem:
                raise ValidationError("certificate_pem must be non-empty")

            try:
                cert = load_pem_x509_certificate(pem.encode("utf-8"), default_backend())
            except Exception as exc:  # noqa: BLE001
                raise ValidationError("invalid certificate_pem (cannot parse)") from exc

            fp = fingerprint_sha256(cert)
            if fp in seen_fp:
                raise ValidationError("duplicate certificate in membership (same fingerprint)")
            seen_fp.add(fp)

            kp = CertificateKeyPair.objects.filter(fingerprint_sha256=fp).first()
            if kp is None:
                kp = CertificateKeyPair.objects.create(
                    name=(
                        f"{key_name_prefix} {fp}"
                        if key_name_prefix
                        else f"Imported {fp} ({uuid4()})"
                    ),
                    certificate_data=pem,
                    key_data="",
                    fingerprint_sha256=fp,
                )

            resolved.append(KeyPairRef(keypair=kp, order=o))

        self.sync_bindings(resolved)

    @transaction.atomic
    def sync_bindings(self, items: list[KeyPairRef]) -> None:
        """Replace membership with provided ordered keypair list."""
        norm = [(int(it.order), it.keypair) for it in items]
        norm.sort(key=lambda x: x[0])

        prev: int | None = None
        seen_kp: set[str] = set()
        for o, kp in norm:
            if o < 0:
                raise ValidationError("order must be >= 0")
            if prev is not None and o == prev:
                raise ValidationError(f"duplicate order={o}")
            prev = o
            kpid = str(kp.pk)
            if kpid in seen_kp:
                raise ValidationError("duplicate keypair in bindings")
            seen_kp.add(kpid)

        existing = list(
            self.bindings.select_related("keypair")
            .order_by("order", "keypair__kp_uuid")
            .values_list("order", "keypair__kp_uuid")
        )
        incoming = [(o, kp.pk) for (o, kp) in norm]
        if existing == incoming:
            return

        self.bindings.all().delete()
        CertificateKeyPairRingBinding.objects.bulk_create(
            [CertificateKeyPairRingBinding(ring=self, keypair=kp, order=o) for (o, kp) in norm]
        )

    class Meta:
        verbose_name = _("Certificate-Key Pair Ring")
        verbose_name_plural = _("Certificate-Key Pair Rings")


class CertificateKeyPairRingBinding(models.Model):
    uuid = models.UUIDField(primary_key=True, editable=False, default=uuid4)

    ring = models.ForeignKey(
        CertificateKeyPairRing,
        on_delete=models.CASCADE,
        related_name="bindings",
    )
    keypair = models.ForeignKey("CertificateKeyPair", on_delete=models.CASCADE)
    order = models.IntegerField(default=0, validators=[MinValueValidator(0)])

    class Meta:
        unique_together = [("ring", "keypair")]
        indexes = [models.Index(fields=["ring", "order"])]

    def __str__(self) -> str:
        return f"KeyPairRingBinding({self.ring_id} -> {self.keypair_id}, order:{self.order})"


def detached_ring_pks(instance: models.Model, validated_data: dict, fields: list[str]) -> list:
    """Primary keys of the key rings that an update unlinks from `instance`.

    Call before the update is saved. A ring is unlinked when its field is in the payload
    and set to None. Delete the returned rings after the update, see `delete_rings`.
    The keys inside the rings are never deleted."""
    return [
        getattr(instance, f"{field}_id")
        for field in fields
        if field in validated_data
        and validated_data[field] is None
        and getattr(instance, f"{field}_id", None)
    ]


def delete_rings(pks: list) -> None:
    """Delete key rings and their bindings. The keypairs are kept."""
    if pks:
        CertificateKeyPairRing.objects.filter(pk__in=pks).delete()
