"""Test API Authentication"""

import json
from base64 import b64encode
from unittest.mock import patch

from django.conf import settings
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import AuthenticationFailed
from rest_framework.request import Request

from authentik.api.authentication import (
    CertificateBindingError,
    IPCUser,
    TokenAuthentication,
)
from authentik.blueprints.tests import reconcile_app
from authentik.common.oauth.constants import SCOPE_AUTHENTIK_API
from authentik.core.models import Token, TokenIntents, UserTypes
from authentik.core.tests.utils import (
    create_test_admin_user,
    create_test_cert,
    create_test_flow,
)
from authentik.lib.generators import generate_id
from authentik.outposts.apps import MANAGED_OUTPOST
from authentik.outposts.models import Outpost
from authentik.providers.oauth2.models import AccessToken, OAuth2Provider
from authentik.providers.oauth2.tests.mtls import (
    issue_certificate,
    thumbprint,
    tls_peer_headers,
)


class TestAPIAuth(TestCase):
    """Test API Authentication"""

    def test_invalid_type(self):
        """Test invalid type"""
        self.assertIsNone(TokenAuthentication().bearer_auth(b"foo bar"))

    def test_invalid_empty(self):
        """Test invalid type"""
        self.assertIsNone(TokenAuthentication().bearer_auth(b"Bearer "))
        self.assertIsNone(TokenAuthentication().bearer_auth(b""))

    def test_invalid_no_token(self):
        """Test invalid with no token"""
        auth = b64encode(b":abc").decode()
        self.assertIsNone(TokenAuthentication().bearer_auth(f"Basic :{auth}".encode()))

    def test_bearer_valid(self):
        """Test valid token"""
        token = Token.objects.create(intent=TokenIntents.INTENT_API, user=create_test_admin_user())
        user, tk = TokenAuthentication().bearer_auth(f"Bearer {token.key}".encode())
        self.assertEqual(user, token.user)
        self.assertEqual(token, token)

    def test_bearer_valid_non_ascii(self):
        """Test valid token with a non-ASCII key"""
        token = Token.objects.create(
            intent=TokenIntents.INTENT_API,
            user=create_test_admin_user(),
            key="tökén-" + generate_id(),
        )
        user, _ = TokenAuthentication().bearer_auth(f"Bearer {token.key}".encode())
        self.assertEqual(user, token.user)

    def test_bearer_invalid_non_ascii(self):
        """Test unknown token with a non-ASCII key"""
        with self.assertRaises(AuthenticationFailed):
            TokenAuthentication().bearer_auth("Bearer tökén-invalid".encode())
        with (
            patch("authentik.api.authentication.ipc_key", generate_id()),
            self.assertRaises(AuthenticationFailed),
        ):
            TokenAuthentication().bearer_auth("Bearer tökén-invalid".encode())

    def test_bearer_valid_deactivated(self):
        """Test valid token"""
        user = create_test_admin_user()
        user.is_active = False
        user.save()
        token = Token.objects.create(intent=TokenIntents.INTENT_API, user=user)
        with self.assertRaises(AuthenticationFailed):
            TokenAuthentication().bearer_auth(f"Bearer {token.key}".encode())

    @reconcile_app("authentik_outposts")
    def test_managed_outpost_fail(self):
        """Test managed outpost"""
        outpost = Outpost.objects.filter(managed=MANAGED_OUTPOST).first()
        outpost.user.delete()
        outpost.delete()
        with self.assertRaises(AuthenticationFailed):
            TokenAuthentication().bearer_auth(f"Bearer {settings.SECRET_KEY}".encode())

    @reconcile_app("authentik_outposts")
    def test_managed_outpost_success(self):
        """Test managed outpost"""
        user, outpost = TokenAuthentication().bearer_auth(f"Bearer {settings.SECRET_KEY}".encode())
        self.assertEqual(user.type, UserTypes.INTERNAL_SERVICE_ACCOUNT)
        self.assertEqual(outpost, Outpost.objects.filter(managed=MANAGED_OUTPOST).first())

    def test_jwt_valid(self):
        """Test valid JWT"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(), client_id=generate_id(), authorization_flow=create_test_flow()
        )
        access = AccessToken.objects.create(
            user=create_test_admin_user(),
            provider=provider,
            token=generate_id(),
            auth_time=timezone.now(),
            _scope=SCOPE_AUTHENTIK_API,
            _id_token=json.dumps({}),
        )
        user, token = TokenAuthentication().bearer_auth(f"Bearer {access.token}".encode())
        self.assertEqual(user, access.user)
        self.assertEqual(token, access)

    def test_jwt_missing_scope(self):
        """Test valid JWT"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(), client_id=generate_id(), authorization_flow=create_test_flow()
        )
        access = AccessToken.objects.create(
            user=create_test_admin_user(),
            provider=provider,
            token=generate_id(),
            auth_time=timezone.now(),
            _scope="",
            _id_token=json.dumps({}),
        )
        with self.assertRaises(AuthenticationFailed):
            TokenAuthentication().bearer_auth(f"Bearer {access.token}".encode())

    def test_jwt_certificate_bound(self):
        """A certificate-bound token is only accepted while the request presents its certificate."""
        provider = OAuth2Provider.objects.create(
            name=generate_id(), client_id=generate_id(), authorization_flow=create_test_flow()
        )
        _, cert = issue_certificate("api")
        access = AccessToken.objects.create(
            user=create_test_admin_user(),
            provider=provider,
            token=generate_id(),
            auth_time=timezone.now(),
            _scope=SCOPE_AUTHENTIK_API,
            _id_token=json.dumps({}),
            certificate_thumbprint=thumbprint(cert),
        )
        auth = f"Bearer {access.token}".encode()
        # A request without the certificate is denied, as one with a different
        # certificate is. A binding error is not an AuthenticationFailed: it keeps
        # the 401 invalid_token semantics RFC 6750 §3.1 requires.
        with self.assertRaises(CertificateBindingError):
            TokenAuthentication().bearer_auth(auth)
        wrong = Request(
            RequestFactory().get("/", headers=tls_peer_headers(create_test_cert().certificate))
        )
        with self.assertRaises(CertificateBindingError):
            TokenAuthentication().bearer_auth(auth, wrong)
        matching = Request(RequestFactory().get("/", headers=tls_peer_headers(cert)))
        user, token = TokenAuthentication().bearer_auth(auth, matching)
        self.assertEqual(user, access.user)
        self.assertEqual(token, access)
        # The same holds through a full API request, which answers with the
        # WWW-Authenticate header RFC 6750 requires.
        url = reverse("authentik_api:oauth2provider-list")
        denied = self.client.get(url, HTTP_AUTHORIZATION=f"Bearer {access.token}")
        self.assertEqual(denied.status_code, 401)
        self.assertIn('error="invalid_token"', denied.headers["WWW-Authenticate"])
        # The test client passes headers as META keys, so spell them out.
        client_headers = {
            f"HTTP_{name.replace('-', '_').upper()}": value
            for name, value in tls_peer_headers(cert).items()
        }
        granted = self.client.get(
            url, HTTP_AUTHORIZATION=f"Bearer {access.token}", **client_headers
        )
        self.assertEqual(granted.status_code, 200, granted.content)

    def test_ipc(self):
        """Test IPC auth (mock key)"""
        key = generate_id()
        with patch("authentik.api.authentication.ipc_key", key):
            user, ctx = TokenAuthentication().bearer_auth(f"Bearer {key}".encode())
        self.assertEqual(user, IPCUser())
        self.assertEqual(ctx, None)
