"""Test refresh token hashing, rotation and reuse detection"""

from base64 import b64encode
from datetime import timedelta
from json import dumps, loads
from unittest.mock import patch

from django.db import connection
from django.http import HttpResponse
from django.urls import reverse
from django.utils.timezone import now
from freezegun import freeze_time

from authentik.blueprints.tests import apply_blueprint
from authentik.common.oauth.constants import (
    GRANT_TYPE_AUTHORIZATION_CODE,
    GRANT_TYPE_REFRESH_TOKEN,
    SCOPE_AUTHENTIK_API,
)
from authentik.core.models import Application, User
from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.models import (
    AccessToken,
    AuthorizationCode,
    ClientType,
    GrantType,
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    RefreshToken,
    ScopeMapping,
    hash_refresh_token,
)
from authentik.providers.oauth2.tests.utils import OAuthTestCase
from authentik.providers.oauth2.token.refresh_token import RefreshTokenTokenRequest


class TestRefreshTokenRotation(OAuthTestCase):
    """Test refresh token hashing, rotation and reuse detection"""

    @apply_blueprint("system/providers-oauth2.yaml")
    def setUp(self) -> None:
        super().setUp()
        self.app = Application.objects.create(name=generate_id(), slug=generate_id())
        self.user = create_test_admin_user()

    def _create_refresh_token_provider(self, **kwargs) -> tuple[OAuth2Provider, str]:
        """Create a provider with the refresh token grant, returns the provider and its
        basic auth header"""
        kwargs.setdefault("grant_types", [GrantType.REFRESH_TOKEN])
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            client_type=ClientType.CONFIDENTIAL,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://testserver")],
            signing_key=self.keypair,
            **kwargs,
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-offline_access",
                    "goauthentik.io/providers/oauth2/scope-authentik_api",
                ]
            )
        )
        # Needs to be assigned to an application for iss to be set
        self.app.provider = provider
        self.app.save()
        header = b64encode(f"{provider.client_id}:{provider.client_secret}".encode()).decode()
        return provider, header

    def _create_refresh_token(
        self, provider: OAuth2Provider, user: User | None = None
    ) -> RefreshToken:
        return RefreshToken.objects.create(
            provider=provider,
            user=user or self.user,
            _id_token=dumps({}),
            auth_time=now(),
            _scope="offline_access",
            expires=now() + timedelta(days=30),
        )

    def _refresh(self, header: str, refresh_token: str) -> HttpResponse:
        """Send a refresh token grant request"""
        return self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_REFRESH_TOKEN,
                "refresh_token": refresh_token,
                "redirect_uri": "http://testserver",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )

    def _rotate(self, header: str, refresh_token: str) -> str:
        """Refresh successfully, returns the new refresh token"""
        response = self._refresh(header, refresh_token)
        self.assertEqual(response.status_code, 200, response.content)
        return loads(response.content.decode())["refresh_token"]

    def _suspicious_events(self):
        return Event.objects.filter(action=EventAction.SUSPICIOUS_REQUEST)

    def _exchange_code(
        self, provider: OAuth2Provider, header: str, scope: str = "openid offline_access"
    ) -> dict:
        """Run the authorization code grant with offline_access, returns the token response"""
        code = AuthorizationCode.objects.create(
            code=generate_id(),
            provider=provider,
            user=self.user,
            auth_time=now(),
            _scope=scope,
        )
        response = self.client.post(
            reverse("authentik_providers_oauth2:token"),
            data={
                "grant_type": GRANT_TYPE_AUTHORIZATION_CODE,
                "code": code.code,
                "redirect_uri": "http://testserver",
            },
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        self.assertEqual(response.status_code, 200, response.content)
        return loads(response.content.decode())

    def _userinfo(self, access_token: str) -> HttpResponse:
        return self.client.get(
            reverse("authentik_providers_oauth2:userinfo"),
            HTTP_AUTHORIZATION=f"Bearer {access_token}",
        )

    def _revoke(self, header: str, token: str) -> HttpResponse:
        """Revoke a token via RFC 7009"""
        return self.client.post(
            reverse("authentik_providers_oauth2:token-revoke"),
            data={"token": token},
            HTTP_AUTHORIZATION=f"Basic {header}",
        )

    def _introspect(self, header: str, token: str) -> dict:
        response = self.client.post(
            reverse("authentik_providers_oauth2:token-introspection"),
            data={"token": token},
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        self.assertEqual(response.status_code, 200, response.content)
        return loads(response.content.decode())

    def _assert_access_token_valid(self, header: str, access_token: str):
        self.assertEqual(self._userinfo(access_token).status_code, 200)
        self.assertTrue(self._introspect(header, access_token)["active"])
        response = self.client.get(
            reverse("authentik_api:user-me"), HTTP_AUTHORIZATION=f"Bearer {access_token}"
        )
        self.assertEqual(response.status_code, 200, response.content)

    def _assert_access_token_rejected(self, header: str, access_token: str):
        """The access token is rejected by every endpoint which accepts access tokens"""
        self.assertEqual(self._userinfo(access_token).status_code, 401)
        self.assertFalse(self._introspect(header, access_token)["active"])
        response = self.client.get(
            reverse("authentik_api:user-me"), HTTP_AUTHORIZATION=f"Bearer {access_token}"
        )
        self.assertEqual(response.status_code, 403, response.content)
        # Not every endpoint which accepts access tokens checks `revoked` (API authentication,
        # DCR, the endpoint agent, JWT federation), so a revoked access token must not exist
        self.assertFalse(AccessToken.objects.filter(token=access_token).exists())

    def test_new_provider_defaults(self):
        """New providers revoke the family on reuse"""
        provider, _ = self._create_refresh_token_provider()
        self.assertTrue(provider.refresh_token_revoke_family_on_reuse)
        self.assertEqual(provider.refresh_token_reuse_grace_period, "seconds=30")

    def test_token_hashed_and_plaintext_kept(self):
        """Refresh tokens are stored hashed, and still in plaintext for older versions"""
        provider, header = self._create_refresh_token_provider(
            grant_types=[GrantType.AUTHORIZATION_CODE, GrantType.REFRESH_TOKEN]
        )
        issued = self._exchange_code(provider, header)["refresh_token"]
        token = RefreshToken.objects.get(RefreshToken.token_query(issued))
        new_token = self._rotate(header, issued)
        stored = RefreshToken.objects.get(revoked=False)
        self.assertEqual(stored.token_hash, hash_refresh_token(new_token))
        self.assertEqual(stored.family, token.family)
        token.refresh_from_db()
        self.assertTrue(token.revoked)
        self.assertIsNotNone(token.rotated_at)
        # An older version (during a rolling upgrade, or after a rollback) looks tokens up by
        # the plaintext column, so it must still be written: otherwise the older version can't
        # refresh tokens issued by this one, and its lookups of a missing token
        # (`token=None`, which is `token IS NULL`) would match every token issued by this one
        with connection.cursor() as cursor:
            for raw, pk in ((issued, token.pk), (new_token, stored.pk)):
                cursor.execute(
                    "SELECT id FROM authentik_providers_oauth2_refreshtoken WHERE token = %s",
                    [raw],
                )
                self.assertEqual(cursor.fetchall(), [(pk,)])
            cursor.execute(
                "SELECT count(*) FROM authentik_providers_oauth2_refreshtoken WHERE token IS NULL"
            )
            self.assertEqual(cursor.fetchone(), (0,))

    def test_legacy_plaintext_token(self):
        """A token issued by an older version (plaintext only, no hash or family) still works,
        is hashed when saved and starts a family"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        raw = generate_id()
        RefreshToken.objects.filter(pk=token.pk).update(
            legacy_token=raw, token_hash=None, family=None
        )
        new_token = self._rotate(header, raw)
        token.refresh_from_db()
        self.assertTrue(token.revoked)
        self.assertEqual(token.token_hash, hash_refresh_token(raw))
        self.assertIsNotNone(token.family)
        new = RefreshToken.objects.get(RefreshToken.token_query(new_token))
        self.assertEqual(new.family, token.family)
        self.assertEqual(AccessToken.objects.get().family, token.family)

    def test_reuse_revokes_family(self):
        """Reuse of a rotated token outside the grace period revokes the whole family"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        first = self._rotate(header, token.token)
        second = self._rotate(header, first)
        with freeze_time(now() + timedelta(minutes=1)):
            response = self._refresh(header, first)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
            self.assertTrue(self._suspicious_events().get().context["family_revoked"])
            # The newest token of the family is revoked too
            self.assertEqual(self._refresh(header, second).status_code, 400)
        self.assertFalse(RefreshToken.objects.filter(revoked=False).exists())

    def test_reuse_revokes_access_tokens(self):
        """Reuse revokes the access tokens of the family too, from both the initial grant and
        later refreshes, everywhere they are accepted, and leaves other families alone"""
        provider, header = self._create_refresh_token_provider(
            grant_types=[GrantType.AUTHORIZATION_CODE, GrantType.REFRESH_TOKEN]
        )
        scope = f"openid offline_access {SCOPE_AUTHENTIK_API}"
        initial = self._exchange_code(provider, header, scope)
        other = self._exchange_code(provider, header, scope)
        refreshed = loads(self._refresh(header, initial["refresh_token"]).content.decode())
        family = RefreshToken.objects.get(RefreshToken.token_query(initial["refresh_token"])).family
        self.assertEqual(
            set(AccessToken.objects.filter(family=family).values_list("token", flat=True)),
            {initial["access_token"], refreshed["access_token"]},
        )
        self._assert_access_token_valid(header, refreshed["access_token"])
        with freeze_time(now() + timedelta(minutes=1)):
            self.assertEqual(self._refresh(header, initial["refresh_token"]).status_code, 400)
            for access_token in (initial["access_token"], refreshed["access_token"]):
                self._assert_access_token_rejected(header, access_token)
            self._assert_access_token_valid(header, other["access_token"])

    def test_reuse_revokes_only_own_family(self):
        """Revoking a family leaves other families of the same user alone"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        other = self._rotate(header, self._create_refresh_token(provider).token)
        self._rotate(header, token.token)
        with freeze_time(now() + timedelta(minutes=1)):
            self.assertEqual(self._refresh(header, token.token).status_code, 400)
            self._rotate(header, other)

    def test_reuse_within_grace_period(self):
        """The most recently rotated token may be reused within the grace period"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        first = self._rotate(header, token.token)
        # e.g. the client didn't receive the response and retries
        retried = self._rotate(header, token.token)
        self.assertFalse(self._suspicious_events().exists())
        self._rotate(header, first)
        self._rotate(header, retried)

    def test_reuse_within_grace_period_keeps_rotation_time(self):
        """Reusing a token within the grace period doesn't extend the grace period"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        self._rotate(header, token.token)
        token.refresh_from_db()
        rotated_at = token.rotated_at
        with freeze_time(now() + timedelta(seconds=20)):
            self._rotate(header, token.token)
        token.refresh_from_db()
        self.assertEqual(token.rotated_at, rotated_at)
        with freeze_time(now() + timedelta(seconds=40)):
            self.assertEqual(self._refresh(header, token.token).status_code, 400)

    def test_rotation_time_after_lock_wait(self):
        """The rotation time is taken once the family's lock is held, so that waiting for the
        lock doesn't shorten the grace period"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        lock_family = RefreshToken.lock_family
        with freeze_time(now()) as frozen:
            started = now()

            def wait_then_lock_family(*args, **kwargs):
                frozen.tick(timedelta(seconds=10))
                return lock_family(*args, **kwargs)

            with patch.object(RefreshToken, "lock_family", wait_then_lock_family):
                self._rotate(header, token.token)
        token.refresh_from_db()
        self.assertEqual(token.rotated_at, started + timedelta(seconds=10))

    def test_reuse_grace_period_only_most_recent(self):
        """The grace period only applies to the most recently rotated token"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        first = self._rotate(header, token.token)
        with freeze_time(now() + timedelta(seconds=1)):
            second = self._rotate(header, first)
            self.assertEqual(self._refresh(header, token.token).status_code, 400)
            self.assertEqual(self._refresh(header, second).status_code, 400)

    def test_reuse_grace_period_revoked_family(self):
        """The grace period doesn't apply when the family has no active token anymore"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        first = self._rotate(header, token.token)
        # The active token was revoked by the client (RFC 7009 deletes it)
        RefreshToken.objects.filter(RefreshToken.token_query(first)).delete()
        self.assertEqual(self._refresh(header, token.token).status_code, 400)
        self.assertTrue(self._suspicious_events().exists())

    def test_reuse_grace_period_disabled(self):
        """With a grace period of 0, any reuse revokes the family"""
        provider, header = self._create_refresh_token_provider(
            refresh_token_reuse_grace_period="seconds=0"  # nosec
        )
        token = self._create_refresh_token(provider)
        first = self._rotate(header, token.token)
        self.assertEqual(self._refresh(header, token.token).status_code, 400)
        self.assertEqual(self._refresh(header, first).status_code, 400)

    def test_reuse_family_revocation_disabled(self):
        """With family revocation disabled, reuse is rejected and logged, there is no grace
        period, and the newest token of the family stays valid"""
        provider, header = self._create_refresh_token_provider(
            refresh_token_revoke_family_on_reuse=False
        )
        token = self._create_refresh_token(provider)
        first = self._rotate(header, token.token)
        self.assertEqual(self._refresh(header, token.token).status_code, 400)
        self.assertFalse(self._suspicious_events().get().context["family_revoked"])
        self.assertFalse(AccessToken.objects.filter(revoked=True).exists())
        self._rotate(header, first)

    def test_reuse_without_family(self):
        """Reuse of a token without a family (issued by an older version) only revokes that
        token, not every other token without a family"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        other_user = create_test_admin_user()
        other = self._create_refresh_token(provider, other_user)
        RefreshToken.objects.filter(pk__in=[token.pk, other.pk]).update(family=None)
        RefreshToken.objects.filter(pk=token.pk).update(revoked=True)
        self.assertEqual(self._refresh(header, token.token).status_code, 400)
        self._rotate(header, other.token)

    def test_token_query_empty(self):
        """An empty token never matches tokens without a plaintext value"""
        provider, _ = self._create_refresh_token_provider()
        self._create_refresh_token(provider)
        for raw in (None, ""):
            self.assertFalse(RefreshToken.objects.filter(RefreshToken.token_query(raw)).exists())

    def test_revoke_endpoint(self):
        """RFC 7009 revocation finds hashed tokens, and a request without a token revokes
        nothing"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        other = self._create_refresh_token(provider)
        response = self.client.post(
            reverse("authentik_providers_oauth2:token-revoke"),
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(RefreshToken.objects.count(), 2)
        response = self.client.post(
            reverse("authentik_providers_oauth2:token-revoke"),
            data={"token": token.token},
            HTTP_AUTHORIZATION=f"Basic {header}",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(RefreshToken.objects.all()), [other])

    def test_legacy_token_refreshed_without_rotation(self):
        """A token issued by an older version (existing tokens aren't backfilled by the
        migration) is hashed and starts a family when it is first refreshed, even when it isn't
        rotated, and the access token issued from it joins that family"""
        provider, header = self._create_refresh_token_provider(
            refresh_token_threshold="seconds=1"  # nosec
        )
        token = self._create_refresh_token(provider)
        raw = generate_id()
        RefreshToken.objects.filter(pk=token.pk).update(
            legacy_token=raw, token_hash=None, family=None
        )
        response = self._refresh(header, raw)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertNotIn("refresh_token", loads(response.content.decode()))
        token.refresh_from_db()
        self.assertFalse(token.revoked)
        self.assertEqual(token.token_hash, hash_refresh_token(raw))
        self.assertIsNotNone(token.family)
        # The plaintext is kept until a future release
        self.assertEqual(token.legacy_token, raw)
        self.assertEqual(AccessToken.objects.get().family, token.family)
        # Found by its hash from now on
        self._refresh(header, raw)
        self.assertEqual(RefreshToken.objects.get(token_hash=hash_refresh_token(raw)).pk, token.pk)

    def test_refresh_without_rotation_after_family_revoked(self):
        """A refresh which doesn't rotate the token doesn't issue an access token when the
        family was revoked after the token was loaded"""
        provider, header = self._create_refresh_token_provider(
            refresh_token_threshold="days=1"  # nosec
        )
        token = self._create_refresh_token(provider)
        token.start_family()
        claim = RefreshTokenTokenRequest.claim

        def revoke_then_claim(request: RefreshTokenTokenRequest, *args, **kwargs):
            # Loaded while still active, revoked (and committed) by a concurrent request
            RefreshToken.objects.get(pk=token.pk).revoke_family()
            return claim(request, *args, **kwargs)

        with patch.object(RefreshTokenTokenRequest, "claim", revoke_then_claim):
            response = self._refresh(header, token.token)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.assertFalse(AccessToken.objects.exists())

    def test_revoke_endpoint_revokes_family(self):
        """Revoking a refresh token via RFC 7009 revokes every token of its family, including
        the tokens issued for retries within the grace period"""
        provider, header = self._create_refresh_token_provider(
            grant_types=[GrantType.AUTHORIZATION_CODE, GrantType.REFRESH_TOKEN]
        )
        initial = self._exchange_code(
            provider, header, f"openid offline_access {SCOPE_AUTHENTIK_API}"
        )
        first = loads(self._refresh(header, initial["refresh_token"]).content.decode())
        # e.g. the client didn't receive the response and retries
        retried = loads(self._refresh(header, initial["refresh_token"]).content.decode())
        other = self._exchange_code(provider, header)
        self.assertEqual(self._revoke(header, retried["refresh_token"]).status_code, 200)
        for refresh_token in (
            initial["refresh_token"],
            first["refresh_token"],
            retried["refresh_token"],
        ):
            self.assertFalse(self._introspect(header, refresh_token)["active"])
            response = self._refresh(header, refresh_token)
            self.assertEqual(response.status_code, 400, response.content)
            self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        for response in (initial, first, retried):
            self._assert_access_token_rejected(header, response["access_token"])
        self._rotate(header, other["refresh_token"])

    def test_revoke_endpoint_revokes_access_tokens(self):
        """Revoking a refresh token via RFC 7009 revokes the access tokens issued with it
        (RFC 7009 Section 2.1)"""
        provider, header = self._create_refresh_token_provider(
            grant_types=[GrantType.AUTHORIZATION_CODE, GrantType.REFRESH_TOKEN]
        )
        issued = self._exchange_code(
            provider, header, f"openid offline_access {SCOPE_AUTHENTIK_API}"
        )
        self._assert_access_token_valid(header, issued["access_token"])
        self.assertEqual(self._revoke(header, issued["refresh_token"]).status_code, 200)
        self._assert_access_token_rejected(header, issued["access_token"])

    def test_token_deleted_during_refresh(self):
        """A token deleted while it is being refreshed (revoked via RFC 7009, its user or
        session deleted) is rejected, rather than failing the request"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        consume = RefreshToken.consume

        def delete_then_consume(refresh_token: RefreshToken, *args, **kwargs):
            RefreshToken.objects.filter(pk=refresh_token.pk).delete()
            return consume(refresh_token, *args, **kwargs)

        with patch.object(RefreshToken, "consume", delete_then_consume):
            response = self._refresh(header, token.token)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.assertFalse(AccessToken.objects.exists())

    def test_legacy_token_deleted_during_refresh(self):
        """A token issued by an older version, deleted while its family is being started, is
        rejected, rather than failing the request"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        raw = generate_id()
        RefreshToken.objects.filter(pk=token.pk).update(
            legacy_token=raw, token_hash=None, family=None
        )
        start_family = RefreshToken.start_family

        def delete_then_start_family(refresh_token: RefreshToken, *args, **kwargs):
            RefreshToken.objects.filter(pk=refresh_token.pk).delete()
            return start_family(refresh_token, *args, **kwargs)

        with patch.object(RefreshToken, "start_family", delete_then_start_family):
            response = self._refresh(header, raw)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.assertFalse(AccessToken.objects.exists())

    def _legacy_token_expiring_on_start_family(self) -> tuple[str, str, list, list]:
        """Set up a token issued by an older version, which expires after it is looked up (when
        its family is started), alongside unrelated tokens without a family. Returns the basic
        auth header, the token, and the unrelated refresh and access tokens"""
        other_provider, _ = self._create_refresh_token_provider()
        provider, header = self._create_refresh_token_provider(
            grant_types=[GrantType.AUTHORIZATION_CODE, GrantType.REFRESH_TOKEN]
        )
        token = self._create_refresh_token(provider)
        other_tokens = [
            self._create_refresh_token(provider, create_test_admin_user()),
            self._create_refresh_token(other_provider),
        ]
        raw = generate_id()
        RefreshToken.objects.filter(pk=token.pk).update(
            legacy_token=raw, token_hash=None, family=None
        )
        RefreshToken.objects.filter(pk__in=[t.pk for t in other_tokens]).update(family=None)
        # Issued without offline_access, so it has no family
        self._exchange_code(provider, header, "openid")
        other_access_tokens = list(AccessToken.objects.all())
        self.assertEqual(len(other_access_tokens), 1)
        self.assertIsNone(other_access_tokens[0].family)
        return header, raw, other_tokens, other_access_tokens

    def _expire_on_start_family(self):
        """Patch `start_family` to expire the token first"""
        start_family = RefreshToken.start_family

        def expire_then_start_family(refresh_token: RefreshToken, *args, **kwargs):
            RefreshToken.objects.filter(pk=refresh_token.pk).update(
                expires=now() - timedelta(seconds=1)
            )
            return start_family(refresh_token, *args, **kwargs)

        return patch.object(RefreshToken, "start_family", expire_then_start_family)

    def _assert_unrelated_tokens_kept(self, refresh_tokens: list, access_tokens: list):
        self.assertEqual(
            set(
                RefreshToken.objects.including_expired()
                .filter(pk__in=[t.pk for t in refresh_tokens], revoked=False)
                .values_list("pk", flat=True)
            ),
            {t.pk for t in refresh_tokens},
        )
        self.assertEqual(
            AccessToken.objects.filter(pk__in=[t.pk for t in access_tokens]).count(),
            len(access_tokens),
        )

    def test_revoke_endpoint_legacy_token_expired_during_revocation(self):
        """A token issued by an older version, which expires while it is being revoked via
        RFC 7009, doesn't delete the other tokens without a family"""
        header, raw, other_tokens, other_access_tokens = (
            self._legacy_token_expiring_on_start_family()
        )
        with (
            self._expire_on_start_family(),
            patch.object(
                RefreshToken, "lock_family", wraps=RefreshToken.lock_family
            ) as lock_family,
        ):
            self.assertEqual(self._revoke(header, raw).status_code, 200)
        self._assert_unrelated_tokens_kept(other_tokens, other_access_tokens)
        for call in lock_family.call_args_list:
            self.assertIsNotNone(call.args[0])

    def test_legacy_token_expired_during_refresh(self):
        """A token issued by an older version, which expires while its family is being started,
        is rejected without touching the other tokens without a family"""
        header, raw, other_tokens, other_access_tokens = (
            self._legacy_token_expiring_on_start_family()
        )
        with (
            self._expire_on_start_family(),
            patch.object(
                RefreshToken, "lock_family", wraps=RefreshToken.lock_family
            ) as lock_family,
        ):
            response = self._refresh(header, raw)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.assertFalse(self._suspicious_events().exists())
        self._assert_unrelated_tokens_kept(other_tokens, other_access_tokens)
        self.assertEqual(AccessToken.objects.count(), len(other_access_tokens))
        for call in lock_family.call_args_list:
            self.assertIsNotNone(call.args[0])

    def test_token_expired_during_refresh(self):
        """A token which expires while it is being refreshed (for example while waiting for its
        family's lock) is rejected, without being treated as reuse"""
        provider, header = self._create_refresh_token_provider()
        token = self._create_refresh_token(provider)
        claim = RefreshTokenTokenRequest.claim

        def expire_then_claim(request: RefreshTokenTokenRequest, *args, **kwargs):
            RefreshToken.objects.filter(pk=token.pk).update(expires=now() - timedelta(seconds=1))
            return claim(request, *args, **kwargs)

        with patch.object(RefreshTokenTokenRequest, "claim", expire_then_claim):
            response = self._refresh(header, token.token)
        self.assertEqual(response.status_code, 400, response.content)
        self.assertEqual(loads(response.content.decode())["error"], "invalid_grant")
        self.assertFalse(self._suspicious_events().exists())
        self.assertFalse(RefreshToken.objects.including_expired().filter(revoked=True).exists())
        self.assertFalse(AccessToken.objects.exists())
