"""Token exchange of a device authentication token (OS login handoff)"""

from json import loads

from django.urls import reverse

from authentik.blueprints.tests import apply_blueprint, reconcile_app
from authentik.common.oauth.constants import (
    GRANT_TYPE_REFRESH_TOKEN,
    GRANT_TYPE_TOKEN_EXCHANGE,
    SCOPE_BOUND_KEY,
    SCOPE_OFFLINE_ACCESS,
    SCOPE_OPENID,
    TOKEN_TYPE_URI_ACCESS_TOKEN,
    TOKEN_TYPE_URI_AGENT_DEVICE_AUTH,
    TOKEN_TYPE_URI_AGENT_DEVICE_TOKEN,
    TOKEN_TYPE_URI_AUTHENTIK_TOKEN,
)
from authentik.core.models import Application
from authentik.core.tests.utils import create_test_cert, create_test_flow, create_test_user
from authentik.endpoints.connectors.agent.auth import agent_auth_issue_token
from authentik.endpoints.connectors.agent.models import (
    AgentConnector,
    AgentDeviceConnection,
    DeviceAuthenticationToken,
    DeviceToken,
)
from authentik.endpoints.models import Device
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.policies.dummy.models import DummyPolicy
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import (
    AccessToken,
    ClientType,
    GrantType,
    OAuth2Provider,
    RefreshToken,
    ScopeMapping,
)
from authentik.providers.oauth2.tests.test_dpop import DPoPProofBuilder
from authentik.providers.oauth2.tests.utils import OAuthTestCase

TOKEN_URL = "http://testserver/application/o/token/"


