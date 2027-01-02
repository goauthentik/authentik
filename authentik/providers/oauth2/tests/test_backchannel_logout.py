"""Test OAuth2 Back-Channel Logout implementation"""

import json
from base64 import b64encode
from dataclasses import asdict
from datetime import timedelta
from unittest.mock import Mock, patch

import jwt
from django.test import RequestFactory
from django.urls import reverse
from django.utils import timezone
from dramatiq.results.errors import ResultFailure
from requests import Response
from requests.exceptions import HTTPError, Timeout

from authentik.common.oauth.constants import GRANT_TYPE_AUTHORIZATION_CODE
from authentik.core.models import Application, AuthenticatedSession, Session
from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.id_token import IDToken, hash_session_key
from authentik.providers.oauth2.models import (
    AccessToken,
    AuthorizationCode,
    GrantType,
    OAuth2LogoutMethod,
    OAuth2Provider,
    OAuth2SessionLogin,
    RedirectURI,
    RedirectURIMatchingMode,
    ScopeMapping,
)
from authentik.providers.oauth2.tasks import send_backchannel_logout_request
from authentik.providers.oauth2.tests.utils import OAuthTestCase
from authentik.providers.oauth2.utils import create_logout_token


class TestBackChannelLogout(OAuthTestCase):
    """Test Back-Channel Logout functionality"""

    def setUp(self) -> None:
        super().setUp()
        self.factory = RequestFactory()
        self.user = create_test_admin_user()
        self.app = Application.objects.create(name=generate_id(), slug="test-app")
        self.provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[
                RedirectURI(RedirectURIMatchingMode.STRICT, "http://testserver/callback"),
            ],
            signing_key=self.keypair,
        )
        self.app.provider = self.provider
        self.app.save()

    def _create_logout_token(
        self,
        provider: OAuth2Provider | None = None,
        session_id: str | None = None,
        sub: str | None = None,
    ):
        """Create a logout token with the given parameters"""
        provider = provider or self.provider

        # Create a token with the same issuer that the view will expect
        # Use the same request object that will be used in the test
        request = self.factory.post("/backchannel_logout")

        return create_logout_token(
            iss=provider.get_issuer(request),
            provider=provider,
            session_key=session_id,
            sub=sub,
        )

    def _decode_token(self, token, provider=None):
        """Helper to decode and validate a JWT token"""
        decoded = self._decode_token_complete(token, provider)
        return decoded["payload"]

    def _decode_token_complete(self, token, provider=None):
        """Helper to decode and validate a JWT token into a header, and payload dict"""
        provider = provider or self.provider
        key, alg = provider.jwt_key
        if alg != "HS256":
            key = provider.signing_key.public_key
        return jwt.decode_complete(
            token, key, algorithms=[alg], options={"verify_exp": False, "verify_aud": False}
        )

    def test_create_logout_token_variants(self):
        """Test creating logout tokens with different combinations of parameters"""
        # Test case 1: With session_id only
        session_id = "test-session-123"
        token1 = self._create_logout_token(session_id=session_id)
        decoded1 = self._decode_token(token1)

        self.assertIn("iss", decoded1)
        self.assertEqual(decoded1["aud"], self.provider.client_id)
        self.assertIn("iat", decoded1)
        self.assertIn("jti", decoded1)
        self.assertEqual(decoded1["sid"], hash_session_key(session_id))
        self.assertIn("events", decoded1)
        self.assertIn("http://schemas.openid.net/event/backchannel-logout", decoded1["events"])
        self.assertNotIn("sub", decoded1)

        # Test case 2: With sub only
        sub = "user-123"
        token2 = self._create_logout_token(sub=sub)
        decoded2 = self._decode_token(token2)

        self.assertEqual(decoded2["sub"], sub)
        self.assertIn("events", decoded2)
        self.assertIn("http://schemas.openid.net/event/backchannel-logout", decoded2["events"])
        self.assertNotIn("sid", decoded2)

        # Test case 3: With both session_id and sub
        token3 = self._create_logout_token(session_id=session_id, sub=sub)
        decoded3 = self._decode_token(token3)

        self.assertEqual(decoded3["sid"], hash_session_key(session_id))
        self.assertEqual(decoded3["sub"], sub)
        self.assertIn("events", decoded3)

    def test_create_logout_token_header_type(self):
        """Test creating logout tokens and checking if the token header type is correct"""
        session_id = "test-session-123"
        token1 = self._create_logout_token(session_id=session_id)

        decoded = self._decode_token_complete(token1)

        self.assertIsNotNone(decoded["header"])
        self.assertEqual(decoded["header"]["typ"], "logout+jwt")

    @patch("authentik.providers.oauth2.tasks.get_http_session")
    def test_send_backchannel_logout_request_scenarios(self, mock_get_session):
        """Test various scenarios for backchannel logout request task"""
        # Setup provider with backchannel logout URI

        self.provider.logout_uri = "http://testserver/backchannel_logout"
        self.provider.logout_method = OAuth2LogoutMethod.BACKCHANNEL
        self.provider.save()

        # Setup mock session and response
        mock_session = Mock()
        mock_get_session.return_value = mock_session
        mock_response = Mock(spec=Response)
        mock_response.status_code = 200
        mock_response.raise_for_status.return_value = None  # No exception for successful request
        mock_session.post.return_value = mock_response

        result = send_backchannel_logout_request.send(
            self.provider.pk, "http://testserver", sub="test-user-uid"
        )
        self.assertTrue(result)
        mock_session.post.assert_called_once()
        call_args = mock_session.post.call_args
        self.assertIn("logout_token", call_args[1]["data"])
        self.assertEqual(
            call_args[1]["headers"]["Content-Type"], "application/x-www-form-urlencoded"
        )

        # Scenario 2: Failed request (400 response) - should raise exception
        mock_session.post.reset_mock()
        error_response = Mock(spec=Response)
        error_response.status_code = 400
        error_response.raise_for_status.side_effect = HTTPError("HTTP 400")
        mock_session.post.return_value = error_response
        with self.assertRaises(ResultFailure):
            send_backchannel_logout_request.send(
                self.provider.pk, "http://testserver", sub="test-user-uid"
            ).get_result()

        # Scenario 3: No URI configured
        mock_session.post.reset_mock()
        self.provider.logout_uri = ""
        self.provider.save()
        result = send_backchannel_logout_request.send(
            self.provider.pk, "http://testserver", sub="test-user-uid"
        ).get_result()
        self.assertIsNone(result)
        mock_session.post.assert_not_called()

        # Scenario 4: No sub provided - should fail
        result = send_backchannel_logout_request.send(
            self.provider.pk, "http://testserver"
        ).get_result()
        self.assertIsNone(result)

        # Scenario 5: Non-existent provider
        result = send_backchannel_logout_request.send(
            99999, "http://testserver", sub="test-user-uid"
        ).get_result()
        self.assertIsNone(result)

        # Scenario 6: Request timeout
        mock_session.post.side_effect = Timeout("Request timed out")
        self.provider.logout_uri = "http://testserver/backchannel_logout"
        self.provider.logout_method = OAuth2LogoutMethod.BACKCHANNEL
        self.provider.save()
        with self.assertRaises(ResultFailure):
            send_backchannel_logout_request.send(
                self.provider.pk, "http://testserver", sub="test-user-uid"
            ).get_result()

    @patch("authentik.providers.oauth2.tasks.get_http_session")
    def test_frontchannel_provider_no_backchannel(self, mock_get_session):
        """Deleting a session does not back-channel a front-channel provider"""
        self.provider.logout_uri = "http://testserver/logout"
        self.provider.logout_method = OAuth2LogoutMethod.FRONTCHANNEL
        self.provider.save()
        mock_session = Mock()
        mock_get_session.return_value = mock_session

        session = Session.objects.create(
            session_key=generate_id(),
            last_ip="255.255.255.255",
            last_user_agent="",
        )
        auth_session = AuthenticatedSession.objects.create(session=session, user=self.user)
        AccessToken.objects.create(
            provider=self.provider,
            user=self.user,
            session=auth_session,
            token=generate_id(),
            auth_time=timezone.now(),
            _scope="openid user profile",
            _id_token=json.dumps(asdict(IDToken(iss="http://testserver", sub=str(self.user.uid)))),
        )
        OAuth2SessionLogin.objects.create(
            session=auth_session,
            provider=self.provider,
            iss="http://testserver",
            sub=str(self.user.uid),
        )

        session.delete()

        mock_session.post.assert_not_called()


