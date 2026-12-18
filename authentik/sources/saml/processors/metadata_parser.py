"""SAML IdentityProvider Metadata Parser and dataclass"""

from dataclasses import dataclass, field

import xmlsec
from cryptography.hazmat.backends import default_backend
from cryptography.x509 import InvalidVersion, load_pem_x509_certificate
from lxml import etree  # nosec
from structlog.stdlib import get_logger

from authentik.common.saml.constants import (
    NS_MAP,
    NS_SAML_METADATA,
    SAML_BINDING_POST,
    SAML_BINDING_REDIRECT,
)
from authentik.crypto.models import CertificateKeyPair, CertificateKeyPairRing, format_cert
from authentik.flows.models import Flow
from authentik.lib.xml import lxml_from_string
from authentik.sources.saml.models import SAMLBindingTypes, SAMLNameIDPolicy, SAMLSource

LOGGER = get_logger()

# Which binding to pick when metadata advertises an endpoint for more than one of them.
# Redirect is the source's default.
BINDING_PREFERENCE = (SAML_BINDING_REDIRECT, SAML_BINDING_POST)
BINDING_TYPES = {
    SAML_BINDING_REDIRECT: SAMLBindingTypes.REDIRECT,
    SAML_BINDING_POST: SAMLBindingTypes.POST,
}


@dataclass(slots=True)
class IdentityProviderMetadata:
    """IdP Metadata Dataclass"""

    entity_id: str

    sso_binding: str
    sso_location: str

    slo_location: str | None = None
    name_id_formats: list[SAMLNameIDPolicy] | None = None
    signing_keypair: CertificateKeyPair | None = None
    # Every signing certificate the IdP publishes, in metadata order (for key rollover)
    signing_cert_pems: list[str] = field(default_factory=list)
    # Encryption certificates are parsed, but not used by authentik
    encryption_cert_pems: list[str] = field(default_factory=list)
    want_authn_requests_signed: bool = False
    display_name: str | None = None
    slo_binding: str | None = None

    @property
    def name_id_policy(self) -> SAMLNameIDPolicy:
        """The NameID format to request: the first one the IdP supports, in preference order."""
        for policy in (
            SAMLNameIDPolicy.PERSISTENT,
            SAMLNameIDPolicy.TRANSIENT,
            SAMLNameIDPolicy.EMAIL,
        ):
            if self.name_id_formats and policy in self.name_id_formats:
                return policy
        return SAMLNameIDPolicy.UNSPECIFIED

    def apply_to_source(self, source: SAMLSource) -> bool:
        """Apply the metadata to `source` without saving it. Returns whether anything changed."""
        changed = False
        binding_type = BINDING_TYPES[self.sso_binding]
        # Keep the auto-submitting POST variant if the administrator chose it
        if (
            binding_type == SAMLBindingTypes.POST
            and source.binding_type == SAMLBindingTypes.POST_AUTO
        ):
            binding_type = SAMLBindingTypes.POST_AUTO
        # The metadata lists the formats the IdP supports, so only replace the configured
        # policy when the IdP doesn't support it
        name_id_policy = source.name_id_policy
        if self.name_id_formats and name_id_policy not in self.name_id_formats:
            name_id_policy = self.name_id_formats[0]
        for attr, value in (
            ("sso_url", self.sso_location),
            ("binding_type", binding_type),
            ("slo_url", self.slo_location),
            ("name_id_policy", name_id_policy),
        ):
            if getattr(source, attr) != value:
                setattr(source, attr, value)
                changed = True
        if len(self.signing_cert_pems) > 1 or source.verification_kp_ring is not None:
            # Key rollover: the IdP publishes several signing certificates. Keep all of them in
            # the verification ring, so a response signed with any of them is accepted. The ring
            # always mirrors the metadata, so a certificate the IdP dropped is removed too.
            ring = source.verification_kp_ring
            if ring is None:
                ring = CertificateKeyPairRing.objects.create(
                    name=f"Source {source.name} - SAML Verification Ring"
                )
                source.verification_kp_ring = ring
                changed = True
            current = [b.keypair.certificate_data.strip() for b in ring.ordered_bindings()]
            wanted = [pem.strip() for pem in self.signing_cert_pems]
            if current != wanted:
                ring.sync_membership(
                    list(enumerate(self.signing_cert_pems)),
                    key_name_prefix=f"Source {source.name} - SAML Verification Key",
                )
                changed = True
        elif self.signing_keypair:
            existing: CertificateKeyPair | None = source.verification_kp
            if existing:
                if (
                    existing.certificate_data.strip()
                    != self.signing_keypair.certificate_data.strip()
                ):
                    existing.certificate_data = self.signing_keypair.certificate_data
                    existing.save()
                    changed = True
            else:
                self.signing_keypair.name = f"Source {source.name} - SAML Signing Certificate"
                self.signing_keypair.save()
                source.verification_kp = self.signing_keypair
                changed = True
        return changed

    def to_source(
        self, name: str, *, pre_authentication_flow: Flow, issuer: str = ""
    ) -> SAMLSource:
        """Create a new SAMLSource and apply the metadata to it."""
        if not name:
            raise ValueError("Name is required to create SAMLSource from metadata")
        # kebab-case slug, max length 50 chars
        slug = name.lower().replace(" ", "_")[:50]
        source = SAMLSource.objects.create(
            name=name,
            slug=slug,
            pre_authentication_flow=pre_authentication_flow,
            issuer_override=issuer,
        )
        self.apply_to_source(source)
        source.save()
        return source


