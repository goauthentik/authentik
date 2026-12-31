"""Validate that a Certificate-Key Pair's algorithm is usable for a given purpose"""

from typing import cast

from cryptography.hazmat.primitives.asymmetric.ec import (
    SECP256R1,
    SECP384R1,
    SECP521R1,
    EllipticCurve,
    EllipticCurvePublicKey,
)
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError
from rest_framework.utils.representation import smart_repr

from authentik.crypto.models import CertificateKeyPair, KeyType

# Key types that can be signed with via JOSE/JWT. Bounded by JWTAlgorithms.from_public_key, which
# maps RSA to RS256, EC to ES256/384/512, both Edwards curves to EdDSA (RFC 8037) and the ML-DSA
# parameter sets to ML-DSA-44/65/87 (RFC 9964). DSA has no JWA signature algorithm at all.
JWT_SIGNING_KEY_TYPES = [
    KeyType.RSA,
    KeyType.EC,
    KeyType.ED25519,
    KeyType.ED448,
    KeyType.MLDSA44,
    KeyType.MLDSA65,
    KeyType.MLDSA87,
]

# EC curves JWTAlgorithms.from_public_key maps to a JOSE signature algorithm (RFC 7518 §3.4:
# ES256, ES384, ES512). JOSE defines ECDSA for secp256k1 as ES256K (RFC 8812), but authentik
# does not implement it, and there is no algorithm at all for curves like Brainpool: signing
# keys on any other curve would be accepted here and then fail at signing or JWKS time, so
# signing-key validators bound EC keys to these curves.
JWT_EC_CURVES = (SECP256R1, SECP384R1, SECP521R1)

# Key types that can be encrypted to via JOSE/JWE. OAuth2Provider.encrypt hardcodes the
# RSA-OAEP-256 key management algorithm, which has no non-RSA counterpart.
JWE_ENCRYPTION_KEY_TYPES = [KeyType.RSA]

# Key types that have an XML-DSIG signature transform in libxmlsec1.
XML_SIGNING_KEY_TYPES = [KeyType.RSA, KeyType.EC, KeyType.DSA]

# Key types the Rust server and the Go outposts can serve TLS with. Ed448 will never be supported
# (see https://github.com/golang/go/issues/29390#issuecomment-614175576). ML-DSA (FIPS 204)
# certificates are served by both rustls (AWS-LC) and Go 1.27's crypto/tls in TLS 1.3.
TLS_KEY_TYPES = [
    KeyType.RSA,
    KeyType.EC,
    KeyType.ED25519,
    KeyType.MLDSA44,
    KeyType.MLDSA65,
    KeyType.MLDSA87,
]


class KeyTypeValidator:
    """Field-level validator that ensures a Certificate-Key Pair uses a key algorithm the
    consuming protocol can actually handle.

    Accepts either a single keypair or a list of them, so it can be attached to both a
    ForeignKey and a ManyToMany field.

    A keypair whose `key_type` is null is rejected rather than allowed through: null means
    `detect_key_type` did not recognize the certificate's public key, so we cannot vouch for it
    being usable, and letting it through is what causes downstream signing to raise instead of
    returning a validation error.

    When `ec_curves` is given, EC keypairs are additionally checked against it: the consuming
    protocol may only define JOSE algorithms for some curves, and a key on any other curve would
    be accepted here only to fail downstream (see JWT_EC_CURVES)."""

    allowed: list[KeyType]
    ec_curves: tuple[type[EllipticCurve], ...] | None
    message: str = _("Key type {key_type} is not supported. Supported key types are: {allowed}.")
    unknown_message = _(
        "Unable to determine the key type of this certificate. "
        "Supported key types are: {allowed}."
    )
    curve_message = _("EC curve {curve} is not supported. Supported EC curves are: {allowed}.")

    def __init__(
        self,
        *allowed: KeyType,
        message: str | None = None,
        ec_curves: tuple[type[EllipticCurve], ...] | None = None,
    ) -> None:
        self.allowed = list(allowed)
        self.ec_curves = ec_curves
        self.message = message or self.message

    def __call__(self, value: CertificateKeyPair | list[CertificateKeyPair] | None):
        keypairs = value if isinstance(value, list) else [value]
        allowed = ", ".join(str(KeyType(key_type).label) for key_type in self.allowed)
        for keypair in keypairs:
            if not keypair:
                continue
            if not keypair.key_type:
                raise ValidationError(self.unknown_message.format(allowed=allowed), code="invalid")
            if keypair.key_type not in self.allowed:
                raise ValidationError(
                    self.message.format(key_type=KeyType(keypair.key_type).label, allowed=allowed),
                    code="invalid",
                )
            if self.ec_curves is not None and keypair.key_type == KeyType.EC:
                public_key = cast(EllipticCurvePublicKey, keypair.certificate.public_key())
                curve = public_key.curve
                if type(curve) not in self.ec_curves:
                    supported = ", ".join(ec_curve().name for ec_curve in self.ec_curves)
                    raise ValidationError(
                        self.curve_message.format(curve=curve.name, allowed=supported),
                        code="invalid",
                    )

    def __repr__(self):
        return f"<{self.__class__.__name__}(allowed={smart_repr(self.allowed)})>"


class JWTKeyTypeValidator(KeyTypeValidator):

    def __init__(self, message=None):
        super().__init__(*JWT_SIGNING_KEY_TYPES, message=message, ec_curves=JWT_EC_CURVES)