class BackChannelLogoutSessionTestCase(OAuthTestCase):
    """Base for tests with a session that has logged into a back-channel logout provider"""

    def setUp(self) -> None:
        super().setUp()
        self.admin = create_test_admin_user()
        self.user = create_test_admin_user()
        self.provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[
                RedirectURI(RedirectURIMatchingMode.STRICT, "http://testserver/callback"),
            ],
            signing_key=self.keypair,
            grant_types=[GrantType.AUTHORIZATION_CODE],
            logout_uri="http://testserver/backchannel_logout",
            logout_method=OAuth2LogoutMethod.BACKCHANNEL,
        )
        self.app = Application.objects.create(
            name=generate_id(), slug=generate_id(), provider=self.provider
        )
        self.session_key = generate_id()
        self.session = Session.objects.create(
            session_key=self.session_key,
            last_ip="255.255.255.255",
            last_user_agent="",
        )
        self.auth_session = AuthenticatedSession.objects.create(
            session=self.session,
            user=self.user,
        )
        self.token = AccessToken.objects.create(
            provider=self.provider,
            user=self.user,
            session=self.auth_session,
            token=generate_id(),
            auth_time=timezone.now(),
            _scope="openid user profile",
            _id_token=json.dumps(asdict(IDToken(iss="http://testserver", sub=str(self.user.uid)))),
        )
        OAuth2SessionLogin.objects.create(
            session=self.auth_session,
            provider=self.provider,
            iss="http://testserver",
            sub=str(self.user.uid),
        )

    def _mock_http(self, mock_get_session: Mock) -> Mock:
        """Wire up a mocked HTTP session that always succeeds"""
        mock_session = Mock()
        mock_get_session.return_value = mock_session
        mock_response = Mock(spec=Response)
        mock_response.status_code = 200
        mock_response.raise_for_status.return_value = None
        mock_session.post.return_value = mock_response
        return mock_session

    def _assert_logout_token_sent(self, mock_session: Mock):
        """Assert a single logout token was POSTed to the provider's logout URI"""
        mock_session.post.assert_called_once()
        args, kwargs = mock_session.post.call_args
        self.assertEqual(args[0], self.provider.logout_uri)
        key, alg = self.provider.jwt_key
        if alg != "HS256":
            key = self.provider.signing_key.public_key
        decoded = jwt.decode(
            kwargs["data"]["logout_token"],
            key,
            algorithms=[alg],
            options={"verify_exp": False, "verify_aud": False},
        )
        self.assertEqual(decoded["sub"], str(self.user.uid))
        self.assertEqual(decoded["sid"], hash_session_key(self.session_key))
        self.assertIn("http://schemas.openid.net/event/backchannel-logout", decoded["events"])


