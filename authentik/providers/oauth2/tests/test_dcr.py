"""Tests for OAuth2 Dynamic Client Registration (RFC 7591)"""

import json
from datetime import timedelta

from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone

from authentik.blueprints.tests import apply_blueprint
from authentik.common.oauth.constants import SCOPE_AUTHENTIK_DCR
from authentik.core.models import Application
from authentik.core.tests.utils import create_test_cert, create_test_flow, create_test_user
from authentik.lib.generators import generate_id
from authentik.policies.dummy.models import DummyPolicy
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.models import (
    AccessToken,
    ClientType,
    GrantType,
    OAuth2DynamicClientRegistration,
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    ScopeMapping,
)


class TestDynamicClientRegistration(TestCase):
    """RFC 7591 Dynamic Client Registration tests"""

    @apply_blueprint("system/providers-oauth2.yaml")
    def setUp(self):
        self.flow = create_test_flow()
        self.provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=self.flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://testserver")],
        )
        self.app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
            provider=self.provider,
        )
        self.dcr = OAuth2DynamicClientRegistration.objects.create(
            provider=self.provider,
            override_authorization_flow=self.flow,
        )
        self.register_url = reverse(
            "authentik_providers_oauth2:dynamic-client-registration",
            kwargs={"application_slug": self.app.slug},
        )

    def _access_token(self, scope: str = SCOPE_AUTHENTIK_DCR, **kwargs) -> AccessToken:
        return AccessToken.objects.create(
            user=kwargs.pop("user", None) or create_test_user(),
            provider=kwargs.pop("provider", None) or self.provider,
            token=generate_id(),
            auth_time=timezone.now(),
            _scope=scope,
            _id_token=json.dumps({}),
            **kwargs,
        )

    def _post(self, body: dict, token: str | None = None) -> object:
        headers = {"content_type": "application/json"}
        if token:
            headers["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        return self.client.post(self.register_url, json.dumps(body), **headers)

    def test_registration_success(self):
        """Basic registration creates a new OAuth2Provider and Application."""
        token = self._access_token()
        response = self._post(
            {"redirect_uris": ["https://example.com/callback"], "client_name": "Test Client"},
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        self.assertIn("client_id", body)
        self.assertIn("client_secret", body)
        self.assertEqual(body["client_secret_expires_at"], 0)
        self.assertEqual(body["redirect_uris"], ["https://example.com/callback"])
        self.assertEqual(body["client_name"], "Test Client")
        # Server-provisioned metadata is returned (RFC 7591 §3.2.1)
        self.assertEqual(body["grant_types"], [GrantType.AUTHORIZATION_CODE])
        self.assertEqual(body["response_types"], ["code"])
        self.assertEqual(body["token_endpoint_auth_method"], "client_secret_basic")
        self.assertIn("client_id_issued_at", body)
        # Management credentials (RFC 7592) are returned together
        self.assertTrue(body["registration_access_token"])
        self.assertEqual(
            body["registration_client_uri"],
            f"http://testserver{self.register_url}{body['client_id']}/",
        )
        # Provider created
        self.assertTrue(OAuth2Provider.objects.filter(client_id=body["client_id"]).exists())
        # Application created
        provider = OAuth2Provider.objects.get(client_id=body["client_id"])
        self.assertIsNotNone(provider.application)
        self.assertEqual(provider.dcr_parent, self.provider)
        self.assertEqual(provider.registration_access_token, body["registration_access_token"])

    def test_registered_metadata_echoed(self):
        """Registered metadata is stored and returned, unknown metadata is ignored."""
        token = self._access_token()
        response = self._post(
            {
                "redirect_uris": ["https://example.com/callback"],
                "client_name": "Echo",
                "contacts": ["admin@example.com"],
                "logo_uri": "https://example.com/logo.png",
                "response_types": ["code", "code id_token", "not-a-response-type"],
                "token_endpoint_auth_method": "client_secret_post",
                "unknown_metadata": "ignored",
            },
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        self.assertEqual(body["contacts"], ["admin@example.com"])
        self.assertEqual(body["logo_uri"], "https://example.com/logo.png")
        self.assertEqual(body["response_types"], ["code", "code id_token"])
        self.assertEqual(body["token_endpoint_auth_method"], "client_secret_post")
        self.assertNotIn("unknown_metadata", body)

    def test_registered_client_uses_parent_issuer_and_keys(self):
        """Tokens of a registered client carry the issuer the client discovered and are
        signed with the parent provider's key."""
        self.provider.signing_key = create_test_cert()
        self.provider.save()
        token = self._access_token()
        response = self._post({"redirect_uris": ["https://example.com/cb"]}, token=token.token)
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        provider = OAuth2Provider.objects.get(client_id=body["client_id"])
        request = RequestFactory().get("/")
        self.assertEqual(provider.get_issuer(request), self.provider.get_issuer(request))
        self.assertEqual(provider.jwt_key, self.provider.jwt_key)
        # The JWKS of the registered client's application serves the parent's key
        jwks = self.client.get(
            reverse(
                "authentik_providers_oauth2:jwks",
                kwargs={"application_slug": provider.application.slug},
            )
        )
        self.assertEqual(
            jwks.json()["keys"][0]["kid"],
            self.provider.signing_key.kid,
        )

    def _register(self) -> dict:
        """Register a client and return the client information response"""
        token = self._access_token()
        response = self._post(
            {"redirect_uris": ["https://example.com/callback"], "client_name": "Managed"},
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        return json.loads(response.content)

    def test_client_configuration_read(self):
        """GET on the client configuration endpoint returns the client information."""
        client = self._register()
        response = self.client.get(
            client["registration_client_uri"],
            HTTP_AUTHORIZATION=f"Bearer {client['registration_access_token']}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["client_id"], client["client_id"])
        self.assertEqual(response.json()["client_secret"], client["client_secret"])

    def test_client_configuration_requires_token(self):
        """The client configuration endpoint rejects missing, wrong and foreign tokens."""
        client = self._register()
        other = self._register()
        for token in [None, "wrong", other["registration_access_token"]]:
            headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"} if token else {}
            response = self.client.get(client["registration_client_uri"], **headers)
            self.assertEqual(response.status_code, 401, token)
            self.assertEqual(response["WWW-Authenticate"], 'Bearer error="invalid_token"')
        # Unknown client
        response = self.client.get(
            f"{self.register_url}does-not-exist/",
            HTTP_AUTHORIZATION=f"Bearer {client['registration_access_token']}",
        )
        self.assertEqual(response.status_code, 401)

    def test_client_configuration_update(self):
        """PUT replaces the client metadata (RFC 7592 §2.2)."""
        client = self._register()
        headers = {"HTTP_AUTHORIZATION": f"Bearer {client['registration_access_token']}"}
        update = {
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "client_name": "Renamed",
            "redirect_uris": ["https://example.com/other"],
            "grant_types": [GrantType.AUTHORIZATION_CODE, GrantType.REFRESH_TOKEN],
        }
        response = self.client.put(
            client["registration_client_uri"],
            json.dumps(update),
            content_type="application/json",
            **headers,
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["client_name"], "Renamed")
        self.assertEqual(body["redirect_uris"], ["https://example.com/other"])
        self.assertEqual(body["client_id_issued_at"], client["client_id_issued_at"])
        provider = OAuth2Provider.objects.get(client_id=client["client_id"])
        self.assertEqual(provider.name, "Renamed")
        self.assertEqual(provider.application.name, "Renamed")
        self.assertEqual(provider.grant_types, update["grant_types"])
        # Server-provisioned fields, a foreign client_id and a wrong secret are rejected
        for bad in [
            {**update, "client_id": "other"},
            {**update, "client_secret": "wrong"},
            {**update, "registration_access_token": "x"},
            {**update, "client_id_issued_at": 1},
        ]:
            response = self.client.put(
                client["registration_client_uri"],
                json.dumps(bad),
                content_type="application/json",
                **headers,
            )
            self.assertEqual(response.status_code, 400, bad)
            self.assertEqual(response.json()["error"], "invalid_client_metadata")

    def test_client_configuration_delete(self):
        """DELETE deprovisions the client and its application (RFC 7592 §2.3)."""
        client = self._register()
        headers = {"HTTP_AUTHORIZATION": f"Bearer {client['registration_access_token']}"}
        response = self.client.delete(client["registration_client_uri"], **headers)
        self.assertEqual(response.status_code, 204)
        self.assertFalse(OAuth2Provider.objects.filter(client_id=client["client_id"]).exists())
        self.assertFalse(Application.objects.filter(name="Managed").exists())
        # The registration access token is invalidated with the client
        response = self.client.get(client["registration_client_uri"], **headers)
        self.assertEqual(response.status_code, 401)
        # Unsupported methods on the endpoint
        other = self._register()
        response = self.client.post(
            other["registration_client_uri"],
            HTTP_AUTHORIZATION=f"Bearer {other['registration_access_token']}",
        )
        self.assertEqual(response.status_code, 405)

    def test_requires_redirect_uris(self):
        """redirect_uris is required."""
        token = self._access_token()
        response = self._post({"client_name": "No URIs"}, token=token.token)
        self.assertEqual(response.status_code, 400)
        body = json.loads(response.content)
        self.assertEqual(body["error"], "invalid_redirect_uri")

    def test_invalid_json(self):
        """Non-JSON body is rejected."""
        token = self._access_token()
        response = self.client.post(
            self.register_url,
            "not-json",
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {token.token}",
        )
        self.assertEqual(response.status_code, 400)
        body = json.loads(response.content)
        self.assertEqual(body["error"], "invalid_client_metadata")

    def test_requires_access_token(self):
        """Requests without a bearer token are rejected."""
        response = self._post({"redirect_uris": ["https://example.com/cb"]})
        self.assertEqual(response.status_code, 401)
        body = json.loads(response.content)
        self.assertEqual(body["error"], "invalid_token")

    def test_access_token_missing_scope_rejected(self):
        """An access token without the DCR scope is rejected."""
        token = self._access_token(scope="")
        response = self._post(
            {"redirect_uris": ["https://example.com/cb"]},
            token=token.token,
        )
        self.assertEqual(response.status_code, 401)
        body = json.loads(response.content)
        self.assertEqual(body["error"], "invalid_token")

    def test_valid_access_token(self):
        """A valid access token with the DCR scope grants registration."""
        token = self._access_token()
        response = self._post(
            {"redirect_uris": ["https://example.com/cb"]},
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)

    def test_expired_access_token_rejected(self):
        """An expired access token cannot be used to register clients."""
        token = self._access_token(expires=timezone.now() - timedelta(hours=1))
        response = self._post(
            {"redirect_uris": ["https://example.com/cb"]},
            token=token.token,
        )
        self.assertEqual(response.status_code, 401)

    def test_grant_type_restriction(self):
        """Grant types not in allowed_grant_types are filtered out."""
        self.dcr.allowed_grant_types = [GrantType.AUTHORIZATION_CODE]
        self.dcr.save()
        token = self._access_token()
        response = self._post(
            {
                "redirect_uris": ["https://example.com/cb"],
                "grant_types": [GrantType.AUTHORIZATION_CODE, GrantType.CLIENT_CREDENTIALS],
            },
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        self.assertNotIn(GrantType.CLIENT_CREDENTIALS, body["grant_types"])
        self.assertIn(GrantType.AUTHORIZATION_CODE, body["grant_types"])

    def test_public_client_no_secret(self):
        """Public client (auth_method=none) does not receive a client_secret."""
        token = self._access_token()
        response = self._post(
            {
                "redirect_uris": ["https://example.com/cb"],
                "token_endpoint_auth_method": "none",
            },
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        self.assertNotIn("client_secret", body)
        provider = OAuth2Provider.objects.get(client_id=body["client_id"])
        self.assertEqual(provider.client_type, ClientType.PUBLIC)

    def test_policy_access_denied(self):
        """A failing policy binding on the application rejects registration with 403."""
        policy = DummyPolicy.objects.create(name=generate_id(), result=False)
        PolicyBinding.objects.create(target=self.app, policy=policy, order=0)
        token = self._access_token()
        response = self._post(
            {"redirect_uris": ["https://example.com/cb"]},
            token=token.token,
        )
        self.assertEqual(response.status_code, 403)
        body = json.loads(response.content)
        self.assertEqual(body["error"], "access_denied")

    def test_override_authorization_flow_applied(self):
        """override_authorization_flow is applied to the registered provider."""
        override_flow = create_test_flow()
        self.dcr.override_authorization_flow = override_flow
        self.dcr.save()
        token = self._access_token()
        response = self._post(
            {"redirect_uris": ["https://example.com/cb"]},
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        provider = OAuth2Provider.objects.get(client_id=body["client_id"])
        self.assertEqual(provider.authorization_flow, override_flow)

    def test_default_application_group_applied(self):
        """default_application_group is applied to the created application."""
        group = generate_id()
        self.dcr.default_application_group = group
        self.dcr.save()
        token = self._access_token()
        response = self._post(
            {"redirect_uris": ["https://example.com/cb"]},
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        provider = OAuth2Provider.objects.get(client_id=body["client_id"])
        self.assertEqual(provider.application.group, group)

    def test_all_grant_types_allowed_when_unrestricted(self):
        """With an empty allowed_grant_types, all requested grant types are kept."""
        token = self._access_token()
        response = self._post(
            {
                "redirect_uris": ["https://example.com/cb"],
                "grant_types": [GrantType.AUTHORIZATION_CODE, GrantType.CLIENT_CREDENTIALS],
            },
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        self.assertIn(GrantType.AUTHORIZATION_CODE, body["grant_types"])
        self.assertIn(GrantType.CLIENT_CREDENTIALS, body["grant_types"])

    def test_override_property_mappings_applied(self):
        """override_property_mappings are applied to the registered provider."""
        mapping = ScopeMapping.objects.create(
            name=generate_id(), scope_name=generate_id(), expression="return {}"
        )
        self.dcr.override_property_mappings.set([mapping])
        token = self._access_token()
        response = self._post(
            {"redirect_uris": ["https://example.com/cb"]},
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        provider = OAuth2Provider.objects.get(client_id=body["client_id"])
        self.assertTrue(provider.property_mappings.filter(pk=mapping.pk).exists())

    def test_policy_bindings_copied_from_dcr(self):
        """Policy bindings on the DCR config are copied onto the new application."""
        policy = DummyPolicy.objects.create(name=generate_id(), result=True)
        source_binding = PolicyBinding.objects.create(target=self.dcr, policy=policy, order=0)
        token = self._access_token()
        response = self._post(
            {"redirect_uris": ["https://example.com/cb"]},
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        provider = OAuth2Provider.objects.get(client_id=body["client_id"])
        copied = PolicyBinding.objects.filter(target=provider.application, policy=policy)
        self.assertEqual(copied.count(), 1)
        # The copy has its own primary key, not the source binding's.
        self.assertNotEqual(copied.first().pk, source_binding.pk)

    def test_policy_bindings_copied_from_application(self):
        """When the DCR config has no bindings, the base application's bindings are copied."""
        policy = DummyPolicy.objects.create(name=generate_id(), result=True)
        PolicyBinding.objects.create(target=self.app, policy=policy, order=0)
        token = self._access_token()
        response = self._post(
            {"redirect_uris": ["https://example.com/cb"]},
            token=token.token,
        )
        self.assertEqual(response.status_code, 201)
        body = json.loads(response.content)
        provider = OAuth2Provider.objects.get(client_id=body["client_id"])
        self.assertTrue(
            PolicyBinding.objects.filter(target=provider.application, policy=policy).exists()
        )

    def test_registration_endpoint_in_openid_config(self):
        """registration_endpoint is advertised in .well-known/openid-configuration."""
        response = self.client.get(
            reverse(
                "authentik_providers_oauth2:provider-info",
                kwargs={"application_slug": self.app.slug},
            )
        )
        self.assertEqual(response.status_code, 200)
        config = json.loads(response.content)
        self.assertIn("registration_endpoint", config)
        self.assertIn("/register/", config["registration_endpoint"])

    def test_no_registration_endpoint_when_dcr_disabled(self):
        """registration_endpoint is absent when DCR is not configured."""
        # Create a separate provider/app without DCR
        provider2 = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=self.flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://testserver")],
        )
        app2 = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
            provider=provider2,
        )
        response = self.client.get(
            reverse(
                "authentik_providers_oauth2:provider-info",
                kwargs={"application_slug": app2.slug},
            )
        )
        self.assertEqual(response.status_code, 200)
        config = json.loads(response.content)
        self.assertNotIn("registration_endpoint", config)

    def test_register_endpoint_404_without_dcr(self):
        """Registration endpoint returns 404 when DCR is not configured on that provider."""
        provider2 = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=self.flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://testserver")],
        )
        app2_slug = generate_id().lower()
        app2 = Application.objects.create(
            name=generate_id(),
            slug=app2_slug,
            provider=provider2,
        )
        response = self.client.post(
            reverse(
                "authentik_providers_oauth2:dynamic-client-registration",
                kwargs={"application_slug": app2.slug},
            ),
            json.dumps({"redirect_uris": ["https://x.com/cb"]}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 404)
