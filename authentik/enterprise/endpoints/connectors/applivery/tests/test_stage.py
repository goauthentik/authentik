from datetime import timedelta
from json import loads

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from django.urls import reverse
from django.utils.timezone import now

from authentik.brands.models import Brand
from authentik.core.tests.utils import create_test_brand, create_test_flow
from authentik.crypto.models import CertificateKeyPair
from authentik.endpoints.models import Device, DeviceConnection, EndpointStage, StageMode
from authentik.enterprise.endpoints.connectors.applivery.controller import AppliveryController
from authentik.enterprise.endpoints.connectors.applivery.models import AppliveryConnector
from authentik.flows.models import FlowDesignation, FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_DEVICE
from authentik.flows.tests import FlowTestCase
from authentik.lib.generators import generate_id
from authentik.lib.tests.utils import load_fixture

TEST_PAGE_1 = loads(load_fixture("fixtures/devices_page_1.json"))
TEST_RAW_DEVICE = TEST_PAGE_1["data"]["items"][0]
DEVICE_SERIAL = TEST_RAW_DEVICE["summary"]["serialNumber"]  # Uppercase: "C02ZN123MD6R"
DEVICE_ID = TEST_RAW_DEVICE["id"]  # Mixed case: "6601A1B2C3D4E5F600000001"
DEVICE_UDID = TEST_RAW_DEVICE["summary"]["udid"]


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn)])


