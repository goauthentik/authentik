from hashlib import sha256
from json import loads
from time import time
from urllib.parse import parse_qs, urlparse

from django.urls import reverse
from jwt import decode, encode

from authentik.blueprints.tests import reconcile_app
from authentik.core.models import Group
from authentik.core.tests.utils import create_test_flow, create_test_user
from authentik.endpoints.connectors.agent.api.connectors import AgentDeviceConnection
from authentik.endpoints.connectors.agent.models import AgentConnector, DeviceToken, EnrollmentToken
from authentik.endpoints.models import Device, DeviceAccessGroup, EndpointStage, StageMode
from authentik.enterprise.endpoints.connectors.agent.views.auth_interactive import QS_AGENT_IA_TOKEN
from authentik.enterprise.tests import enterprise_test
from authentik.flows.models import FlowStageBinding
from authentik.flows.tests import APIFlowTestCase
from authentik.lib.generators import generate_id
from authentik.policies.models import PolicyBinding


class TestConnectorAuthIA(APIFlowTestCase):

    def setUp(self):
        self.connector = AgentConnector.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
        )
        self.token = EnrollmentToken.objects.create(name=generate_id(), connector=self.connector)
        self.device = Device.objects.create(
            name=generate_id(),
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
        self.user = create_test_user()

    @enterprise_test()
    def test_auth_ia_initiate(self):
        response = self.client.post(
            reverse("authentik_api:agentconnector-auth-ia"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 200)

    @enterprise_test()
    @reconcile_app("authentik_crypto")
    def test_auth_ia_fulfill(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("authentik_api:agentconnector-auth-ia"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH=sha256(self.device_token.key.encode()).hexdigest(),
        )
        self.assertEqual(response.status_code, 200)
        res = loads(response.content)
        response = self.client.get(
            res["url"],
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH=sha256(self.device_token.key.encode()).hexdigest(),
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Permission denied", response.content)

    @enterprise_test()
    @reconcile_app("authentik_crypto")
    def test_auth_ia_fulfill_policy(self):
        device_group = DeviceAccessGroup.objects.create(name=generate_id())
        self.device.access_group = device_group
        self.device.save()

        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)

        PolicyBinding.objects.create(target=device_group, group=group, order=0)

        self.client.force_login(self.user)
        response = self.client.post(
            reverse("authentik_api:agentconnector-auth-ia"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH=sha256(self.device_token.key.encode()).hexdigest(),
        )
        self.assertEqual(response.status_code, 200)
        res = loads(response.content)
        response = self.client.get(
            res["url"],
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH=sha256(self.device_token.key.encode()).hexdigest(),
        )
        self.assertEqual(response.status_code, 302)
        url = urlparse(response.url)
        self.assertEqual(url.scheme, "goauthentik.io")
        qs = parse_qs(url.query)
        raw_token = qs[QS_AGENT_IA_TOKEN][0]
        token = decode(raw_token.encode(), options={"verify_signature": False})
        self.assertEqual(token["iss"], "goauthentik.io/platform")
        self.assertEqual(token["aud"], str(self.device.pk))

    @enterprise_test()
    @reconcile_app("authentik_crypto")
    def test_auth_ia_fulfill_dth_v2(self):
        """DTHv2 only, presented again to the endpoint stage in the same transaction"""
        stage = EndpointStage.objects.create(connector=self.connector, mode=StageMode.REQUIRED)
        FlowStageBinding.objects.create(
            stage=stage, target=self.connector.authorization_flow, order=0
        )
        device_group = DeviceAccessGroup.objects.create(name=generate_id())
        self.device.access_group = device_group
        self.device.save()
        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)
        PolicyBinding.objects.create(target=device_group, group=group, order=0)
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("authentik_api:agentconnector-auth-ia"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 200)
        url = loads(response.content)["url"]
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        response = self.client.get(url, HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token)
        self.assertEqual(response.status_code, 302)
        response = self.client.get(
            reverse(
                "authentik_api:flow-executor",
                kwargs={"flow_slug": self.connector.authorization_flow.slug},
            ),
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token,
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        res = loads(response.content)
        self.assertEqual(res["component"], "xak-flow-redirect")
        self.assertEqual(urlparse(res["to"]).scheme, "goauthentik.io")

    @enterprise_test()
    @reconcile_app("authentik_crypto")
    def test_auth_ia_no_dth(self):
        device_group = DeviceAccessGroup.objects.create(name=generate_id())
        self.device.access_group = device_group
        self.device.save()
        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)
        PolicyBinding.objects.create(target=device_group, group=group, order=0)
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("authentik_api:agentconnector-auth-ia"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 200)
        url = loads(response.content)["url"]
        response = self.client.get(url)
        self.assertEqual(response.status_code, 400)

    @enterprise_test()
    @reconcile_app("authentik_crypto")
    def test_auth_ia_dth_v2_invalid(self):
        """Wrong key, rejected even with a valid DTH alongside"""
        device_group = DeviceAccessGroup.objects.create(name=generate_id())
        self.device.access_group = device_group
        self.device.save()
        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)
        PolicyBinding.objects.create(target=device_group, group=group, order=0)
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("authentik_api:agentconnector-auth-ia"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 200)
        url = loads(response.content)["url"]
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=generate_id(),
            algorithm="HS512",
        )
        response = self.client.get(
            url,
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH=sha256(self.device_token.key.encode()).hexdigest(),
            HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token,
        )
        self.assertEqual(response.status_code, 400)

    @enterprise_test()
    @reconcile_app("authentik_crypto")
    def test_auth_ia_dth_v2_wrong_iss(self):
        device_group = DeviceAccessGroup.objects.create(name=generate_id())
        self.device.access_group = device_group
        self.device.save()
        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)
        PolicyBinding.objects.create(target=device_group, group=group, order=0)
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("authentik_api:agentconnector-auth-ia"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 200)
        url = loads(response.content)["url"]
        iat = int(time())
        token = encode(
            {
                "iss": generate_id(),
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        response = self.client.get(url, HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token)
        self.assertEqual(response.status_code, 400)

    @enterprise_test()
    @reconcile_app("authentik_crypto")
    def test_auth_ia_dth_v2_replay(self):
        """A DTHv2 is single use per transaction, so a second sign-in can't reuse it"""
        device_group = DeviceAccessGroup.objects.create(name=generate_id())
        self.device.access_group = device_group
        self.device.save()
        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)
        PolicyBinding.objects.create(target=device_group, group=group, order=0)
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("authentik_api:agentconnector-auth-ia"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        self.assertEqual(response.status_code, 200)
        url = loads(response.content)["url"]
        iat = int(time())
        token = encode(
            {
                "iss": self.device.identifier,
                "aud": "goauthentik.io/platform/endpoint",
                "iat": iat,
                "exp": iat + 300,
                "jti": generate_id(),
            },
            key=self.device_token.key,
            algorithm="HS512",
        )
        response = self.client.get(url, HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token)
        self.assertEqual(response.status_code, 302)
        response = self.client.post(
            reverse("authentik_api:agentconnector-auth-ia"),
            HTTP_AUTHORIZATION=f"Bearer+agent {self.device_token.key}",
        )
        response = self.client.get(
            loads(response.content)["url"], HTTP_X_AUTHENTIK_PLATFORM_AUTH_DTH_V2=token
        )
        self.assertEqual(response.status_code, 400)
