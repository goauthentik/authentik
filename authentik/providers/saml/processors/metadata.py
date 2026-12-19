"""SAML Identity Provider Metadata Processor"""

from collections.abc import Iterator
from hashlib import sha256

import xmlsec  # nosec
from cryptography.x509 import load_pem_x509_certificate
from django.http import HttpRequest
from django.urls import reverse
from lxml.etree import Element, SubElement, _Element, tostring  # nosec

from authentik.common.saml.constants import (
    NS_MAP,
    NS_SAML_METADATA,
    NS_SAML_PROTOCOL,
    NS_SIGNATURE,
    SAML_BINDINGS_SUPPORTED,
    SAML_NAME_ID_FORMAT_EMAIL,
    SAML_NAME_ID_FORMAT_PERSISTENT,
    SAML_NAME_ID_FORMAT_TRANSIENT,
    SAML_NAME_ID_FORMAT_X509,
    SIGN_ALGORITHM_TRANSFORM_MAP,
)
from authentik.common.saml.utils import x509_certificate_b64
from authentik.crypto.keyring import candidate_cert_pems
from authentik.providers.saml.models import SAMLProvider
from authentik.providers.saml.processors.signature import sign_xml_element


class MetadataProcessor:
    """SAML Identity Provider Metadata Processor"""

    provider: SAMLProvider
    http_request: HttpRequest
    force_binding: str | None

    def __init__(self, provider: SAMLProvider, request: HttpRequest):
        self.provider = provider
        self.http_request = request
        self.force_binding = None
        self.xml_id = "_" + sha256(f"{provider.name}-{provider.pk}".encode("ascii")).hexdigest()

    def _get_issuer_value(self) -> str:
        """Get issuer value, with fallback to generated URL if empty"""
        # If user has set an override issuer, use it
        if self.provider.issuer_override:
            return self.provider.issuer_override

        return self.http_request.build_absolute_uri(
            reverse(
                "authentik_providers_saml:metadata-download",
                kwargs={"application_slug": self.provider.application.slug},
            )
        )

    # Using type unions doesn't work with cython types (which is what lxml is)
    def get_signing_key_descriptor(self) -> Element | None:
        return next(self.iter_signing_key_descriptors(), None)

    def iter_signing_key_descriptors(self) -> Iterator[Element]:
        """Yield signing KeyDescriptor entries (single KP first, else ring order)."""
        for pem in candidate_cert_pems(
            kp=self.provider.signing_kp,
            ring=getattr(self.provider, "signing_kp_ring", None),
        ):
            key_descriptor = Element(f"{{{NS_SAML_METADATA}}}KeyDescriptor")
            key_descriptor.attrib["use"] = "signing"
            key_info = SubElement(key_descriptor, f"{{{NS_SIGNATURE}}}KeyInfo")
            x509_data = SubElement(key_info, f"{{{NS_SIGNATURE}}}X509Data")
            x509_certificate = SubElement(x509_data, f"{{{NS_SIGNATURE}}}X509Certificate")
            # Only the leaf is published, even when the keypair holds a chain
            x509_certificate.text = x509_certificate_b64(
                load_pem_x509_certificate(pem.encode("utf-8"))
            )
            yield key_descriptor

    def get_name_id_formats(self) -> Iterator[Element]:
        """Get compatible NameID Formats"""
        formats = [
            SAML_NAME_ID_FORMAT_EMAIL,
            SAML_NAME_ID_FORMAT_PERSISTENT,
            SAML_NAME_ID_FORMAT_X509,
            SAML_NAME_ID_FORMAT_TRANSIENT,
        ]
        for name_id_format in formats:
            element = Element(f"{{{NS_SAML_METADATA}}}NameIDFormat")
            element.text = name_id_format
            yield element

    def _get_unified_url(self) -> str:
        """Get the unified SAML endpoint URL"""
        return self.http_request.build_absolute_uri(
            reverse(
                "authentik_providers_saml:base",
                kwargs={"application_slug": self.provider.application.slug},
            )
        )

    def get_sso_bindings(self) -> Iterator[Element]:
        """Get all SSO Bindings - both point to unified endpoint"""
        unified_url = self._get_unified_url()
        for binding in SAML_BINDINGS_SUPPORTED:
            if self.force_binding and self.force_binding != binding:
                continue
            element = Element(f"{{{NS_SAML_METADATA}}}SingleSignOnService")
            element.attrib["Binding"] = binding
            element.attrib["Location"] = unified_url
            yield element

    def get_slo_bindings(self) -> Iterator[Element]:
        """Get all SLO Bindings - both point to unified endpoint"""
        unified_url = self._get_unified_url()
        for binding in SAML_BINDINGS_SUPPORTED:
            if self.force_binding and self.force_binding != binding:
                continue
            element = Element(f"{{{NS_SAML_METADATA}}}SingleLogoutService")
            element.attrib["Binding"] = binding
            element.attrib["Location"] = unified_url
            yield element

    def _prepare_signature(self, entity_descriptor: _Element):
        sign_algorithm_transform = SIGN_ALGORITHM_TRANSFORM_MAP.get(
            self.provider.signature_algorithm, xmlsec.constants.TransformRsaSha1
        )
        signature = xmlsec.template.create(
            entity_descriptor,
            xmlsec.constants.TransformExclC14N,
            sign_algorithm_transform,
            ns=xmlsec.constants.DSigNs,
        )
        entity_descriptor.append(signature)

    def _sign(self, entity_descriptor: _Element) -> None:
        sign_xml_element(entity_descriptor, self.provider)

    def add_children(self, entity_descriptor: _Element):
        self.add_idp_sso(entity_descriptor)

    def add_idp_sso(self, entity_descriptor: _Element):
        idp_sso_descriptor = SubElement(
            entity_descriptor, f"{{{NS_SAML_METADATA}}}IDPSSODescriptor"
        )
        idp_sso_descriptor.attrib["protocolSupportEnumeration"] = NS_SAML_PROTOCOL
        if self.provider.verification_kp_id or getattr(self.provider, "verification_kp_ring", None):
            idp_sso_descriptor.attrib["WantAuthnRequestsSigned"] = "true"

        for kd in self.iter_signing_key_descriptors():
            idp_sso_descriptor.append(kd)

        for binding in self.get_slo_bindings():
            idp_sso_descriptor.append(binding)

        for name_id_format in self.get_name_id_formats():
            idp_sso_descriptor.append(name_id_format)

        for binding in self.get_sso_bindings():
            idp_sso_descriptor.append(binding)

    def build_entity_descriptor(self) -> str:
        """Build full EntityDescriptor"""
        entity_descriptor = Element(f"{{{NS_SAML_METADATA}}}EntityDescriptor", nsmap=NS_MAP)
        entity_descriptor.attrib["ID"] = self.xml_id
        entity_descriptor.attrib["entityID"] = self._get_issuer_value()

        signing = bool(self.provider.signing_kp) or bool(
            getattr(self.provider, "signing_kp_ring", None)
        )
        if signing:
            self._prepare_signature(entity_descriptor)

        self.add_children(entity_descriptor)

        if signing:
            self._sign(entity_descriptor)

        return tostring(entity_descriptor).decode()
