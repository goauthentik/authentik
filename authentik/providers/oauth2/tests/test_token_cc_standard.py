"""Test token view"""

from base64 import urlsafe_b64encode
from hashlib import sha256
from json import loads

from cryptography.hazmat.primitives.serialization import Encoding
from django.test import RequestFactory
from django.urls import reverse
from jwt import decode

from authentik.blueprints.tests import apply_blueprint
from authentik.common.oauth.constants import (
    GRANT_TYPE_CLIENT_CREDENTIALS,
    GRANT_TYPE_PASSWORD,
    SCOPE_OPENID,
    SCOPE_OPENID_EMAIL,
    SCOPE_OPENID_PROFILE,
    TOKEN_TYPE,
)
from authentik.core.models import Application, Group, Token, TokenIntents, UserTypes
from authentik.core.tests.utils import create_test_admin_user, create_test_cert, create_test_flow
from authentik.policies.models import PolicyBinding
from authentik.providers.oauth2.errors import TokenError
from authentik.providers.oauth2.models import (
    AccessToken,
    GrantType,
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    ScopeMapping,
)
from authentik.providers.oauth2.tests.mtls import tls_peer_headers
from authentik.providers.oauth2.tests.utils import OAuthTestCase


class TestTokenClientCredentialsStandard(OAuthTestCase):
    """Test token (client_credentials) view"""

    @apply_blueprint("system/providers-oauth2.yaml")
    def setUp(self) -> None:
        super().setUp()
        self.factory = RequestFactory()
        self.provider = OAuth2Provider.objects.create(
            name="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://testserver")],
            signing_key=create_test_cert(),
            grant_types=[GrantType.CLIENT_CREDENTIALS, GrantType.PASSWORD],
        )
        self.provider.property_mappings.set(ScopeMapping.objects.all())
        self.app = Application.objects.create(name="test", slug="test", provider=self.provider)
        self.user = create_test_admin_user("sa")
        self.user.type = UserTypes.SERVICE_ACCOUNT
        self.user.save()
        self.token = Token.objects.create(
            identifier="sa-token",
            user=self.user,
            intent=TokenIntents.INTENT_APP_PASSWORD,
            expiring=False,
        )

    def test_certificate_bound_client_credentials(self):
        """A mesh client presents the same leaf certificate at issuance and UserInfo."""
        certificate = create_test_cert()
        headers = tls_peer_headers(certificate.certificate)
        credentials = {
            "client_id": self.provider.client_id,
            "client_secret": self.provider.client_secret,
        }
        grant = {**credentials, "grant_type": GRANT_TYPE_CLIENT_CREDENTIALS, "scope": SCOPE_OPENID}
        endpoint = reverse("authentik_providers_oauth2:token")

        def claims(raw):
            return decode(
                raw,
                self.provider.signing_key.public_key,
                algorithms=[self.provider.jwt_key[1]],
                audience=self.provider.client_id,
            )

        unbound = self.client.post(endpoint, grant, headers=headers)
        self.assertEqual(unbound.status_code, 200)
        self.assertNotIn("cnf", claims(unbound.json()["access_token"]))

        self.provider.tls_client_certificate_bound_access_tokens = True
        self.provider.save()
        invalid_chain = {"X-Authentik-TLS-Peer": "1", "X-Forwarded-Client-Cert": "Cert=invalid"}
        for invalid in [{}, invalid_chain]:
            with self.subTest(headers=invalid):
                self.assertEqual(
                    self.client.post(endpoint, grant, headers=invalid).status_code, 400
                )

        result = self.client.post(endpoint, grant, headers=headers)
        self.assertEqual(result.status_code, 200)
        raw = result.json()["access_token"]
        digest = sha256(certificate.certificate.public_bytes(Encoding.DER)).digest()
        confirmation = {"x5t#S256": urlsafe_b64encode(digest).rstrip(b"=").decode()}
        self.assertEqual(claims(raw)["cnf"], confirmation)
        self.assertNotIn("cnf", claims(result.json()["id_token"]))
        info = self.client.post(
            reverse("authentik_providers_oauth2:token-introspection"), {**credentials, "token": raw}
        )
        self.assertTrue(info.json()["active"])
        self.assertEqual(info.json()["cnf"], confirmation)

        userinfo = reverse("authentik_providers_oauth2:userinfo")
        auth = {"Authorization": f"Bearer {raw}"}
        other = tls_peer_headers(create_test_cert().certificate)
        second = self.client.post(endpoint, grant, headers=other)
        self.assertEqual(second.status_code, 200)
        second_auth = {"Authorization": f"Bearer {second.json()['access_token']}"}
        self.assertEqual(self.client.get(userinfo, headers=second_auth | other).status_code, 200)
        self.assertEqual(self.client.get(userinfo, headers=second_auth | headers).status_code, 401)
        self.assertEqual(self.client.get(userinfo, headers=auth | headers).status_code, 200)
        for invalid in [{}, other]:
            with self.subTest(certificate_present=bool(invalid)):
                response = self.client.get(userinfo, headers=auth | invalid)
                self.assertEqual(response.status_code, 401)
                self.assertIn('error="invalid_token"', response.headers["WWW-Authenticate"])

    def test_wrong_user(self):
        """test invalid username"""
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            {
                "grant_type": GRANT_TYPE_CLIENT_CREDENTIALS,
                "scope": SCOPE_OPENID,
                "client_id": self.provider.client_id,
                "client_secret": self.provider.client_secret + "foo",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(),
            {
                "error": "invalid_grant",
                "error_description": TokenError.errors["invalid_grant"],
                "request_id": response.headers["X-authentik-id"],
            },
        )

    def test_no_provider(self):
        """test no provider"""
        self.app.provider = None
        self.app.save()
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            {
                "grant_type": GRANT_TYPE_CLIENT_CREDENTIALS,
                "scope": SCOPE_OPENID,
                "client_id": self.provider.client_id,
                "client_secret": self.provider.client_secret,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(),
            {
                "error": "invalid_grant",
                "error_description": TokenError.errors["invalid_grant"],
                "request_id": response.headers["X-authentik-id"],
            },
        )

    def test_permission_denied(self):
        """test permission denied"""
        group = Group.objects.create(name="foo")
        PolicyBinding.objects.create(
            group=group,
            target=self.app,
            order=0,
        )
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            {
                "grant_type": GRANT_TYPE_CLIENT_CREDENTIALS,
                "scope": SCOPE_OPENID,
                "client_id": self.provider.client_id,
                "client_secret": self.provider.client_secret,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(),
            {
                "error": "invalid_grant",
                "error_description": TokenError.errors["invalid_grant"],
                "request_id": response.headers["X-authentik-id"],
            },
        )

    def test_incorrect_scopes(self):
        """test scope that isn't configured"""
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            {
                "grant_type": GRANT_TYPE_CLIENT_CREDENTIALS,
                "scope": f"{SCOPE_OPENID} {SCOPE_OPENID_EMAIL} {SCOPE_OPENID_PROFILE} extra_scope",
                "client_id": self.provider.client_id,
                "client_secret": self.provider.client_secret,
            },
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())
        self.assertEqual(body["token_type"], TOKEN_TYPE)
        token = AccessToken.objects.filter(
            provider=self.provider, token=body["access_token"]
        ).first()
        self.assertSetEqual(
            set(token.scope), {SCOPE_OPENID, SCOPE_OPENID_EMAIL, SCOPE_OPENID_PROFILE}
        )
        _, alg = self.provider.jwt_key
        jwt = decode(
            body["access_token"],
            key=self.provider.signing_key.public_key,
            algorithms=[alg],
            audience=self.provider.client_id,
        )
        self.assertEqual(
            jwt["given_name"], "Autogenerated user from application test (client credentials)"
        )
        self.assertEqual(jwt["preferred_username"], "ak-test-client_credentials")
        jwt = decode(
            body["id_token"],
            key=self.provider.signing_key.public_key,
            algorithms=[alg],
            audience=self.provider.client_id,
        )
        self.assertEqual(
            jwt["given_name"], "Autogenerated user from application test (client credentials)"
        )
        self.assertEqual(jwt["preferred_username"], "ak-test-client_credentials")

    def test_successful(self):
        """test successful"""
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            {
                "grant_type": GRANT_TYPE_CLIENT_CREDENTIALS,
                "scope": f"{SCOPE_OPENID} {SCOPE_OPENID_EMAIL} {SCOPE_OPENID_PROFILE}",
                "client_id": self.provider.client_id,
                "client_secret": self.provider.client_secret,
            },
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())
        self.assertEqual(body["token_type"], TOKEN_TYPE)
        _, alg = self.provider.jwt_key
        jwt = decode(
            body["access_token"],
            key=self.provider.signing_key.public_key,
            algorithms=[alg],
            audience=self.provider.client_id,
        )
        self.assertEqual(
            jwt["given_name"], "Autogenerated user from application test (client credentials)"
        )
        self.assertEqual(jwt["preferred_username"], "ak-test-client_credentials")
        jwt = decode(
            body["id_token"],
            key=self.provider.signing_key.public_key,
            algorithms=[alg],
            audience=self.provider.client_id,
        )
        self.assertEqual(
            jwt["given_name"], "Autogenerated user from application test (client credentials)"
        )
        self.assertEqual(jwt["preferred_username"], "ak-test-client_credentials")

    def test_successful_password(self):
        """test successful (password grant)"""
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            {
                "grant_type": GRANT_TYPE_PASSWORD,
                "scope": f"{SCOPE_OPENID} {SCOPE_OPENID_EMAIL} {SCOPE_OPENID_PROFILE}",
                "client_id": self.provider.client_id,
                "client_secret": self.provider.client_secret,
            },
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())
        self.assertEqual(body["token_type"], TOKEN_TYPE)
        _, alg = self.provider.jwt_key
        jwt = decode(
            body["access_token"],
            key=self.provider.signing_key.public_key,
            algorithms=[alg],
            audience=self.provider.client_id,
        )
        self.assertEqual(
            jwt["given_name"], "Autogenerated user from application test (client credentials)"
        )
        self.assertEqual(jwt["preferred_username"], "ak-test-client_credentials")
