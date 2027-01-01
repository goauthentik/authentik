"""Tests for OAuth2 Dynamic Client Registration (RFC 7591)"""

import json
from datetime import timedelta
from unittest.mock import patch

from cryptography.hazmat.primitives.serialization import Encoding
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from authentik.blueprints.tests import apply_blueprint
from authentik.common.oauth.constants import SCOPE_AUTHENTIK_DCR
from authentik.core.models import Application
from authentik.core.tests.utils import create_test_cert, create_test_flow, create_test_user
from authentik.crypto.models import CertificateKeyPair
from authentik.enterprise.providers.oauth2.mtls import SOURCE_HEADER
from authentik.lib.config import CONFIG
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
from authentik.providers.oauth2.tests.mtls import (
    as_jwks,
    enterprise_license,
    issue_certificate,
    thumbprint,
    tls_peer_headers,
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

    def _accept_certificate_clients(self):
        """Give the parent what certificate clients inherit: a signing key and a trusted CA."""
        self.provider.signing_key = create_test_cert()
        self.provider.save()
        root = issue_certificate("root", authority=True)[1]
        self.provider.mtls_trusted_cas.add(
            CertificateKeyPair.objects.create(
                name=generate_id(), certificate_data=root.public_bytes(Encoding.PEM).decode()
            )
        )

    def _post(self, body: dict, token: str | None = None, **extra_headers) -> object:
        headers = {"content_type": "application/json"}
        if token:
            headers["HTTP_AUTHORIZATION"] = f"Bearer {token}"
        headers.update(extra_headers)
        return self.client.post(self.register_url, json.dumps(body), **headers)

    def test_bound_management_token_requires_certificate(self):
        """A DCR management token bound to a certificate is only usable with that certificate."""
        _, cert = issue_certificate("dcr-admin")
        token = self._access_token(certificate_thumbprint=thumbprint(cert))
        body = {"redirect_uris": ["https://example.com/callback"]}
        response = self._post(body, token=token.token)
        self.assertEqual(response.status_code, 401)
        self.assertIn('error="invalid_token"', response.headers["WWW-Authenticate"])
        client_headers = {
            f"HTTP_{name.replace('-', '_').upper()}": value
            for name, value in tls_peer_headers(cert).items()
        }
        response = self._post(body, token=token.token, **client_headers)
        self.assertEqual(response.status_code, 201, response.content)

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
        self.assertEqual(body["redirect_uris"], ["https://example.com/callback"])
        self.assertEqual(body["client_name"], "Test Client")
        # Provider created
        self.assertTrue(OAuth2Provider.objects.filter(client_id=body["client_id"]).exists())
        # Application created
        provider = OAuth2Provider.objects.get(client_id=body["client_id"])
        self.assertIsNotNone(provider.application)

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

    def test_mtls_registration_requires_license(self):
        """Certificate authentication and bound tokens are enterprise features."""
        self._accept_certificate_clients()
        token = self._access_token().token
        base = {"redirect_uris": ["https://example.com/callback"]}
        for metadata in (
            {
                "token_endpoint_auth_method": "tls_client_auth",
                "tls_client_auth_san_uri": "spiffe://example/app",
            },
            {"tls_client_certificate_bound_access_tokens": True},
        ):
            with self.subTest(metadata=metadata):
                response = self._post(base | metadata, token)
                self.assertEqual(response.json()["error"], "invalid_client_metadata")
                self.assertIn("Enterprise", response.json()["error_description"])
        self.assertEqual(self._post(base, token).status_code, 201)

    @enterprise_license()
    def test_mtls_registration_without_enterprise(self):
        """Without the enterprise implementation, mutual TLS registrations fail closed."""
        self._accept_certificate_clients()
        token = self._access_token().token
        metadata = {
            "redirect_uris": ["https://example.com/callback"],
            "token_endpoint_auth_method": "tls_client_auth",
            "tls_client_auth_san_uri": "spiffe://example/app",
        }
        with patch("authentik.providers.oauth2.mtls.available", return_value=False):
            response = self._post(metadata, token)
        self.assertEqual(response.json()["error"], "invalid_client_metadata")

    @enterprise_license()
    def test_mtls_registration(self):
        """RFC 8705 §2.1.2 requires exactly one registered subject."""
        self._accept_certificate_clients()
        token = self._access_token().token
        metadata = {
            "redirect_uris": ["https://example.com/callback"],
            "token_endpoint_auth_method": "tls_client_auth",
            "tls_client_certificate_bound_access_tokens": True,
        }
        for subject in [{}, {"tls_client_auth_subject_dn": "CN=a", "tls_client_auth_san_dns": "a"}]:
            response = self._post(metadata | subject, token)
            self.assertEqual(response.json()["error"], "invalid_client_metadata")
        response = self._post(metadata | {"tls_client_auth_san_uri": "spiffe://example/app"}, token)
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("client_secret", response.json())
        self.assertEqual(response.json()["token_endpoint_auth_method"], "tls_client_auth")
        self.assertEqual(response.json()["tls_client_auth_san_uri"], "spiffe://example/app")
        self.assertTrue(response.json()["tls_client_certificate_bound_access_tokens"])
        provider = OAuth2Provider.objects.get(client_id=response.json()["client_id"])
        self.assertEqual(provider.signing_key, self.provider.signing_key)
        self.assertQuerySetEqual(
            provider.mtls_trusted_cas.all(), self.provider.mtls_trusted_cas.all(), ordered=False
        )

    @enterprise_license()
    def test_mtls_registration_requires_parent_setup(self):
        """Without a signing key or trusted CAs on the parent, the client couldn't work."""
        token = self._access_token().token
        metadata = {
            "redirect_uris": ["https://example.com/callback"],
            "token_endpoint_auth_method": "tls_client_auth",
            "tls_client_auth_san_uri": "spiffe://example/app",
        }
        response = self._post(metadata, token)
        self.assertEqual(response.json()["error"], "invalid_client_metadata")
        self.provider.signing_key = create_test_cert()
        self.provider.save()
        response = self._post(metadata, token)
        self.assertEqual(response.json()["error"], "invalid_client_metadata")
        self._accept_certificate_clients()
        self.assertEqual(self._post(metadata, token).status_code, 201)

    @enterprise_license()
    def test_mtls_registration_with_other_keys(self):
        """RFC 7591 clients may register keys for other purposes alongside tls_client_auth."""
        self._accept_certificate_clients()
        token = self._access_token().token
        _, cert = issue_certificate("client")
        metadata = {
            "redirect_uris": ["https://example.com/callback"],
            "token_endpoint_auth_method": "tls_client_auth",
            "tls_client_auth_san_uri": "spiffe://example/app",
            "jwks_uri": "https://client.example.com/jwks",
            "jwks": as_jwks(cert),
        }
        response = self._post(metadata, token)
        self.assertEqual(response.status_code, 201, response.content)
        self.assertNotIn("jwks_uri", response.json())
        provider = OAuth2Provider.objects.get(client_id=response.json()["client_id"])
        self.assertEqual(
            provider.mtls_client_metadata,
            {
                "token_endpoint_auth_method": "tls_client_auth",
                "tls_client_auth_san_uri": "spiffe://example/app",
            },
        )

    @enterprise_license()
    def test_self_signed_registration_requires_header_source(self):
        """Self-signed certificates can't pass authentik's own TLS listener."""
        self._accept_certificate_clients()
        token = self._access_token().token
        _, cert = issue_certificate("client")
        metadata = {
            "redirect_uris": ["https://example.org/cb"],
            "token_endpoint_auth_method": "self_signed_tls_client_auth",
            "jwks": as_jwks(cert),
        }
        response = self._post(metadata, token)
        self.assertEqual(response.json()["error"], "invalid_client_metadata")
        self.assertNotIn("AUTHENTIK_", response.json()["error_description"])

    @enterprise_license()
    @CONFIG.patch("oauth2.mtls_certificate_source", SOURCE_HEADER)
    def test_registration_validates_self_signed_certificate_key(self):
        """RFC 8705 §2.2.2: the first x5c certificate must contain the registered JWK's key."""
        token = self._access_token().token
        _, cert = issue_certificate("client")
        keys = as_jwks(cert)
        metadata = {
            "redirect_uris": ["https://example.org/cb"],
            "token_endpoint_auth_method": "self_signed_tls_client_auth",
            "jwks": keys,
        }
        # Self-signed clients need the signing key, but not trusted CAs.
        self.assertEqual(self._post(metadata, token).json()["error"], "invalid_client_metadata")
        self.provider.signing_key = create_test_cert()
        self.provider.save()
        response = self._post(metadata, token)
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("client_secret", response.json())
        _, other = issue_certificate("client")
        keys["keys"][0]["x5c"] = as_jwks(other)["keys"][0]["x5c"]
        self.assertEqual(self._post(metadata, token).json()["error"], "invalid_client_metadata")
