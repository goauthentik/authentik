from cryptography.x509 import (
    Certificate,
    DNSName,
    ExtensionNotFound,
    NameOID,
    SubjectAlternativeName,
    UniformResourceIdentifier,
)
from django.db.models import Q
from django.db.models.functions import Lower
from rest_framework.exceptions import PermissionDenied

from authentik.brands.models import Brand
from authentik.crypto.models import CertificateKeyPair, fingerprint_sha256
from authentik.endpoints.models import Device, EndpointStage, StageMode
from authentik.enterprise.stages.mtls.stage import PLAN_CONTEXT_CERTIFICATE, MTLSStageView
from authentik.flows.planner import PLAN_CONTEXT_DEVICE

# SAN URI scheme recommended in the Applivery Certificate Profile, set with Applivery's
# interpolation tags as `urn:device:applivery:id:{{device.id}}`
APPLIVERY_URI_PREFIX = "urn:device:applivery:id:"
VENDOR_PREFIX = "deviceconnection__devicefactsnapshot__data__vendor__applivery.io"


class AppliveryStageView(MTLSStageView):
    def get_authorities(self):
        # Applivery delivers certificates issued by the customer's own CA over SCEP/NDES;
        # the CA is configured on the connector, falling back to the brand's certificates.
        stage: EndpointStage = self.executor.current_stage
        cas = CertificateKeyPair.objects.filter(appliveryconnector=stage.connector_id)
        if cas.exists():
            return cas.order_by("name")
        brand: Brand = self.request.brand
        if brand.client_certificates.exists():
            return brand.client_certificates.order_by("name")
        return None

    def get_device_ids(self, cert: Certificate) -> list[str]:
        """Candidate identifiers from the certificate's CN and SAN.

        Subject is `CN={{device.serialNumber}}` and the SAN URI
        `urn:device:applivery:id:{{device.id}}`, per the documented profile.
        """
        raw_values = [x.value for x in cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)]
        try:
            san_ext = cert.extensions.get_extension_for_class(SubjectAlternativeName)
            raw_values.extend(san_ext.value.get_values_for_type(UniformResourceIdentifier))
            raw_values.extend(san_ext.value.get_values_for_type(DNSName))
        except ExtensionNotFound:
            # SAN is optional; fall back to CN-derived identifiers only.
            pass
        return [
            normalized
            for value in raw_values
            if (normalized := str(value).removeprefix(APPLIVERY_URI_PREFIX).strip().lower())
        ]

    def lookup_device(self, cert: Certificate, mode: StageMode):
        stage: EndpointStage = self.executor.current_stage
        values = self.get_device_ids(cert)
        self.logger.debug("Looking for devices", applivery_device_id=values)
        device = None
        if values:
            # `Device.identifier` preserves uppercase hardware serials so devices merge with
            # Agent/Fleet/Intune; annotate Lower("identifier") for case-insensitive CN match.
            # Keep `deviceconnection__connector` inside each Q branch so Django binds the
            # connector filter and snapshot lookup to the same `deviceconnection` join.
            device = (
                Device.objects.annotate(identifier_lower=Lower("identifier"))
                .filter(
                    Q(
                        deviceconnection__connector=stage.connector_id,
                        **{f"{VENDOR_PREFIX}__id__in": values},
                    )
                    | Q(
                        deviceconnection__connector=stage.connector_id,
                        **{f"{VENDOR_PREFIX}__udid__in": values},
                    )
                    | Q(
                        deviceconnection__connector=stage.connector_id,
                        identifier_lower__in=values,
                    )
                )
                .first()
            )
        if not device and mode == StageMode.REQUIRED:
            raise PermissionDenied("Failed to find device")
        self.executor.plan.context[PLAN_CONTEXT_DEVICE] = device
        self.executor.plan.context[PLAN_CONTEXT_CERTIFICATE] = self._cert_to_dict(cert)
        return self.executor.stage_ok()

    def dispatch(self, request, *args, **kwargs):
        stage: EndpointStage = self.executor.current_stage
        try:
            cert = self.get_cert(stage.mode)
            if not cert:
                return self.executor.stage_ok()
            self.logger.debug("Received certificate", cert=fingerprint_sha256(cert))
            return self.lookup_device(cert, stage.mode)
        except PermissionDenied as exc:
            return self.executor.stage_invalid(error_message=exc.detail)
