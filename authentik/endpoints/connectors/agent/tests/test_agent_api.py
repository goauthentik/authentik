from datetime import timedelta
from unittest.mock import patch

from django.urls import reverse
from django.utils.timezone import now
from rest_framework.test import APITestCase

from authentik.blueprints.tests import reconcile_app
from authentik.core.tests.utils import (
    create_test_admin_user,
    create_test_cert,
    create_test_flow,
    create_test_user,
)
from authentik.endpoints.connectors.agent.api.connectors import AgentDeviceConnection
from authentik.endpoints.connectors.agent.models import AgentConnector, DeviceToken, EnrollmentToken
from authentik.endpoints.facts import OSFamily
from authentik.endpoints.models import Device, DeviceAccessGroup, EndpointStage
from authentik.flows.models import FlowStageBinding
from authentik.lib.generators import generate_id
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import AccessToken, OAuth2Provider
from authentik.providers.oauth2.tests.test_api import TEST_DSA_CERT, TEST_DSA_KEY
lazy from authentik.crypto.models import CertificateKeyPair, _load_private_key

CHECK_IN_DATA_VALID = {
    "disks": [],
    "hardware": {
        "cpu_count": 10,
        "cpu_name": "Apple M1 Pro",
        "manufacturer": "Apple Inc.",
        "memory_bytes": 34359738368,
        "model": "MacBookPro18,1",
        "serial": generate_id(),
    },
    "network": {
        "firewall_enabled": True,
        "hostname": "jens-mbp.lab.beryju.org",
        "interfaces": [],
    },
    "os": {"arch": "arm64", "family": "mac_os", "name": "macOS", "version": "15.7.1"},
    "processes": [],
    "vendor": {"io.goauthentik.platform": {"agent_version": "0.23.0-dev-8521"}},
}