class TestAppliveryStage(FlowTestCase):
    def setUp(self):
        super().setUp()
        self.connector = AppliveryConnector.objects.create(
            name=generate_id(),
            url="https://api.applivery.io/v1",
            organization_id="507f1f77bcf86cd799439011",
            token=generate_id(),
        )
        self.device = Device.objects.create(identifier=DEVICE_SERIAL, name=generate_id())
        DeviceConnection.objects.create(
            device=self.device, connector=self.connector
        ).create_snapshot(
            AppliveryController(self.connector).convert_device_data(TEST_RAW_DEVICE, None)
        )

        self.ca_key = ec.generate_private_key(ec.SECP256R1())
        self.ca = (
            x509.CertificateBuilder()
            .subject_name(_name("Applivery test CA"))
            .issuer_name(_name("Applivery test CA"))
            .public_key(self.ca_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now() - timedelta(days=1))
            .not_valid_after(now() + timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .add_extension(
                x509.KeyUsage(
                    digital_signature=False,
                    content_commitment=False,
                    key_encipherment=False,
                    data_encipherment=False,
                    key_agreement=False,
                    key_cert_sign=True,
                    crl_sign=True,
                    encipher_only=False,
                    decipher_only=False,
                ),
                critical=True,
            )
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(self.ca_key.public_key()),
                critical=False,
            )
            .sign(self.ca_key, hashes.SHA256())
        )

        self.kp = CertificateKeyPair.objects.create(
            name=generate_id(),
            certificate_data=self.ca.public_bytes(serialization.Encoding.PEM).decode(),
        )
        self.connector.certificate_authorities.add(self.kp)

        self.flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        self.stage = EndpointStage.objects.create(
            name=generate_id(), mode=StageMode.REQUIRED, connector=self.connector
        )
        FlowStageBinding.objects.create(target=self.flow, stage=self.stage, order=0)

    def _issue_cert(
        self, cn: str, san_entries: list[x509.GeneralName] | None = None
    ) -> x509.Certificate:
        dev_key = ec.generate_private_key(ec.SECP256R1())
        # `MTLSStageView.validate_cert()` uses `PolicyBuilder().build_client_verifier()`,
        # which requires a SubjectAlternativeName extension on every client certificate.
        effective_san = (
            san_entries if san_entries is not None else [x509.RFC822Name("alice@example.com")]
        )
        builder = (
            x509.CertificateBuilder()
            .subject_name(_name(cn))
            .issuer_name(self.ca.subject)
            .public_key(dev_key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now() - timedelta(days=1))
            .not_valid_after(now() + timedelta(days=1))
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(self.ca_key.public_key()),
                critical=False,
            )
            .add_extension(x509.SubjectAlternativeName(effective_san), critical=False)
        )
        return builder.sign(self.ca_key, hashes.SHA256())

    def _get(self, cert: x509.Certificate):
        pem = cert.public_bytes(serialization.Encoding.PEM).decode()
        return self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug}),
            headers={"X-Forwarded-TLS-Client-Cert": "".join(pem.splitlines()[1:-1])},
        )

    def test_match_by_cn_uppercase_serial(self):
        cert = self._issue_cert(cn=DEVICE_SERIAL)
        with self.assertFlowFinishes() as plan:
            self.assertEqual(self._get(cert).status_code, 200)
        self.assertEqual(plan().context[PLAN_CONTEXT_DEVICE], self.device)

    def test_match_by_san_uri(self):
        cert = self._issue_cert(
            cn="unrelated-cn",
            san_entries=[x509.UniformResourceIdentifier(f"urn:device:applivery:id:{DEVICE_ID}")],
        )
        with self.assertFlowFinishes() as plan:
            self.assertEqual(self._get(cert).status_code, 200)
        self.assertEqual(plan().context[PLAN_CONTEXT_DEVICE], self.device)

    def test_match_by_udid_in_dns_san(self):
        cert = self._issue_cert(
            cn="unrelated-cn",
            san_entries=[x509.DNSName(DEVICE_UDID)],
        )
        with self.assertFlowFinishes() as plan:
            self.assertEqual(self._get(cert).status_code, 200)
        self.assertEqual(plan().context[PLAN_CONTEXT_DEVICE], self.device)

    def test_uninterpolated_tag_fails_closed(self):
        cert = self._issue_cert(
            cn="{{device.serialNumber}}",
            san_entries=[x509.UniformResourceIdentifier("urn:device:applivery:id:{{device.id}}")],
        )
        with self.assertFlowFinishes() as plan:
            res = self._get(cert)
            self.assertStageResponse(res, self.flow, component="ak-stage-access-denied")
        self.assertNotIn(PLAN_CONTEXT_DEVICE, plan().context)

    def test_empty_values_fail_closed(self):
        cert = self._issue_cert(
            cn="   ",
            san_entries=[x509.UniformResourceIdentifier("urn:device:applivery:id:")],
        )
        with self.assertFlowFinishes() as plan:
            res = self._get(cert)
            self.assertStageResponse(res, self.flow, component="ak-stage-access-denied")
        self.assertNotIn(PLAN_CONTEXT_DEVICE, plan().context)

    def test_not_found_required(self):
        cert = self._issue_cert(cn="UNKNOWN-SERIAL")
        with self.assertFlowFinishes() as plan:
            res = self._get(cert)
            self.assertStageResponse(res, self.flow, component="ak-stage-access-denied")
        self.assertNotIn(PLAN_CONTEXT_DEVICE, plan().context)

    def test_not_found_optional(self):
        self.stage.mode = StageMode.OPTIONAL
        self.stage.save()
        cert = self._issue_cert(cn="UNKNOWN-SERIAL")
        with self.assertFlowFinishes() as plan:
            self.assertEqual(self._get(cert).status_code, 200)
        self.assertIsNone(plan().context[PLAN_CONTEXT_DEVICE])

    def test_connector_scoping(self):
        other = AppliveryConnector.objects.create(
            name=generate_id(),
            url="https://api.applivery.io/v1",
            organization_id="507f1f77bcf86cd799439022",
            token=generate_id(),
        )
        other.certificate_authorities.add(self.kp)
        self.stage.connector = other
        self.stage.save()

        cert = self._issue_cert(cn=DEVICE_SERIAL)
        with self.assertFlowFinishes() as plan:
            res = self._get(cert)
            self.assertStageResponse(res, self.flow, component="ak-stage-access-denied")
        self.assertNotIn(PLAN_CONTEXT_DEVICE, plan().context)

    def test_brand_ca_fallback(self):
        cert = self._issue_cert(cn=DEVICE_SERIAL)
        self.connector.certificate_authorities.clear()
        Brand.objects.all().delete()
        create_test_brand().client_certificates.add(self.kp)
        with self.assertFlowFinishes() as plan:
            self.assertEqual(self._get(cert).status_code, 200)
        self.assertEqual(plan().context[PLAN_CONTEXT_DEVICE], self.device)

    def test_no_ca(self):
        cert = self._issue_cert(cn=DEVICE_SERIAL)
        self.connector.certificate_authorities.clear()
        Brand.objects.all().delete()
        create_test_brand()
        with self.assertFlowFinishes() as plan:
            res = self._get(cert)
            self.assertStageResponse(res, self.flow, component="ak-stage-access-denied")
        self.assertNotIn(PLAN_CONTEXT_DEVICE, plan().context)
