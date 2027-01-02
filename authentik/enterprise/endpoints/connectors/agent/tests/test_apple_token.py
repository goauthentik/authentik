from base64 import b64encode, urlsafe_b64encode
from datetime import timedelta
from json import loads

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from django.test import TestCase
from django.urls import reverse
from django.utils.timezone import now
from jwcrypto.jwe import JWE
from jwcrypto.jwk import JWK
from jwt import encode

from authentik.blueprints.tests import reconcile_app
from authentik.core.tests.utils import create_test_cert, create_test_user
from authentik.crypto.builder import PrivateKeyAlg
from authentik.endpoints.connectors.agent.models import (
    AgentConnector,
    AgentDeviceConnection,
    AgentDeviceUserBinding,
    AppleAuthorizationCode,
    AppleIndependentSecureEnclave,
    AppleNonce,
    AppleUnlockKey,
    DeviceAuthenticationToken,
    DeviceToken,
    EnrollmentToken,
)
from authentik.endpoints.models import Device
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.models import JWTAlgorithms


class TestAppleToken(TestCase):

    def setUp(self):
        self.apple_sign_key = create_test_cert(PrivateKeyAlg.ECDSA)
        self.sign_key_pem = self.apple_sign_key.public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode()

        self.enc_key = ec.generate_private_key(curve=ec.SECP256R1())
        self.enc_pub = (
            self.enc_key.public_key()
            .public_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            .decode()
        )

        self.connector = AgentConnector.objects.create(name=generate_id())
        self.token = EnrollmentToken.objects.create(name=generate_id(), connector=self.connector)
        self.device = Device.objects.create(
            name=generate_id(),
            identifier=generate_id(),
        )
        self.connection = AgentDeviceConnection.objects.create(
            device=self.device,
            connector=self.connector,
            apple_sign_key_id=self.apple_sign_key.kid,
            apple_signing_key=self.sign_key_pem,
            apple_encryption_key=self.enc_pub,
        )
        self.user = create_test_user()
        AgentDeviceUserBinding.objects.create(
            target=self.device,
            user=self.user,
            order=0,
            apple_enclave_key_id=self.apple_sign_key.kid,
            apple_secure_enclave_key=self.sign_key_pem,
        )
        self.device_token = DeviceToken.objects.create(device=self.connection)

    @reconcile_app("authentik_crypto")
    def test_token(self):
        self.connector.auth_session_duration = "hours=8"
        self.connector.save()
        nonce = generate_id()
        AppleNonce.objects.create(
            device_token=self.device_token,
            nonce=nonce,
        )
        embedded = encode(
            {"iss": str(self.connector.pk), "aud": str(self.device.pk), "request_nonce": nonce},
            self.apple_sign_key.private_key,
            headers={
                "kid": self.apple_sign_key.kid,
            },
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        assertion = encode(
            {
                "iss": str(self.connector.pk),
                "aud": "http://testserver/endpoints/agent/psso/token/",
                "request_nonce": nonce,
                "assertion": embedded,
                "jwe_crypto": {
                    "apv": (
                        "AAAABUFwcGxlAAAAQQTFgZOospN6KbkhXhx1lfa-AKYxjEfJhTJrkpdEY_srMmkPzS7VN0Bzt2AtNBEXE"
                        "aphDONiP2Mq6Oxytv5JKOxHAAAAJDgyOThERkY5LTVFMUUtNEUwMS04OEUwLUI3QkQzOUM4QjA3Qw"
                    )
                },
            },
            self.apple_sign_key.private_key,
            headers={
                "kid": self.apple_sign_key.kid,
                "typ": "platformsso-login-request+jwt",
            },
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        res = self.client.post(
            reverse("authentik_enterprise_endpoints_connectors_agent:psso-token"),
            data={
                "assertion": assertion,
                "platform_sso_version": "1.0",
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            },
        )

        self.assertEqual(res.status_code, 200)
        parsed = JWE()
        parsed.deserialize(res.content.decode(), JWK.from_pyca(self.enc_key))
        body = loads(parsed.payload)
        self.assertGreaterEqual(len(body["refresh_token"]), 64)
        auth_token = DeviceAuthenticationToken.objects.get(token=body["refresh_token"])
        self.assertEqual(auth_token.user, self.user)
        self.assertEqual(auth_token.device, self.device)
        # Refresh token lives as long as the connector's auth session, not the default token
        # duration
        expected = timedelta(hours=8).total_seconds()
        self.assertAlmostEqual(body["refresh_token_expires_in"], expected, delta=5)
        self.assertAlmostEqual((auth_token.expires - now()).total_seconds(), expected, delta=5)
        event = Event.objects.filter(
            action=EventAction.LOGIN,
            app="authentik.endpoints.connectors.agent",
        ).first()
        self.assertIsNotNone(event)
        self.assertEqual(event.context["device"]["name"], self.device.name)

    @reconcile_app("authentik_crypto")
    def test_token_unlock_ecdh(self):
        """auth:unlock must derive the shared key from the request's own other_publickey,
        not from a value cached at device registration"""
        device_user = AgentDeviceUserBinding.objects.get(target=self.device, user=self.user)
        unlock_private_key = ec.generate_private_key(curve=ec.SECP256R1())
        unlock_key = AppleUnlockKey.objects.create(
            device_user=device_user,
            private_key=unlock_private_key.private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            ).decode(),
        )

        # The device's ephemeral key for this specific unlock exchange
        device_ephemeral_key = ec.generate_private_key(curve=ec.SECP256R1())
        numbers = device_ephemeral_key.public_key().public_numbers()
        point = b"\x04" + numbers.x.to_bytes(32, "big") + numbers.y.to_bytes(32, "big")
        other_publickey = urlsafe_b64encode(point).rstrip(b"=").decode()
        expected_shared_key = device_ephemeral_key.exchange(
            ec.ECDH(), unlock_private_key.public_key()
        )

        nonce = generate_id()
        AppleNonce.objects.create(device_token=self.device_token, nonce=nonce)
        embedded = encode(
            {"iss": str(self.connector.pk), "aud": str(self.device.pk), "request_nonce": nonce},
            self.apple_sign_key.private_key,
            headers={"kid": self.apple_sign_key.kid},
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        assertion = encode(
            {
                "iss": str(self.connector.pk),
                "aud": "http://testserver/endpoints/agent/psso/token/",
                "request_nonce": nonce,
                "assertion": embedded,
                "scope": "openid urn:apple:platformsso:auth:unlock",
                "other_publickey": other_publickey,
                "jwe_crypto": {
                    "apv": (
                        "AAAABUFwcGxlAAAAQQTFgZOospN6KbkhXhx1lfa-AKYxjEfJhTJrkpdEY_srMmkPzS7VN0Bzt2AtNBEXE"
                        "aphDONiP2Mq6Oxytv5JKOxHAAAAJDgyOThERkY5LTVFMUUtNEUwMS04OEUwLUI3QkQzOUM4QjA3Qw"
                    )
                },
            },
            self.apple_sign_key.private_key,
            headers={"kid": self.apple_sign_key.kid, "typ": "platformsso-login-request+jwt"},
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        res = self.client.post(
            reverse("authentik_enterprise_endpoints_connectors_agent:psso-token"),
            data={
                "assertion": assertion,
                "platform_sso_version": "1.0",
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            },
        )

        self.assertEqual(res.status_code, 200)
        parsed = JWE()
        parsed.deserialize(res.content.decode(), JWK.from_pyca(self.enc_key))
        body = loads(parsed.payload)
        self.assertEqual(body["key"], b64encode(expected_shared_key).decode())
        self.assertEqual(body["key_context"], str(unlock_key.identifier))

    @reconcile_app("authentik_crypto")
    def test_token_unknown_kid(self):
        """An assertion signed by a key ID we don't know must be rejected with a 400"""
        assertion = encode(
            {
                "iss": str(self.connector.pk),
                "aud": "http://testserver/endpoints/agent/psso/token/",
                "request_nonce": generate_id(),
            },
            self.apple_sign_key.private_key,
            headers={
                "kid": generate_id(),
                "typ": "platformsso-login-request+jwt",
            },
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        res = self.client.post(
            reverse("authentik_enterprise_endpoints_connectors_agent:psso-token"),
            data={
                "assertion": assertion,
                "platform_sso_version": "1.0",
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            },
        )
        self.assertEqual(res.status_code, 400)

    @reconcile_app("authentik_crypto")
    def test_token_unregistered_enclave(self):
        """A device with no Secure Enclave key registered must be rejected with a 400"""
        AgentDeviceUserBinding.objects.all().update(apple_enclave_key_id="")
        nonce = generate_id()
        AppleNonce.objects.create(
            device_token=self.device_token,
            nonce=nonce,
        )
        embedded = encode(
            {"iss": str(self.connector.pk), "aud": str(self.device.pk), "request_nonce": nonce},
            self.apple_sign_key.private_key,
            headers={
                "kid": self.apple_sign_key.kid,
            },
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        assertion = encode(
            {
                "iss": str(self.connector.pk),
                "aud": "http://testserver/endpoints/agent/psso/token/",
                "request_nonce": nonce,
                "assertion": embedded,
                "jwe_crypto": {
                    "apv": (
                        "AAAABUFwcGxlAAAAQQTFgZOospN6KbkhXhx1lfa-AKYxjEfJhTJrkpdEY_srMmkPzS7VN0Bzt2AtNBEXE"
                        "aphDONiP2Mq6Oxytv5JKOxHAAAAJDgyOThERkY5LTVFMUUtNEUwMS04OEUwLUI3QkQzOUM4QjA3Qw"
                    )
                },
            },
            self.apple_sign_key.private_key,
            headers={
                "kid": self.apple_sign_key.kid,
                "typ": "platformsso-login-request+jwt",
            },
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        res = self.client.post(
            reverse("authentik_enterprise_endpoints_connectors_agent:psso-token"),
            data={
                "assertion": assertion,
                "platform_sso_version": "1.0",
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            },
        )
        self.assertEqual(res.status_code, 400)

    @reconcile_app("authentik_crypto")
    def test_token_independent(self):
        nonce = generate_id()

        AgentDeviceUserBinding.objects.all().delete()
        AppleIndependentSecureEnclave.objects.create(
            user=self.user,
            apple_enclave_key_id=self.apple_sign_key.kid,
            apple_secure_enclave_key=self.sign_key_pem,
        )

        AppleNonce.objects.create(
            device_token=self.device_token,
            nonce=nonce,
        )
        embedded = encode(
            {"iss": str(self.connector.pk), "aud": str(self.device.pk), "request_nonce": nonce},
            self.apple_sign_key.private_key,
            headers={
                "kid": self.apple_sign_key.kid,
            },
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        assertion = encode(
            {
                "iss": str(self.connector.pk),
                "aud": "http://testserver/endpoints/agent/psso/token/",
                "request_nonce": nonce,
                "assertion": embedded,
                "jwe_crypto": {
                    "apv": (
                        "AAAABUFwcGxlAAAAQQTFgZOospN6KbkhXhx1lfa-AKYxjEfJhTJrkpdEY_srMmkPzS7VN0Bzt2AtNBEXE"
                        "aphDONiP2Mq6Oxytv5JKOxHAAAAJDgyOThERkY5LTVFMUUtNEUwMS04OEUwLUI3QkQzOUM4QjA3Qw"
                    )
                },
            },
            self.apple_sign_key.private_key,
            headers={
                "kid": self.apple_sign_key.kid,
                "typ": "platformsso-login-request+jwt",
            },
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        res = self.client.post(
            reverse("authentik_enterprise_endpoints_connectors_agent:psso-token"),
            data={
                "assertion": assertion,
                "platform_sso_version": "1.0",
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            },
        )

        self.assertEqual(res.status_code, 200)
        event = Event.objects.filter(
            action=EventAction.LOGIN,
            app="authentik.endpoints.connectors.agent",
        ).first()
        self.assertIsNotNone(event)
        self.assertEqual(event.context["device"]["name"], self.device.name)

    @reconcile_app("authentik_crypto")
    def test_authorization_code(self):
        """A code bound to the redeeming device is accepted"""
        auth_code = AppleAuthorizationCode.objects.create(
            user=self.user,
            connector=self.connector,
            device_connection=self.connection,
            scope="openid",
        )
        nonce = generate_id()
        AppleNonce.objects.create(device_token=self.device_token, nonce=nonce)
        assertion = encode(
            {
                "iss": str(self.connector.pk),
                "aud": "http://testserver/endpoints/agent/psso/token/",
                "request_nonce": nonce,
                "jwe_crypto": {
                    "apv": (
                        "AAAABUFwcGxlAAAAQQTFgZOospN6KbkhXhx1lfa-AKYxjEfJhTJrkpdEY_srMmkPzS7VN0Bzt2AtNBEXE"
                        "aphDONiP2Mq6Oxytv5JKOxHAAAAJDgyOThERkY5LTVFMUUtNEUwMS04OEUwLUI3QkQzOUM4QjA3Qw"
                    )
                },
            },
            self.apple_sign_key.private_key,
            headers={"kid": self.apple_sign_key.kid, "typ": "platformsso-login-request+jwt"},
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        res = self.client.post(
            reverse("authentik_enterprise_endpoints_connectors_agent:psso-token"),
            data={
                "assertion": assertion,
                "platform_sso_version": "1.0",
                "grant_type": "authorization_code",
                "code": auth_code.code,
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertFalse(AppleAuthorizationCode.objects.filter(pk=auth_code.pk).exists())

    def _token_exchange(self, **claims):
        """Login request of a web login, which redeems the authorization response"""
        nonce = generate_id()
        AppleNonce.objects.create(device_token=self.device_token, nonce=nonce)
        assertion = encode(
            {
                "iss": str(self.connector.pk),
                "aud": "http://testserver/endpoints/agent/psso/token/",
                "request_nonce": nonce,
                "grant_type": "urn:ietf:params:oauth:grant-type:token-exchange",
                "sub": self.user.username,
                "jwe_crypto": {
                    "apv": (
                        "AAAABUFwcGxlAAAAQQTFgZOospN6KbkhXhx1lfa-AKYxjEfJhTJrkpdEY_srMmkPzS7VN0Bzt2AtNBEXE"
                        "aphDONiP2Mq6Oxytv5JKOxHAAAAJDgyOThERkY5LTVFMUUtNEUwMS04OEUwLUI3QkQzOUM4QjA3Qw"
                    )
                },
                **claims,
            },
            self.apple_sign_key.private_key,
            headers={"kid": self.apple_sign_key.kid, "typ": "platformsso-login-request+jwt"},
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        return self.client.post(
            reverse("authentik_enterprise_endpoints_connectors_agent:psso-token"),
            data={
                "assertion": assertion,
                "platform_sso_version": "1.0",
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            },
        )

    @reconcile_app("authentik_crypto")
    def test_token_exchange(self):
        """A web login redeems its authorization code and binds the user to the device, as
        Platform SSO requests the user's keys without registering the user first"""
        user = create_test_user()
        auth_code = AppleAuthorizationCode.objects.create(
            user=user,
            connector=self.connector,
            device_connection=self.connection,
            scope="openid",
        )
        res = self._token_exchange(
            sub=user.username,
            subject_token=f"com.apple.PlatformSSO://callback?code={auth_code.code}&state=foo",
        )
        self.assertEqual(res.status_code, 200)
        self.assertFalse(AppleAuthorizationCode.objects.filter(pk=auth_code.pk).exists())
        self.assertTrue(
            AgentDeviceUserBinding.objects.filter(
                target=self.device, user=user, connector=self.connector
            ).exists()
        )

    @reconcile_app("authentik_crypto")
    def test_token_exchange_without_code(self):
        """A device can't log in as a user bound to it without an authorization code"""
        res = self._token_exchange()
        self.assertEqual(res.status_code, 400)
        res = self._token_exchange(
            subject_token=f"com.apple.PlatformSSO://callback?code={generate_id()}"
        )
        self.assertEqual(res.status_code, 400)

    @reconcile_app("authentik_crypto")
    def test_token_exchange_other_device(self):
        """A code issued to another device of the same connector must not be redeemable"""
        other_connection = AgentDeviceConnection.objects.create(
            device=Device.objects.create(name=generate_id(), identifier=generate_id()),
            connector=self.connector,
            apple_sign_key_id=generate_id(),
        )
        auth_code = AppleAuthorizationCode.objects.create(
            user=self.user,
            connector=self.connector,
            device_connection=other_connection,
            scope="openid",
        )
        res = self._token_exchange(
            subject_token=f"com.apple.PlatformSSO://callback?code={auth_code.code}"
        )
        self.assertEqual(res.status_code, 400)
        self.assertTrue(AppleAuthorizationCode.objects.filter(pk=auth_code.pk).exists())

    @reconcile_app("authentik_crypto")
    def test_authorization_code_other_device(self):
        """A code issued to another device of the same connector must not be redeemable"""
        other_connection = AgentDeviceConnection.objects.create(
            device=Device.objects.create(name=generate_id(), identifier=generate_id()),
            connector=self.connector,
            apple_sign_key_id=generate_id(),
        )
        auth_code = AppleAuthorizationCode.objects.create(
            user=self.user,
            connector=self.connector,
            device_connection=other_connection,
            scope="openid",
        )
        nonce = generate_id()
        AppleNonce.objects.create(device_token=self.device_token, nonce=nonce)
        assertion = encode(
            {
                "iss": str(self.connector.pk),
                "aud": "http://testserver/endpoints/agent/psso/token/",
                "request_nonce": nonce,
                "jwe_crypto": {
                    "apv": (
                        "AAAABUFwcGxlAAAAQQTFgZOospN6KbkhXhx1lfa-AKYxjEfJhTJrkpdEY_srMmkPzS7VN0Bzt2AtNBEXE"
                        "aphDONiP2Mq6Oxytv5JKOxHAAAAJDgyOThERkY5LTVFMUUtNEUwMS04OEUwLUI3QkQzOUM4QjA3Qw"
                    )
                },
            },
            self.apple_sign_key.private_key,
            headers={"kid": self.apple_sign_key.kid, "typ": "platformsso-login-request+jwt"},
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        res = self.client.post(
            reverse("authentik_enterprise_endpoints_connectors_agent:psso-token"),
            data={
                "assertion": assertion,
                "platform_sso_version": "1.0",
                "grant_type": "authorization_code",
                "code": auth_code.code,
            },
        )
        self.assertEqual(res.status_code, 400)
        self.assertTrue(AppleAuthorizationCode.objects.filter(pk=auth_code.pk).exists())

    def _key_request(self, **claims):
        """Platform SSO 2.0 key request or exchange, signed only by the device"""
        nonce = generate_id()
        AppleNonce.objects.create(device_token=self.device_token, nonce=nonce)
        assertion = encode(
            {
                "iss": str(self.connector.pk),
                "request_nonce": nonce,
                "jwe_crypto": {"apv": "AAAABUFwcGxl"},
                **claims,
            },
            self.apple_sign_key.private_key,
            headers={"kid": self.apple_sign_key.kid, "typ": "platformsso-key-request+jwt"},
            algorithm=JWTAlgorithms.from_private_key(self.apple_sign_key.private_key),
        )
        return self.client.post(
            reverse("authentik_enterprise_endpoints_connectors_agent:psso-token"),
            data={
                "assertion": assertion,
                "platform_sso_version": "2.0",
                "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            },
        )

    def test_key_request_invalid_refresh_token(self):
        """Key requests need a refresh token of this device; empty stored tokens never match"""
        DeviceAuthenticationToken.objects.create(
            device=self.device,
            connector=self.connector,
            device_token=self.device_token,
        )
        DeviceAuthenticationToken.objects.create(
            device=self.device,
            connector=self.connector,
            device_token=self.device_token,
            user=self.user,
            token="",
        )
        other_device_token = generate_id(64)
        DeviceAuthenticationToken.objects.create(
            device=Device.objects.create(name=generate_id(), identifier=generate_id()),
            connector=self.connector,
            device_token=self.device_token,
            user=self.user,
            token=other_device_token,
        )
        for refresh_token in ["", None, ["x"], generate_id(64), other_device_token]:
            with self.subTest(refresh_token=refresh_token):
                res = self._key_request(request_type="key_request", refresh_token=refresh_token)
                self.assertEqual(res.status_code, 400)
        self.assertFalse(AppleUnlockKey.objects.exists())

    def test_key_exchange_invalid_refresh_token(self):
        """Key exchanges without a valid refresh token are rejected"""
        DeviceAuthenticationToken.objects.create(
            device=self.device,
            connector=self.connector,
            device_token=self.device_token,
            user=self.user,
            token="",
        )
        unlock_key = AppleUnlockKey.objects.create(
            device_user=AgentDeviceUserBinding.objects.get(target=self.device, user=self.user),
            private_key=ec.generate_private_key(curve=ec.SECP256R1())
            .private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
            .decode(),
        )
        numbers = ec.generate_private_key(curve=ec.SECP256R1()).public_key().public_numbers()
        point = b"\x04" + numbers.x.to_bytes(32, "big") + numbers.y.to_bytes(32, "big")
        for refresh_token in ["", None, generate_id(64)]:
            with self.subTest(refresh_token=refresh_token):
                res = self._key_request(
                    request_type="key_exchange",
                    refresh_token=refresh_token,
                    key_context=str(unlock_key.identifier),
                    other_publickey=urlsafe_b64encode(point).rstrip(b"=").decode(),
                )
                self.assertEqual(res.status_code, 400)

    def test_key_request_multiple_users(self):
        """Each refresh token only gets its own user's unlock key on a shared device"""
        other_user = create_test_user()
        AgentDeviceUserBinding.objects.create(target=self.device, user=other_user, order=0)
        tokens = {}
        for user in [self.user, other_user]:
            tokens[user.pk] = DeviceAuthenticationToken.objects.create(
                device=self.device,
                connector=self.connector,
                device_token=self.device_token,
                user=user,
                token=generate_id(64),
            ).token

        for user in [other_user, self.user]:
            res = self._key_request(request_type="key_request", refresh_token=tokens[user.pk])
            self.assertEqual(res.status_code, 200)
            parsed = JWE()
            parsed.deserialize(res.content.decode(), JWK.from_pyca(self.enc_key))
            body = loads(parsed.payload)
            unlock_key = AppleUnlockKey.objects.get(
                device_user__user=user, device_user__target=self.device
            )
            self.assertEqual(body["key_context"], str(unlock_key.identifier))
            self.assertEqual(body["certificate"], unlock_key.certificate_der)

        numbers = ec.generate_private_key(curve=ec.SECP256R1()).public_key().public_numbers()
        point = b"\x04" + numbers.x.to_bytes(32, "big") + numbers.y.to_bytes(32, "big")
        for token_user, key_user, status in [
            (self.user, self.user, 200),
            (other_user, other_user, 200),
            (self.user, other_user, 400),
            (other_user, self.user, 400),
        ]:
            with self.subTest(token_user=token_user.username, key_user=key_user.username):
                unlock_key = AppleUnlockKey.objects.get(
                    device_user__user=key_user, device_user__target=self.device
                )
                res = self._key_request(
                    request_type="key_exchange",
                    refresh_token=tokens[token_user.pk],
                    key_context=str(unlock_key.identifier),
                    other_publickey=urlsafe_b64encode(point).rstrip(b"=").decode(),
                )
                self.assertEqual(res.status_code, status)