class TestDeviceAuthTokenExchange(OAuthTestCase):
    """Exchanging an agent's device authentication token for the user's own tokens"""

    @apply_blueprint("system/providers-oauth2.yaml")
    @reconcile_app("authentik_crypto")
    def setUp(self):
        super().setUp()
        # The CLI provider the desktop agent's profile belongs to
        self.provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            client_type=ClientType.PUBLIC,
            grant_types=[GrantType.TOKEN_EXCHANGE, GrantType.REFRESH_TOKEN],
            signing_key=create_test_cert(),
        )
        self.provider.property_mappings.set(ScopeMapping.objects.all())
        self.app = Application.objects.create(
            name=generate_id(), slug=generate_id(), provider=self.provider
        )

        self.connector = AgentConnector.objects.create(name=generate_id())
        self.connector.jwt_federation_providers.add(self.provider)
        self.device = Device.objects.create(name=generate_id(), identifier=generate_id())
        connection = AgentDeviceConnection.objects.create(
            device=self.device, connector=self.connector
        )
        self.device_token = DeviceToken.objects.create(device=connection, key=generate_id())
        self.user = create_test_user()
        PolicyBinding.objects.create(target=self.device, user=self.user, order=0)

        # A device authentication token as issued at the end of interactive auth
        self.auth_token = DeviceAuthenticationToken.objects.create(
            device=self.device, device_token=self.device_token, connector=self.connector
        )
        raw_token, exp = agent_auth_issue_token(
            self.device, self.connector, self.user, jti=str(self.auth_token.identifier)
        )
        self.auth_token.user = self.user
        self.auth_token.token = raw_token
        self.auth_token.expires = exp
        self.auth_token.save()

        self.token_url = reverse("authentik_providers_oauth2:token")
        self.data = {
            "grant_type": GRANT_TYPE_TOKEN_EXCHANGE,
            "client_id": self.provider.client_id,
            "subject_token": raw_token,
            "subject_token_type": TOKEN_TYPE_URI_AGENT_DEVICE_AUTH,
            "actor_token": self.device_token.key,
            "actor_token_type": TOKEN_TYPE_URI_AGENT_DEVICE_TOKEN,
            "scope": f"{SCOPE_OPENID} {SCOPE_OFFLINE_ACCESS}",
        }

    def test_exchange(self):
        """Exchange for an access and a normal refresh token"""
        response = self.client.post(self.token_url, self.data)
        self.assertEqual(response.status_code, 200, response.content)
        body = loads(response.content.decode())
        self.assertEqual(body["issued_token_type"], TOKEN_TYPE_URI_ACCESS_TOKEN)
        access = AccessToken.objects.get(token=body["access_token"])
        self.assertEqual(access.user, self.user)
        self.assertEqual(access.provider, self.provider)
        self.assertIsNone(access.actor)
        # Refresh tokens are only stored hashed
        refresh = RefreshToken.objects.get(user=self.user, provider=self.provider)
        self.assertIsNotNone(refresh.family)
        self.assertEqual(refresh.family, access.family)
        self.assertIsNone(refresh.dpop_jkt)
        self.auth_token.refresh_from_db()
        self.assertTrue(self.auth_token.exchanged)
        event: Event = Event.objects.filter(
            action=EventAction.LOGIN, context__auth_method="token_exchange"
        ).first()
        self.assertIsNotNone(event)
        self.assertEqual(event.user["pk"], self.user.pk)
        self.assertEqual(event.context["device"]["name"], self.device.name)

        response = self.client.post(
            self.token_url,
            {
                "grant_type": GRANT_TYPE_REFRESH_TOKEN,
                "client_id": self.provider.client_id,
                "refresh_token": body["refresh_token"],
                "scope": f"{SCOPE_OPENID} {SCOPE_OFFLINE_ACCESS}",
            },
        )
        self.assertEqual(response.status_code, 200, response.content)

    def test_exchange_without_offline_access(self):
        """No refresh token without offline_access"""
        response = self.client.post(self.token_url, self.data | {"scope": SCOPE_OPENID})
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn("refresh_token", loads(response.content.decode()))

    def test_exchange_once(self):
        """A token can only be exchanged once"""
        self.assertEqual(self.client.post(self.token_url, self.data).status_code, 200)
        response = self.client.post(self.token_url, self.data)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")

    def test_exchange_key_bound(self):
        """bound_key binds the refresh token to the DPoP proof's key"""
        proof = DPoPProofBuilder()
        response = self.client.post(
            self.token_url,
            self.data | {"scope": f"{SCOPE_OPENID} {SCOPE_OFFLINE_ACCESS} {SCOPE_BOUND_KEY}"},
            HTTP_DPOP=proof.make_header(TOKEN_URL),
        )
        self.assertEqual(response.status_code, 200, response.content)
        refresh_token = loads(response.content.decode())["refresh_token"]
        refresh = RefreshToken.objects.get(user=self.user, provider=self.provider)
        self.assertEqual(refresh.dpop_jkt, proof.jkt)

        # Renewing needs the same key
        data = {
            "grant_type": GRANT_TYPE_REFRESH_TOKEN,
            "client_id": self.provider.client_id,
            "refresh_token": refresh_token,
            "scope": f"{SCOPE_OPENID} {SCOPE_OFFLINE_ACCESS}",
        }
        response = self.client.post(
            self.token_url,
            data,
            HTTP_DPOP=DPoPProofBuilder().build(htu=TOKEN_URL, jti=generate_id()),
        )
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            self.token_url,
            data,
            HTTP_DPOP=proof.build(htu=TOKEN_URL, jti=generate_id()),
        )
        self.assertEqual(response.status_code, 200, response.content)

    def test_exchange_key_bound_without_proof(self):
        """bound_key without a DPoP proof is refused"""
        response = self.client.post(
            self.token_url,
            self.data | {"scope": f"{SCOPE_OPENID} {SCOPE_OFFLINE_ACCESS} {SCOPE_BOUND_KEY}"},
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_request")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_exchange_proof_without_bound_key(self):
        """A DPoP proof without bound_key is refused"""
        response = self.client.post(
            self.token_url, self.data, HTTP_DPOP=DPoPProofBuilder().make_header(TOKEN_URL)
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_request")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_wrong_device_token(self):
        """An unknown device token is refused"""
        response = self.client.post(self.token_url, self.data | {"actor_token": generate_id()})
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_other_device_token(self):
        """The device token of another device can't exchange this device's token"""
        other = Device.objects.create(name=generate_id(), identifier=generate_id())
        other_token = DeviceToken.objects.create(
            device=AgentDeviceConnection.objects.create(device=other, connector=self.connector),
            key=generate_id(),
        )
        response = self.client.post(self.token_url, self.data | {"actor_token": other_token.key})
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_missing_device_token(self):
        """A missing device token or a wrong actor token type is refused"""
        response = self.client.post(self.token_url, self.data | {"actor_token": ""})
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_request")
        response = self.client.post(
            self.token_url, self.data | {"actor_token_type": TOKEN_TYPE_URI_AUTHENTIK_TOKEN}
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_request")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_unfinished_flow(self):
        """A token whose interactive auth never finished has no user"""
        self.auth_token.user = None
        self.auth_token.save()
        response = self.client.post(self.token_url, self.data)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_tampered_token(self):
        """A token that isn't the one stored for its jti is refused, even when validly signed"""
        other = DeviceAuthenticationToken.objects.create(
            device=self.device,
            device_token=self.device_token,
            connector=self.connector,
            user=self.user,
        )
        other.token, other.expires = agent_auth_issue_token(
            self.device, self.connector, self.user, jti=str(other.identifier)
        )
        other.save()
        raw_token, _ = agent_auth_issue_token(
            self.device, self.connector, create_test_user(), jti=str(other.identifier)
        )
        response = self.client.post(self.token_url, self.data | {"subject_token": raw_token})
        self.assertEqual(response.status_code, 400)
        other.refresh_from_db()
        self.assertFalse(other.exchanged)

    def test_provider_not_federated(self):
        """A provider not federated with the connector is refused"""
        self.connector.jwt_federation_providers.clear()
        response = self.client.post(self.token_url, self.data)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_connector_disabled(self):
        """A disabled connector is refused"""
        self.connector.enabled = False
        self.connector.save()
        response = self.client.post(self.token_url, self.data)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_inactive_user(self):
        """An inactive user is refused"""
        self.user.is_active = False
        self.user.save()
        response = self.client.post(self.token_url, self.data)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_device_policy_denied(self):
        """A user no longer allowed on the device is refused"""
        PolicyBinding.objects.filter(target=self.device).delete()
        response = self.client.post(self.token_url, self.data)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_application_policy_denied(self):
        """A user denied by the application's policies is refused"""
        PolicyBinding.objects.create(
            target=self.app,
            policy=DummyPolicy.objects.create(name=generate_id(), result=False, wait_min=0),
            order=0,
        )
        response = self.client.post(self.token_url, self.data)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_audience_unsupported(self):
        """Another provider can't be targeted"""
        other = OAuth2Provider.objects.create(
            name=generate_id(), authorization_flow=create_test_flow()
        )
        other.jwt_federation_providers.add(self.provider)
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=other)
        response = self.client.post(self.token_url, self.data | {"audience": other.client_id})
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_target")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)

    def test_jti_not_uuid(self):
        """A token whose jti isn't a UUID is refused"""
        raw_token, _ = agent_auth_issue_token(
            self.device, self.connector, self.user, jti=generate_id()
        )
        response = self.client.post(self.token_url, self.data | {"subject_token": raw_token})
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")

    def test_device_token_non_ascii(self):
        """A non-ASCII device token is refused"""
        response = self.client.post(self.token_url, self.data | {"actor_token": "ünicode"})
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.auth_token.refresh_from_db()
        self.assertFalse(self.auth_token.exchanged)