class TestAgentAPI(APITestCase):

    def setUp(self):
        self.connector = AgentConnector.objects.create(name=generate_id())
        self.token = EnrollmentToken.objects.create(name=generate_id(), connector=self.connector)
        self.device = Device.objects.create(
            identifier=generate_id(),
        )
        self.connection = AgentDeviceConnection.objects.create(
            device=self.device,
            connector=self.connector,
        )
        self.device_token = DeviceToken.objects.create(
            device=self.connection,
            key=generate_id(),
        )

    def test_enroll(self):
        response = self.client.post(
            reverse("authentik_api:agentconnector-enroll"),
            data={"device_serial": generate_id(), "device_name": "bar"},
            HTTP_AUTHORIZATION=f"Bearer {self.token.key}",
        )
        self.assertEqual(response.status_code, 200)

    def test_enroll_disabled(self):
        self.connector.enabled = False
        self.connector.save()
        response = self.client.post(
            reverse("authentik_api:agentconnector-enroll"),
            data={"device_serial": generate_id(), "device_name": "bar"},
            HTTP_AUTHORIZATION=f"Bearer {self.token.key}",
        )
        self.assertEqual(response.status_code, 403)

    def test_enroll_token_delete(self):
        response = self.client.post(
            reverse("authentik_api:agentconnector-enroll"),
            data={"device_serial": self.device.identifier, "device_name": "bar"},
            HTTP_AUTHORIZATION=f"Bearer {self.token.key}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(DeviceToken.objects.filter(pk=self.device_token.pk).exists())
        self.assertEqual(DeviceToken.objects.filter(device=self.connection).count(), 1)

    def test_enroll_group(self):
        device_group = DeviceAccessGroup.objects.create(name=generate_id())
        self.token.device_group = device_group
        self.token.save()
        ident = generate_id()
        response = self.client.post(
            reverse("authentik_api:agentconnector-enroll"),
            data={"device_serial": ident, "device_name": "bar"},
            HTTP_AUTHORIZATION=f"Bearer {self.token.key}",
        )
        self.assertEqual(response.status_code, 200)
        device = Device.objects.filter(identifier=ident).first()
        self.assertIsNotNone(device)
        self.assertEqual(device.access_group, device_group)

    def test_enroll_expired(self):
        dev_id = generate_id()
        self.token.expiring = True
        self.token.expires = now() - timedelta(hours=1)
        self.token.save()
        response = self.client.post(
            reverse("authentik_api:agentconnector-enroll"),
            data={"device_serial": dev_id, "device_name": "bar"},
            HTTP_AUTHORIZATION=f"Bearer {self.token.key}",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Device.objects.filter(identifier=dev_id).exists())

    @reconcile_app("authentik_crypto")
    def test_config(self):
        response = self.client.get(
            reverse("authentik_api:agentconnector-agent-config"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 200)

    @reconcile_app("authentik_crypto")
    def test_config_endpoint_flows(self):
        flow = create_test_flow()
        other_flow = create_test_flow()
        stage = EndpointStage.objects.create(name=generate_id(), connector=self.connector)
        other_stage = EndpointStage.objects.create(
            name=generate_id(), connector=AgentConnector.objects.create(name=generate_id())
        )
        FlowStageBinding.objects.create(target=flow, stage=stage, order=0)
        FlowStageBinding.objects.create(target=flow, stage=stage, order=1)
        FlowStageBinding.objects.create(target=other_flow, stage=other_stage, order=0)
        response = self.client.get(
            reverse("authentik_api:agentconnector-agent-config"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["endpoint_flows"], [flow.slug])

    @reconcile_app("authentik_crypto")
    def test_config_disabled(self):
        self.connector.enabled = False
        self.connector.save()
        response = self.client.get(
            reverse("authentik_api:agentconnector-agent-config"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 403)

    @reconcile_app("authentik_crypto")
    def test_config_none(self):
        response = self.client.get(
            reverse("authentik_api:agentconnector-agent-config"),
            HTTP_AUTHORIZATION="Bearer foo",
        )
        self.assertEqual(response.status_code, 403)

    def test_check_in(self):
        response = self.client.post(
            reverse("authentik_api:agentconnector-check-in"),
            data=CHECK_IN_DATA_VALID,
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 204)

    def test_check_in_disabled(self):
        self.connector.enabled = False
        self.connector.save()
        response = self.client.post(
            reverse("authentik_api:agentconnector-check-in"),
            data=CHECK_IN_DATA_VALID,
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 403)

    def test_check_in_token_expired(self):
        self.device_token.expiring = True
        self.device_token.expires = now() - timedelta(hours=1)
        self.device_token.save()
        response = self.client.post(
            reverse("authentik_api:agentconnector-check-in"),
            data=CHECK_IN_DATA_VALID,
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 403)

    def test_check_in_device_expired(self):
        self.device.expiring = True
        self.device.expires = now() - timedelta(hours=1)
        self.device.save()
        response = self.client.post(
            reverse("authentik_api:agentconnector-check-in"),
            data=CHECK_IN_DATA_VALID,
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 403)

    def test_mdm_api_wrong_platform(self):
        self.client.force_login(create_test_admin_user())
        res = self.client.post(
            reverse(
                "authentik_api:agentconnector-mdm-config",
                kwargs={
                    "pk": self.connector.pk,
                },
            ),
            data={"platform": OSFamily.android, "enrollment_token": self.token.pk},
        )
        self.assertEqual(res.status_code, 400)
        self.assertJSONEqual(res.content, {"platform": ["Selected platform not supported"]})

    def test_mdm_api_wrong_token(self):
        self.client.force_login(create_test_admin_user())
        other_connector = AgentConnector.objects.create(name=generate_id())
        self.token.connector = other_connector
        self.token.save()
        res = self.client.post(
            reverse(
                "authentik_api:agentconnector-mdm-config",
                kwargs={
                    "pk": self.connector.pk,
                },
            ),
            data={"platform": OSFamily.macOS, "enrollment_token": self.token.pk},
        )
        self.assertEqual(res.status_code, 400)
        self.assertJSONEqual(res.content, {"enrollment_token": ["Invalid token for connector"]})

    def test_mdm_api_expired_token(self):
        self.client.force_login(create_test_admin_user())
        self.token.expires = now() - timedelta(hours=1)
        self.token.save()
        res = self.client.post(
            reverse(
                "authentik_api:agentconnector-mdm-config",
                kwargs={
                    "pk": self.connector.pk,
                },
            ),
            data={"platform": OSFamily.macOS, "enrollment_token": self.token.pk},
        )
        self.assertEqual(res.status_code, 400)
        self.assertJSONEqual(res.content, {"enrollment_token": ["Token is expired"]})

    def test_mdm_api(self):
        self.client.force_login(create_test_admin_user())
        res = self.client.post(
            reverse(
                "authentik_api:agentconnector-mdm-config",
                kwargs={
                    "pk": self.connector.pk,
                },
            ),
            data={"platform": OSFamily.macOS, "enrollment_token": self.token.pk},
        )
        self.assertEqual(res.status_code, 200)

    def test_users_list(self):
        response = self.client.get(
            reverse("authentik_api:user-list"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 200)

    def test_other_api_forbidden(self):
        response = self.client.get(
            reverse("authentik_api:application-list"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 403)

    @reconcile_app("authentik_crypto")
    def test_auth_fed_rsa_does_not_load_private_key(self):
        """Test federated agent auth verifies RSA tokens without loading the private key"""
        user = create_test_user()
        cert = create_test_cert()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            signing_key=cert,
        )
        self.connector.jwt_federation_providers.add(provider)
        self.device.name = generate_id()
        self.device.save()
        PolicyBinding.objects.create(target=self.device, user=user, order=0)
        token = provider.encode(
            {
                "sub": str(user.pk),
                "exp": int((now() + timedelta(hours=1)).timestamp()),
            }
        )
        AccessToken.objects.create(provider=provider, token=token, user=user, auth_time=now())

        real_load_private_key = _load_private_key

        def forbid_provider_key(key_data: str):
            if key_data == cert.key_data:
                raise AssertionError("provider private key loaded during verification")
            return real_load_private_key(key_data)

        with patch("authentik.crypto.models._load_private_key", side_effect=forbid_provider_key):
            response = self.client.post(
                f"{reverse('authentik_api:agentconnector-auth-fed')}?device={self.device.name}",
                HTTP_AUTHORIZATION=f"Bearer {token}",
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.json())

    @reconcile_app("authentik_crypto")
    def test_auth_fed_secondary_signing_key(self):
        """Test federated agent auth verifies rotated tokens via secondary_signing_key"""
        user = create_test_user()
        old_cert = create_test_cert()
        new_cert = create_test_cert()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            signing_key=old_cert,
        )
        self.connector.jwt_federation_providers.add(provider)
        self.device.name = generate_id()
        self.device.save()
        PolicyBinding.objects.create(target=self.device, user=user, order=0)
        token = provider.encode(
            {
                "sub": str(user.pk),
                "exp": int((now() + timedelta(hours=1)).timestamp()),
            }
        )
        AccessToken.objects.create(provider=provider, token=token, user=user, auth_time=now())

        provider.signing_key = new_cert
        provider.secondary_signing_key = old_cert
        provider.save()

        real_load_private_key = _load_private_key

        def forbid_provider_keys(key_data: str):
            if key_data in {old_cert.key_data, new_cert.key_data}:
                raise AssertionError("provider private key loaded during verification")
            return real_load_private_key(key_data)

        with patch("authentik.crypto.models._load_private_key", side_effect=forbid_provider_keys):
            response = self.client.post(
                f"{reverse('authentik_api:agentconnector-auth-fed')}?device={self.device.name}",
                HTTP_AUTHORIZATION=f"Bearer {token}",
            )
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.json())

    @reconcile_app("authentik_crypto")
    def test_auth_fed_bad_keys(self):
        """Test bad secondary key doesn't break primary auth and bad primary fails with 403"""
        user = create_test_user()
        cert = create_test_cert()
        dsa_key = CertificateKeyPair.objects.create(
            name=generate_id(),
            certificate_data=TEST_DSA_CERT,
            key_data=TEST_DSA_KEY,
        )
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            signing_key=cert,
            secondary_signing_key=dsa_key,
        )
        self.connector.jwt_federation_providers.add(provider)
        self.device.name = generate_id()
        self.device.save()
        PolicyBinding.objects.create(target=self.device, user=user, order=0)
        token = provider.encode(
            {
                "sub": str(user.pk),
                "exp": int((now() + timedelta(hours=1)).timestamp()),
            }
        )
        AccessToken.objects.create(provider=provider, token=token, user=user, auth_time=now())

        response = self.client.post(
            f"{reverse('authentik_api:agentconnector-auth-fed')}?device={self.device.name}",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(response.status_code, 200)

        provider.signing_key = dsa_key
        provider.secondary_signing_key = None
        provider.save()
        response = self.client.post(
            f"{reverse('authentik_api:agentconnector-auth-fed')}?device={self.device.name}",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(response.status_code, 403)

    @reconcile_app("authentik_crypto")
    def test_auth_fed_hs256(self):
        """Test federated agent auth supports HS256 providers with no signing key"""
        user = create_test_user()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            signing_key=None,
        )
        self.connector.jwt_federation_providers.add(provider)
        self.device.name = generate_id()
        self.device.save()
        PolicyBinding.objects.create(target=self.device, user=user, order=0)
        token = provider.encode(
            {
                "sub": str(user.pk),
                "exp": int((now() + timedelta(hours=1)).timestamp()),
            }
        )
        AccessToken.objects.create(provider=provider, token=token, user=user, auth_time=now())

        response = self.client.post(
            f"{reverse('authentik_api:agentconnector-auth-fed')}?device={self.device.name}",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.json())

        # Rotating client_secret must invalidate the signature even though AccessToken exists
        provider.client_secret = generate_id()
        provider.save()
        rejected = self.client.post(
            f"{reverse('authentik_api:agentconnector-auth-fed')}?device={self.device.name}",
            HTTP_AUTHORIZATION=f"Bearer {token}",
        )
        self.assertEqual(rejected.status_code, 403)