class TestBackChannelLogoutUserDeactivation(BackChannelLogoutSessionTestCase):
    """Test that deactivating a user triggers back-channel logout"""

    @patch("authentik.providers.oauth2.tasks.get_http_session")
    def test_user_deactivated_model(self, mock_get_session):
        """Deactivating a user directly sends back-channel logout"""
        mock_session = self._mock_http(mock_get_session)

        self.user.is_active = False
        self.user.save()

        self._assert_logout_token_sent(mock_session)
        self.assertFalse(Session.objects.filter(session_key=self.session_key).exists())
        self.assertEqual(AccessToken.objects.including_expired().filter(user=self.user).count(), 0)

    @patch("authentik.providers.oauth2.tasks.get_http_session")
    def test_user_deactivated_api(self, mock_get_session):
        """Deactivating a user through the API sends back-channel logout"""
        mock_session = self._mock_http(mock_get_session)

        self.client.force_login(self.admin)
        response = self.client.patch(
            reverse("authentik_api:user-detail", kwargs={"pk": self.user.pk}),
            data=json.dumps({"is_active": False}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

        self._assert_logout_token_sent(mock_session)
        self.assertFalse(Session.objects.filter(session_key=self.session_key).exists())


class TestBackChannelLogoutSessionDeleted(BackChannelLogoutSessionTestCase):
    """Test that deleting a session triggers back-channel logout, regardless of the
    state of the tokens issued for it"""

    @patch("authentik.providers.oauth2.tasks.get_http_session")
    def test_session_deleted(self, mock_get_session):
        """Deleting a session sends back-channel logout"""
        mock_session = self._mock_http(mock_get_session)

        self.session.delete()

        self._assert_logout_token_sent(mock_session)
        self.assertFalse(OAuth2SessionLogin.objects.filter(provider=self.provider).exists())

    @patch("authentik.providers.oauth2.tasks.get_http_session")
    def test_session_deleted_access_token_expired(self, mock_get_session):
        """Deleting a session sends back-channel logout after the access token has expired"""
        mock_session = self._mock_http(mock_get_session)
        self.token.expires = timezone.now() - timedelta(hours=1)
        self.token.save()

        self.session.delete()

        self._assert_logout_token_sent(mock_session)

    @patch("authentik.providers.oauth2.tasks.get_http_session")
    def test_session_deleted_access_token_removed(self, mock_get_session):
        """Deleting a session sends back-channel logout after the access token was cleaned up"""
        mock_session = self._mock_http(mock_get_session)
        self.token.delete()

        self.session.delete()

        self._assert_logout_token_sent(mock_session)

    @patch("authentik.providers.oauth2.tasks.get_http_session")
    def test_session_deleted_offline_access_token_kept(self, mock_get_session):
        """Deleting a session keeps access tokens granted with offline_access,
        detached from the session, and removes the other access tokens"""
        mock_session = self._mock_http(mock_get_session)
        offline_token = AccessToken.objects.create(
            provider=self.provider,
            user=self.user,
            session=self.auth_session,
            token=generate_id(),
            auth_time=timezone.now(),
            _scope="openid offline_access",
            _id_token=self.token._id_token,
        )

        self.session.delete()

        self._assert_logout_token_sent(mock_session)
        offline_token.refresh_from_db()
        self.assertIsNone(offline_token.session)
        self.assertFalse(
            AccessToken.objects.including_expired().filter(pk=self.token.pk).exists()
        )

    def _redeem_code(self, session: AuthenticatedSession | None, scope: str = "") -> dict:
        """Redeem an authorization code issued for `session`"""
        header = b64encode(
            f"{self.provider.client_id}:{self.provider.client_secret}".encode()
        ).decode()
        code = AuthorizationCode.objects.create(
            code=generate_id(),
            provider=self.provider,
            user=self.user,
            auth_time=timezone.now(),
            session=session,
            _scope=scope,
        )
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": code.code,
                "redirect_uri": "http://testserver/callback",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_login_recorded(self):
        """Issuing tokens for a session records a single login for the provider"""
        self.client.force_login(self.user)
        auth_session = self.client.session["authenticatedsession"]

        self._redeem_code(auth_session)
        self._redeem_code(auth_session)

        login = OAuth2SessionLogin.objects.get(session=auth_session)
        token = AccessToken.objects.filter(session=auth_session).first()
        self.assertEqual(login.provider, self.provider)
        self.assertEqual(login.iss, token.id_token.iss)
        self.assertEqual(login.sub, token.id_token.sub)

    def test_login_not_recorded_without_session(self):
        """Issuing tokens which aren't bound to a session doesn't record a login"""
        OAuth2SessionLogin.objects.all().delete()

        self._redeem_code(None)

        self.assertFalse(OAuth2SessionLogin.objects.exists())

    @patch("authentik.providers.oauth2.tasks.get_http_session")
    def test_login_recorded_mapped_sub(self, mock_get_session):
        """A `sub` overridden by a scope mapping is used for back-channel logout"""
        mock_session = self._mock_http(mock_get_session)
        sub = generate_id()
        self.provider.property_mappings.add(
            ScopeMapping.objects.create(
                name=generate_id(), scope_name="openid", expression=f'return {{"sub": "{sub}"}}'
            )
        )
        self.client.force_login(self.user)
        auth_session = self.client.session["authenticatedsession"]

        response = self._redeem_code(auth_session, "openid")

        id_token = jwt.decode(response["id_token"], options={"verify_signature": False})
        self.assertEqual(id_token["sub"], sub)
        self.assertEqual(OAuth2SessionLogin.objects.get(session=auth_session).sub, sub)

        auth_session.session.delete()

        mock_session.post.assert_called_once()
        logout_token = jwt.decode(
            mock_session.post.call_args[1]["data"]["logout_token"],
            options={"verify_signature": False},
        )
        self.assertEqual(logout_token["sub"], sub)

    def test_login_recorded_mapped_sub_claims_excluded(self):
        """Without claims in the id_token, the recorded `sub` matches the issued id_token"""
        self.provider.property_mappings.add(
            ScopeMapping.objects.create(
                name=generate_id(),
                scope_name="openid",
                expression=f'return {{"sub": "{generate_id()}"}}',
            )
        )
        self.provider.include_claims_in_id_token = False
        self.provider.save()
        self.client.force_login(self.user)
        auth_session = self.client.session["authenticatedsession"]

        response = self._redeem_code(auth_session, "openid")

        id_token = jwt.decode(response["id_token"], options={"verify_signature": False})
        self.assertEqual(id_token["sub"], self.user.uid)
        self.assertEqual(OAuth2SessionLogin.objects.get(session=auth_session).sub, self.user.uid)