class IdentityProviderMetadataParser:
    """Identity-Provider Metadata Parser"""

    def __init__(
        self,
        signing_certificate: CertificateKeyPair | None = None,
        *,
        accept_published_certs: bool = True,
    ):
        """`signing_certificate` is an optional trust certificate. When given, the metadata must be
        signed by it. Without it, a signature is checked against the certificates the metadata
        publishes, unless `accept_published_certs` is False: then the metadata is refused."""
        self.signing_certificate = signing_certificate
        self.accept_published_certs = accept_published_certs

    def get_signing_certs(self, descriptor: etree.Element) -> list[str]:
        """Every signing X509Certificate of the IDPSSODescriptor, as PEM, in metadata order.
        A KeyDescriptor without a `use` attribute is valid for both signing and encryption."""
        raw_certs = descriptor.xpath(
            'md:KeyDescriptor[@use="signing" or not(@use)]//ds:X509Certificate/text()',
            namespaces=NS_MAP,
        )
        pems = []
        for raw in raw_certs:
            pem = format_cert(raw)
            try:
                load_pem_x509_certificate(pem.encode("utf-8"), default_backend())
            except (InvalidVersion, ValueError) as exc:
                raise ValueError(
                    "Certificate in metadata is not a valid X.509 certificate"
                ) from exc
            if pem not in pems:
                pems.append(pem)
        return pems

    def get_keydescriptor_cert_pems(self, root: etree.Element, *, use: str | None) -> list[str]:
        """The X509Certificates of the IDPSSODescriptor's KeyDescriptors for `use`, as PEM."""
        if use == "signing":
            xp = "//md:IDPSSODescriptor/md:KeyDescriptor[@use='signing']//ds:X509Certificate/text()"
        elif use == "encryption":
            xp = (
                "//md:IDPSSODescriptor/md:KeyDescriptor[@use='encryption']"
                "//ds:X509Certificate/text()"
            )
        elif use is None:
            xp = "//md:IDPSSODescriptor/md:KeyDescriptor[not(@use)]//ds:X509Certificate/text()"
        else:
            raise ValueError("Invalid use")
        out: list[str] = []
        for b64 in root.xpath(xp, namespaces=NS_MAP):
            pem = format_cert(b64).strip()
            load_pem_x509_certificate(pem.encode("utf-8"), default_backend())  # sanity check
            out.append(pem)
        return out

    def check_signature(self, root: etree.Element, keypair: CertificateKeyPair) -> None:
        """If the metadata is signed, verify the signature with `keypair`. Unsigned metadata
        passes, as there is nothing to verify."""
        if not root.xpath(
            "/md:EntityDescriptor/ds:Signature | /md:EntitiesDescriptor/ds:Signature",
            namespaces=NS_MAP,
        ):
            return
        self.verify_signature(root, [keypair.certificate_data])

    def get_signing_cert(self, descriptor: etree.Element) -> CertificateKeyPair | None:
        """The first signing X509Certificate of the IDPSSODescriptor, when given."""
        pems = self.get_signing_certs(descriptor)
        return CertificateKeyPair(certificate_data=pems[0]) if pems else None

    def verify_signature(self, root: etree.Element, pems: list[str]) -> None:
        """Verify the metadata's own signature (on the EntityDescriptor or the EntitiesDescriptor)
        against any of `pems`. Raises ValueError when it doesn't verify."""
        signature_nodes = root.xpath(
            "/md:EntityDescriptor/ds:Signature | /md:EntitiesDescriptor/ds:Signature",
            namespaces=NS_MAP,
        )
        if len(signature_nodes) != 1:
            raise ValueError("Metadata has no single signature to verify")
        xmlsec.tree.add_ids(root, ["ID"])
        last_exc: Exception | None = None
        for pem in pems:
            try:
                ctx = xmlsec.SignatureContext()
                ctx.key = xmlsec.Key.from_memory(pem, xmlsec.constants.KeyDataFormatCertPem, None)
                ctx.verify(signature_nodes[0])
                return
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
        raise ValueError("Failed to verify Metadata signature") from last_exc

    def check_metadata_signature(self, root: etree.Element, descriptor: etree.Element) -> None:
        """With a trust certificate the metadata must be signed by it. Without one, a signature that
        is present must verify against the certificates the metadata publishes."""
        has_signature = bool(
            root.xpath(
                "/md:EntityDescriptor/ds:Signature | /md:EntitiesDescriptor/ds:Signature",
                namespaces=NS_MAP,
            )
        )
        if self.signing_certificate is not None:
            if not has_signature:
                raise ValueError("Metadata is not signed, but a signing certificate is required")
            self.verify_signature(root, [self.signing_certificate.certificate_data])
            return
        if has_signature:
            pems = self.get_signing_certs(descriptor)
            if not pems:
                raise ValueError("Metadata is signed but no signing certificate is present")
            self.verify_signature(root, pems)

    def select_endpoint(
        self, endpoints: list[etree.Element]
    ) -> tuple[str, str] | tuple[None, None]:
        """Select the endpoint authentik should use out of `endpoints`, ignoring any endpoint
        with a binding we don't support. Endpoints are picked by `BINDING_PREFERENCE` first,
        then by the order they're listed in."""
        supported = []
        for endpoint in endpoints:
            binding = endpoint.attrib.get("Binding")
            location = endpoint.attrib.get("Location")
            if binding not in BINDING_TYPES or not location:
                LOGGER.debug(
                    "Skipping endpoint with unsupported binding", binding=binding, location=location
                )
                continue
            supported.append((binding, location))
        if not supported:
            return None, None
        return sorted(supported, key=lambda endpoint: BINDING_PREFERENCE.index(endpoint[0]))[0]

    def parse(self, raw_xml: str) -> IdentityProviderMetadata:
        """Parse raw XML to IdentityProviderMetadata"""
        if self.signing_certificate is None and not self.accept_published_certs:
            raise ValueError(
                "Metadata needs a trust certificate, the certificates in the metadata are not "
                "accepted"
            )
        root = lxml_from_string(raw_xml.encode())

        entity_id = root.attrib["entityID"]
        descriptors = root.findall(f"{{{NS_SAML_METADATA}}}IDPSSODescriptor")
        if len(descriptors) < 1:
            raise ValueError("no IDPSSODescriptor objects found.")
        # Even if multiple descriptors exist, we can only configure one
        descriptor = descriptors[0]

        sso_services = descriptor.findall(f"{{{NS_SAML_METADATA}}}SingleSignOnService")
        if len(sso_services) < 1:
            raise ValueError("No SingleSignOnService found.")
        sso_binding, sso_location = self.select_endpoint(sso_services)
        if not sso_binding:
            raise ValueError(
                "No SingleSignOnService with a supported binding found. "
                "Only HTTP-POST and HTTP-Redirect are supported."
            )

        signing_pems = self.get_signing_certs(descriptor)
        signing_keypair = (
            CertificateKeyPair(certificate_data=signing_pems[0]) if signing_pems else None
        )
        self.check_metadata_signature(root, descriptor)

        # Collect the NameIDFormats we support, formats we don't know are skipped
        name_id_formats = []
        for name_id_format in descriptor.findall(f"{{{NS_SAML_METADATA}}}NameIDFormat"):
            value = (name_id_format.text or "").strip()
            if value in SAMLNameIDPolicy.values:
                name_id_formats.append(SAMLNameIDPolicy(value))
            else:
                LOGGER.debug("Skipping unsupported NameIDFormat", name_id_format=value)

        slo_services = descriptor.findall(f"{{{NS_SAML_METADATA}}}SingleLogoutService")
        slo_binding, slo_location = self.select_endpoint(slo_services)

        display_names = root.xpath(
            "./md:Extensions/mdui:UIInfo/mdui:DisplayName | "
            "./md:IDPSSODescriptor/md:Extensions/mdui:UIInfo/mdui:DisplayName",
            namespaces=NS_MAP,
        )
        display_name = next(
            (
                (node.text or "").strip()
                for node in display_names
                if node.attrib.get("{http://www.w3.org/XML/1998/namespace}lang") == "en"
                and (node.text or "").strip()
            ),
            next((node.text or "").strip() for node in display_names if (node.text or "").strip())
            if display_names
            else None,
        )

        return IdentityProviderMetadata(
            entity_id=entity_id,
            sso_binding=sso_binding,
            sso_location=sso_location,
            slo_binding=slo_binding,
            slo_location=slo_location,
            name_id_formats=name_id_formats or None,
            signing_keypair=signing_keypair,
            signing_cert_pems=signing_pems,
            encryption_cert_pems=self.get_keydescriptor_cert_pems(descriptor, use="encryption"),
            want_authn_requests_signed=descriptor.attrib.get("WantAuthnRequestsSigned", "").lower()
            == "true",
            display_name=display_name or None,
        )
