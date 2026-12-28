"""Test token view"""

from base64 import b64encode
from datetime import timedelta
from json import dumps, loads
from urllib.parse import quote

from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone
from django.utils.timezone import now
from freezegun import freeze_time
from jwt import decode, get_unverified_header

from authentik.blueprints.tests import apply_blueprint
from authentik.common.oauth.constants import (
    GRANT_TYPE_AUTHORIZATION_CODE,
    GRANT_TYPE_REFRESH_TOKEN,
    TOKEN_TYPE,
)
from authentik.core.models import Application, User
from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.errors import TokenError
from authentik.providers.oauth2.models import (
    AccessToken,
    AuthorizationCode,
    GrantType,
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    RefreshToken,
    ScopeMapping,
    hash_refresh_token,
)
from authentik.providers.oauth2.tests.utils import OAuthTestCase
from authentik.providers.oauth2.token.router import parse_token_request
from authentik.providers.oauth2.utils import extract_client_auth


class TestToken(OAuthTestCase):
    """Test token view"""

    def setUp(self) -> None:
        super().setUp()
        self.factory = RequestFactory()
        self.app = Application.objects.create(name=generate_id(), slug="test")

    def test_invalid_grant_type(self):
        """test request param"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://TestServer")],
            signing_key=self.keypair,
        )
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        code = AuthorizationCode.objects.create(
            code="foobar", provider=provider, user=user, auth_time=timezone.now()
        )
        request = self.factory.post(
            "/",
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": code.code,
                "redirect_uri": "http://TestServer",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        with self.assertRaises(TokenError) as cm:
            parse_token_request(request, provider, provider.client_id, provider.client_secret)
        self.assertEqual(cm.exception.cause, "grant_type_not_configured")

    def test_request_auth_code(self):
        """test request param"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://TestServer")],
            signing_key=self.keypair,
        )
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        code = AuthorizationCode.objects.create(
            code="foobar", provider=provider, user=user, auth_time=timezone.now()
        )
        request = self.factory.post(
            "/",
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": code.code,
                "redirect_uri": "http://TestServer",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        params = parse_token_request(request, provider, provider.client_id, provider.client_secret)
        self.assertEqual(params.provider, provider)
        with self.assertRaises(TokenError):
            parse_token_request(request, provider, provider.client_id, generate_id())

    def test_request_auth_code_invalid(self):
        """test request param"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.REFRESH_TOKEN],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://testserver")],
            signing_key=self.keypair,
        )
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        request = self.factory.post(
            "/",
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": "foo",
                "redirect_uri": "http://testserver",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        with self.assertRaises(TokenError):
            parse_token_request(request, provider, provider.client_id, provider.client_secret)

    def test_redirect_uri_regex(self):
        """test valid redirect URI (regex)"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.REGEX, ".+")],
            signing_key=self.keypair,
        )
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        code = AuthorizationCode.objects.create(
            code="foobar", provider=provider, user=user, auth_time=timezone.now()
        )
        request = self.factory.post(
            "/",
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": code.code,
                "redirect_uri": "http://foo.bar.baz",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        params = parse_token_request(request, provider, provider.client_id, provider.client_secret)
        self.assertEqual(params.provider, provider)

    def test_invalid_redirect_uri_regex(self):
        """test invalid redirect URI (regex not matching)"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.REGEX, "http://local.invalid?")],
            signing_key=self.keypair,
        )
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        request = self.factory.post(
            "/",
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": "foo",
                "redirect_uri": "http://localhost",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        with self.assertRaises(TokenError) as cm:
            parse_token_request(request, provider, provider.client_id, provider.client_secret)
        self.assertEqual(cm.exception.error, "invalid_client")
        events = Event.objects.filter(action=EventAction.CONFIGURATION_ERROR)
        self.assertTrue(events.exists())
        self.assertEqual(events.first().context["message"], "Invalid redirect URI used by provider")

    def test_redirect_uri_invalid_regex(self):
        """test invalid redirect URI (invalid regex)"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            # Invalid patterns are rejected by the API serializer, so they can only be
            # configured through the ORM or a blueprint
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.REGEX, "+")],
            signing_key=self.keypair,
        )
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        request = self.factory.post(
            "/",
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": "foo",
                "redirect_uri": "http://localhost",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        with self.assertRaises(TokenError) as cm:
            parse_token_request(request, provider, provider.client_id, provider.client_secret)
        self.assertEqual(cm.exception.error, "invalid_client")
        # The unparsable pattern is reported on its own, and the request then falls through
        # to the regular no-match handling, so both events are emitted
        messages = [
            event.context["message"]
            for event in Event.objects.filter(action=EventAction.CONFIGURATION_ERROR)
        ]
        self.assertIn("Invalid redirect_uri configured", messages)
        self.assertIn("Invalid redirect URI used by provider", messages)

    def test_client_secret_non_ascii(self):
        """test non-ascii client_secret"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://testserver")],
            signing_key=self.keypair,
            client_secret="à",
        )
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        request = self.factory.post(
            "/",
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": "foo",
                "redirect_uri": "http://testserver",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        with self.assertRaises(TokenError) as cm:
            parse_token_request(request, provider, provider.client_id, provider.client_secret)
        self.assertEqual(cm.exception.error, "invalid_client")
        self.assertEqual(cm.exception.cause, "invalid_secret")

    def test_request_refresh_token(self):
        """test request param"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.REFRESH_TOKEN],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
        )
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        token = RefreshToken.objects.create(
            provider=provider,
            user=user,
            token=generate_id(),
            auth_time=timezone.now(),
        )
        request = self.factory.post(
            "/",
            data={
                "grant_type": GRANT_TYPE_REFRESH_TOKEN,
                "refresh_token": token.token,
                "redirect_uri": "http://local.invalid",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        params = parse_token_request(request, provider, provider.client_id, provider.client_secret)
        self.assertEqual(params.provider, provider)

    def test_extract_client_auth_basic_auth_percent_decodes(self):
        """test percent-decoding of client credentials in Basic auth"""
        header = b64encode(
            f"{quote('client/id', safe='')}:{quote('secret+/==', safe='')}".encode()
        ).decode()
        request = self.factory.post("/", HTTP_AUTHORIZATION=f"Basic {header}")
        self.assertEqual(extract_client_auth(request), ("client/id", "secret+/=="))

    def test_extract_client_auth_basic_auth_preserves_raw_plus(self):
        """test compatibility with clients that still send raw plus characters"""
        header = b64encode(b"client:secret+plus").decode()
        request = self.factory.post("/", HTTP_AUTHORIZATION=f"Basic {header}")
        self.assertEqual(extract_client_auth(request), ("client", "secret+plus"))

    def test_auth_code_view(self):
        """test request param"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
        )
        # Needs to be assigned to an application for iss to be set
        self.app.provider = provider
        self.app.save()
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        code = AuthorizationCode.objects.create(
            code="foobar", provider=provider, user=user, auth_time=timezone.now()
        )
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": code.code,
                "redirect_uri": "http://local.invalid",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        access = AccessToken.objects.filter(user=user, provider=provider).first()
        self.assertJSONEqual(
            response.content.decode(),
            {
                "access_token": access.token,
                "token_type": TOKEN_TYPE,
                "expires_in": 3600,
                "id_token": provider.encode(
                    access.id_token.to_dict(),
                ),
                "scope": "",
            },
        )
        self.validate_jwt(access, provider)
        # No refresh token was issued, so the access token has no family
        self.assertIsNone(access.family)

    def _auth_code_tokens(self, **provider_kwargs) -> tuple[OAuth2Provider, AccessToken, str]:
        """Redeem an authorization code with a nonce, returning the access and ID token"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
            **provider_kwargs,
        )
        # Needs to be assigned to an application for iss to be set
        self.app.provider = provider
        self.app.save()
        code = AuthorizationCode.objects.create(
            code=generate_id(),
            provider=provider,
            user=create_test_admin_user(),
            auth_time=timezone.now(),
            nonce="foo",
        )
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": code.code,
                "redirect_uri": "http://local.invalid",
                "client_id": provider.client_id,
                "client_secret": provider.client_secret,
            },
        )
        self.assertEqual(response.status_code, 200)
        access = AccessToken.objects.get(provider=provider)
        return provider, access, response.json()["id_token"]

    def test_access_token_format_default(self):
        """Access tokens keep their format unless RFC 9068 is enabled"""
        provider, access, _ = self._auth_code_tokens()
        self.assertEqual(get_unverified_header(access.token)["typ"], "JWT")
        jwt = self.validate_jwt(access, provider)
        self.assertNotIn("client_id", jwt)
        self.assertEqual(jwt["nonce"], "foo")

    def test_access_token_format_rfc9068(self):
        """RFC 9068 access tokens are distinguishable from ID tokens, which don't change"""
        provider, access, id_token = self._auth_code_tokens(rfc9068_access_tokens=True)
        self.assertEqual(get_unverified_header(access.token)["typ"], "at+jwt")
        jwt = self.validate_jwt(access, provider)
        # Required by RFC 9068 section 2.2
        for claim in ("iss", "exp", "aud", "sub", "client_id", "iat", "jti"):
            self.assertIn(claim, jwt)
        self.assertEqual(jwt["client_id"], provider.client_id)
        self.assertEqual(jwt["azp"], provider.client_id)
        self.assertNotIn("nonce", jwt)

        self.assertEqual(get_unverified_header(id_token)["typ"], "JWT")
        id_claims = decode(id_token, options={"verify_signature": False})
        self.assertNotIn("client_id", id_claims)
        self.assertEqual(id_claims["nonce"], "foo")

    def test_access_token_format_rfc9068_encrypted(self):
        """The type is set on the signed token nested in an encrypted access token"""
        provider, access, _ = self._auth_code_tokens(
            rfc9068_access_tokens=True, encryption_key=self.keypair
        )
        # Replaces the token with the decrypted one
        self.validate_jwe(access, provider)
        self.assertEqual(get_unverified_header(access.token)["typ"], "at+jwt")

    def test_auth_code_enc(self):
        """test request param"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
            encryption_key=self.keypair,
        )
        # Needs to be assigned to an application for iss to be set
        self.app.provider = provider
        self.app.save()
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        code = AuthorizationCode.objects.create(
            code="foobar", provider=provider, user=user, auth_time=timezone.now()
        )
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": code.code,
                "redirect_uri": "http://local.invalid",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        self.assertEqual(response.status_code, 200)
        access = AccessToken.objects.filter(user=user, provider=provider).first()
        self.validate_jwe(access, provider)

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_refresh_token_inactive_user(self):
        """A refresh token of an inactive user is rejected. Its tokens are deleted when the user
        is deactivated, but a refresh racing with that can issue tokens the deletion doesn't
        see"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.REFRESH_TOKEN],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-offline_access",
                ]
            )
        )
        self.app.provider = provider
        self.app.save()
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        token = RefreshToken.objects.create(
            provider=provider,
            user=user,
            token=generate_id(),
            _id_token=dumps({}),
            auth_time=timezone.now(),
            _scope="offline_access",
        )
        # Deactivated without deleting its tokens, like a deactivation which didn't see a token
        # issued concurrently
        User.objects.filter(pk=user.pk).update(is_active=False)
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_REFRESH_TOKEN,
                "refresh_token": token.token,
                "redirect_uri": "http://local.invalid",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.assertFalse(AccessToken.objects.filter(user=user).exists())
        token.refresh_from_db()
        self.assertFalse(token.revoked)

    def test_refresh_token_view(self):
        """test request param"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.REFRESH_TOKEN],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-email",
                    "goauthentik.io/providers/oauth2/scope-profile",
                    "goauthentik.io/providers/oauth2/scope-offline_access",
                ]
            )
        )
        # Needs to be assigned to an application for iss to be set
        self.app.provider = provider
        self.app.save()
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        token = RefreshToken.objects.create(
            provider=provider,
            user=user,
            token=generate_id(),
            _id_token=dumps({}),
            auth_time=timezone.now(),
            _scope="offline_access",
        )
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_REFRESH_TOKEN,
                "refresh_token": token.token,
                "redirect_uri": "http://local.invalid",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
            HTTP_ORIGIN="http://local.invalid",
        )
        self.assertEqual(response["Access-Control-Allow-Credentials"], "true")
        self.assertEqual(response["Access-Control-Allow-Origin"], "http://local.invalid")
        access = AccessToken.objects.filter(user=user, provider=provider).first()
        refresh = RefreshToken.objects.filter(user=user, provider=provider, revoked=False).first()
        refresh_token = loads(response.content.decode())["refresh_token"]
        self.assertEqual(refresh.token_hash, hash_refresh_token(refresh_token))
        self.assertJSONEqual(
            response.content.decode(),
            {
                "access_token": access.token,
                "refresh_token": refresh_token,
                "token_type": TOKEN_TYPE,
                "expires_in": 3600,
                "id_token": provider.encode(
                    access.id_token.to_dict(),
                ),
                "scope": "offline_access",
            },
        )
        self.validate_jwt(access, provider)

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_refresh_token_view_invalid_origin(self):
        """test request param"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.REFRESH_TOKEN],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-email",
                    "goauthentik.io/providers/oauth2/scope-profile",
                    "goauthentik.io/providers/oauth2/scope-offline_access",
                ]
            )
        )
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        token = RefreshToken.objects.create(
            provider=provider,
            user=user,
            token=generate_id(),
            _id_token=dumps({}),
            auth_time=timezone.now(),
            _scope="offline_access",
        )
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_REFRESH_TOKEN,
                "refresh_token": token.token,
                "redirect_uri": "http://local.invalid",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
            HTTP_ORIGIN="http://another.invalid",
        )
        access = AccessToken.objects.filter(user=user, provider=provider).first()
        refresh = RefreshToken.objects.filter(user=user, provider=provider, revoked=False).first()
        refresh_token = loads(response.content.decode())["refresh_token"]
        self.assertEqual(refresh.token_hash, hash_refresh_token(refresh_token))
        self.assertNotIn("Access-Control-Allow-Credentials", response)
        self.assertNotIn("Access-Control-Allow-Origin", response)
        self.assertJSONEqual(
            response.content.decode(),
            {
                "access_token": access.token,
                "refresh_token": refresh_token,
                "token_type": TOKEN_TYPE,
                "expires_in": 3600,
                "id_token": provider.encode(
                    access.id_token.to_dict(),
                ),
                "scope": "offline_access",
            },
        )

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_refresh_token_view_threshold(self):
        """refresh token threshold

        threshold set to 1 hour, refresh token expires in 2 hours.
        First request should not return a new refresh token, second request
        has a fake time 1 hours in the future which should return a new access token"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.REFRESH_TOKEN],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
            refresh_token_threshold="hours=1",  # nosec
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-email",
                    "goauthentik.io/providers/oauth2/scope-profile",
                    "goauthentik.io/providers/oauth2/scope-offline_access",
                ]
            )
        )
        # Needs to be assigned to an application for iss to be set
        self.app.provider = provider
        self.app.save()
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        token = RefreshToken.objects.create(
            provider=provider,
            user=user,
            token=generate_id(),
            _id_token=dumps({}),
            auth_time=timezone.now(),
            _scope="offline_access",
            expires=now() + timedelta(hours=2),
        )
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_REFRESH_TOKEN,
                "refresh_token": token.token,
                "redirect_uri": "http://local.invalid",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
            HTTP_ORIGIN="http://local.invalid",
        )
        access = AccessToken.objects.filter(user=user, provider=provider).first()
        self.assertJSONEqual(
            response.content.decode(),
            {
                "access_token": access.token,
                "token_type": TOKEN_TYPE,
                "expires_in": 3600,
                "id_token": provider.encode(
                    access.id_token.to_dict(),
                ),
                "scope": "offline_access",
            },
        )
        self.validate_jwt(access, provider)

        with freeze_time(now() + timedelta(hours=1, minutes=10)):
            response = self.client.post(
                reverse("authentik_providers_oauth2:token"),
                data={
                    "grant_type": GRANT_TYPE_REFRESH_TOKEN,
                    "refresh_token": token.token,
                    "redirect_uri": "http://local.invalid",
                },
                HTTP_AUTHORIZATION=f"Basic {header}",
                HTTP_ORIGIN="http://local.invalid",
            )
            access = AccessToken.objects.filter(user=user, provider=provider).first()
            refresh = RefreshToken.objects.filter(user=user, provider=provider, revoked=False).get()
            refresh_token = loads(response.content.decode())["refresh_token"]
            self.assertEqual(refresh.token_hash, hash_refresh_token(refresh_token))
            self.assertJSONEqual(
                response.content.decode(),
                {
                    "access_token": access.token,
                    "token_type": TOKEN_TYPE,
                    "expires_in": 3600,
                    "id_token": provider.encode(
                        access.id_token.to_dict(),
                    ),
                    "scope": "offline_access",
                    "refresh_token": refresh_token,
                },
            )
            self.validate_jwt(access, provider)

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_scope_claim_override_via_property_mapping(self):
        """Test that property mappings can override the scope claim in access tokens.

        See: https://github.com/goauthentik/authentik/issues/19224
        """
        # Create a custom scope mapping that returns a custom scope claim
        custom_scope_mapping = ScopeMapping.objects.create(
            name="custom-scope-override",
            scope_name="custom",
            expression='return {"scope": "custom-scope-value additional-scope"}',
        )

        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
            include_claims_in_id_token=True,
        )
        provider.property_mappings.add(custom_scope_mapping)

        # Needs to be assigned to an application for iss to be set
        self.app.provider = provider
        self.app.save()

        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        user = create_test_admin_user()
        code = AuthorizationCode.objects.create(
            code="foobar",
            provider=provider,
            user=user,
            auth_time=timezone.now(),
            _scope="openid custom",  # Request the custom scope
        )

        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": code.code,
                "redirect_uri": "http://local.invalid",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        self.assertEqual(response.status_code, 200)

        access = AccessToken.objects.filter(user=user, provider=provider).first()
        jwt_data = self.validate_jwt(access, provider)

        # The scope should be the custom value from the property mapping,
        # not the default "openid custom"
        self.assertEqual(jwt_data["scope"], "custom-scope-value additional-scope")
