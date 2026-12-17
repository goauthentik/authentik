"""Test concurrent refresh token rotation"""

from base64 import b64encode
from collections.abc import Callable
from datetime import datetime, timedelta
from http import HTTPStatus
from json import dumps, loads
from threading import Barrier, Thread
from threading import Event as ThreadEvent
from time import monotonic, sleep
from unittest.mock import patch

from django.db import connection
from django.http import HttpResponse
from django.test import Client, TransactionTestCase
from django.urls import reverse
from django.utils.timezone import now

from authentik.blueprints.tests import apply_blueprint
from authentik.common.oauth.constants import GRANT_TYPE_REFRESH_TOKEN
from authentik.core.models import Application
from authentik.core.tests.utils import create_test_admin_user, create_test_cert, create_test_flow
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.models import (
    AccessToken,
    ClientType,
    GrantType,
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    RefreshToken,
    ScopeMapping,
)
from authentik.providers.oauth2.token.refresh_token import RefreshTokenTokenRequest
from authentik.providers.oauth2.views.token import TokenView

CONCURRENT_REQUESTS = 8


class TestRefreshTokenConcurrency(TransactionTestCase):
    """Requests racing on the same refresh token family, each on its own database connection:
    several refreshes presenting the same token, and a refresh racing with the revocation of its
    family."""

    @apply_blueprint("system/providers-oauth2.yaml")
    def setUp(self) -> None:
        self.user = create_test_admin_user()
        self.app = Application.objects.create(name=generate_id(), slug=generate_id())

    def _create_provider(self, **kwargs) -> tuple[OAuth2Provider, str]:
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            client_type=ClientType.CONFIDENTIAL,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://testserver")],
            signing_key=create_test_cert(),
            grant_types=[GrantType.REFRESH_TOKEN],
            **kwargs,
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
        return provider, header

    def _create_refresh_token(self, provider: OAuth2Provider) -> RefreshToken:
        return RefreshToken.objects.create(
            provider=provider,
            user=self.user,
            _id_token=dumps({}),
            auth_time=now(),
            _scope="offline_access",
            expires=now() + timedelta(days=30),
        )

    def _refresh(self, header: str, raw: str) -> HttpResponse:
        return Client().post(
            reverse("authentik_providers_oauth2:token"),
            data={"grant_type": GRANT_TYPE_REFRESH_TOKEN, "refresh_token": raw},
            HTTP_AUTHORIZATION=f"Basic {header}",
        )

    def _rotate(self, header: str, raw: str) -> str:
        response = self._refresh(header, raw)
        self.assertEqual(response.status_code, HTTPStatus.OK, response.content)
        return loads(response.content.decode())["refresh_token"]

    def _blocked_on_lock(self) -> bool:
        """Whether another connection to the test database is waiting for a lock"""
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database() "
                "AND pid <> pg_backend_pid() AND wait_event_type = 'Lock'"
            )
            return cursor.fetchone()[0] > 0

    def _race(
        self, refresh: Callable[[], HttpResponse], interfere: Callable[[], HttpResponse]
    ) -> tuple[HttpResponse, HttpResponse]:
        """Run `refresh`, which must issue tokens, and hold its transaction open right after it
        issued them. Meanwhile, run `interfere`, and let `refresh` commit once `interfere` is
        either done or waiting for a lock (held by `refresh`)."""
        issued = ThreadEvent()
        release = ThreadEvent()
        issue = TokenView._issue_refresh_response

        def issue_and_hold(view: TokenView, *args, **kwargs):
            result = issue(view, *args, **kwargs)
            if not issued.is_set():
                issued.set()
                release.wait(30)
            return result

        results: dict[str, HttpResponse] = {}
        errors: list[Exception] = []

        def run(name: str, request: Callable[[], HttpResponse]):
            try:
                results[name] = request()
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
            finally:
                issued.set()
                connection.close()

        with patch.object(TokenView, "_issue_refresh_response", issue_and_hold):
            refresh_thread = Thread(target=run, args=("refresh", refresh))
            refresh_thread.start()
            self.assertTrue(issued.wait(30))
            interfere_thread = Thread(target=run, args=("interfere", interfere))
            interfere_thread.start()
            deadline = monotonic() + 10
            while (
                interfere_thread.is_alive()
                and not self._blocked_on_lock()
                and monotonic() < deadline
            ):
                sleep(0.01)
            release.set()
            refresh_thread.join(30)
            interfere_thread.join(30)
        self.assertEqual(errors, [])
        return results["refresh"], results["interfere"]

    def _assert_family_revoked(self, token: RefreshToken):
        """No token of the family is usable anymore"""
        self.assertFalse(RefreshToken.objects.filter(family=token.family, revoked=False).exists())
        # Revoked access tokens must not exist, see `test_reuse_revokes_access_tokens`
        self.assertFalse(AccessToken.objects.filter(family=token.family).exists())

    def _refresh_concurrently(self, header: str, raw: str) -> list[tuple[int, dict]]:
        """Send `CONCURRENT_REQUESTS` refresh requests for `raw` at once. Every request waits
        right before claiming the token until all of them have loaded it"""
        barrier = Barrier(CONCURRENT_REQUESTS, timeout=30)
        claim = RefreshTokenTokenRequest.claim

        def claim_together(request: RefreshTokenTokenRequest, at: datetime, rotate: bool) -> bool:
            barrier.wait()
            return claim(request, at, rotate)

        results: list[tuple[int, dict]] = []
        errors: list[Exception] = []

        def refresh():
            try:
                response = Client().post(
                    reverse("authentik_providers_oauth2:token"),
                    data={
                        "grant_type": GRANT_TYPE_REFRESH_TOKEN,
                        "refresh_token": raw,
                    },
                    HTTP_AUTHORIZATION=f"Basic {header}",
                )
                results.append((response.status_code, loads(response.content.decode())))
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
                barrier.abort()
            finally:
                connection.close()

        with patch.object(
            RefreshTokenTokenRequest, "claim", autospec=True, side_effect=claim_together
        ):
            threads = [Thread(target=refresh) for _ in range(CONCURRENT_REQUESTS)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(results), CONCURRENT_REQUESTS)
        return results

    def _successors(self, token: RefreshToken):
        return RefreshToken.objects.filter(family=token.family).exclude(pk=token.pk)

    def _assert_one_winner(self, results: list[tuple[int, dict]]) -> str:
        succeeded = [body for status, body in results if status == HTTPStatus.OK]
        self.assertEqual(len(succeeded), 1, results)
        for status, body in results:
            if status != HTTPStatus.OK:
                self.assertEqual(status, HTTPStatus.BAD_REQUEST)
                self.assertEqual(body["error"], "invalid_grant")
        return succeeded[0]["refresh_token"]

    def test_concurrent_refresh_without_family_revocation(self):
        """Exactly one request gets a successor, the others are rejected as reuse"""
        provider, header = self._create_provider(refresh_token_revoke_family_on_reuse=False)
        token = self._create_refresh_token(provider)
        winner = self._assert_one_winner(self._refresh_concurrently(header, token.token))
        token.refresh_from_db()
        self.assertTrue(token.revoked)
        self.assertIsNotNone(token.rotated_at)
        successor = self._successors(token).get()
        self.assertFalse(successor.revoked)
        self.assertEqual(
            successor.pk, RefreshToken.objects.get(RefreshToken.token_query(winner)).pk
        )
        # Rejected requests don't get an access token either
        self.assertEqual(AccessToken.objects.count(), 1)
        self.assertEqual(
            Event.objects.filter(action=EventAction.SUSPICIOUS_REQUEST).count(),
            CONCURRENT_REQUESTS - 1,
        )

    def test_concurrent_refresh_without_grace_period(self):
        """Exactly one request gets a successor, and the others revoke its family"""
        provider, header = self._create_provider(
            refresh_token_reuse_grace_period="seconds=0"  # nosec
        )
        token = self._create_refresh_token(provider)
        self._assert_one_winner(self._refresh_concurrently(header, token.token))
        self.assertEqual(self._successors(token).count(), 1)
        self.assertFalse(RefreshToken.objects.filter(revoked=False).exists())
        self.assertFalse(AccessToken.objects.filter(revoked=False).exists())

    def test_concurrent_refresh_within_grace_period(self):
        """One request consumes the token, the others use the grace period: each gets its own
        token in the same family"""
        provider, header = self._create_provider()
        token = self._create_refresh_token(provider)
        results = self._refresh_concurrently(header, token.token)
        self.assertEqual([status for status, _ in results], [200] * CONCURRENT_REQUESTS, results)
        issued = {body["refresh_token"] for _, body in results}
        self.assertEqual(len(issued), CONCURRENT_REQUESTS)
        successors = self._successors(token)
        self.assertEqual(successors.count(), CONCURRENT_REQUESTS)
        self.assertFalse(successors.filter(revoked=True).exists())
        self.assertFalse(Event.objects.filter(action=EventAction.SUSPICIOUS_REQUEST).exists())

    def test_reuse_racing_with_rotation(self):
        """Reuse of a rotated token while its successor is being rotated: the family revocation
        includes the token the rotation issues"""
        provider, header = self._create_provider(
            refresh_token_reuse_grace_period="seconds=0"  # nosec
        )
        token = self._create_refresh_token(provider)
        active = self._rotate(header, token.token)
        rotated, reused = self._race(
            lambda: self._refresh(header, active), lambda: self._refresh(header, token.token)
        )
        self.assertEqual(rotated.status_code, HTTPStatus.OK, rotated.content)
        self.assertEqual(reused.status_code, HTTPStatus.BAD_REQUEST, reused.content)
        issued = loads(rotated.content.decode())["refresh_token"]
        self.assertEqual(self._refresh(header, issued).status_code, HTTPStatus.BAD_REQUEST)
        self._assert_family_revoked(token)

    def test_reuse_racing_with_grace_period(self):
        """Reuse of an older token while the most recently rotated token is used within the
        grace period: the family revocation includes the token issued in the grace period"""
        provider, header = self._create_provider()
        token = self._create_refresh_token(provider)
        rotated = self._rotate(header, token.token)
        self._rotate(header, rotated)
        retried, reused = self._race(
            lambda: self._refresh(header, rotated), lambda: self._refresh(header, token.token)
        )
        self.assertEqual(retried.status_code, HTTPStatus.OK, retried.content)
        self.assertEqual(reused.status_code, HTTPStatus.BAD_REQUEST, reused.content)
        issued = loads(retried.content.decode())["refresh_token"]
        self.assertEqual(self._refresh(header, issued).status_code, HTTPStatus.BAD_REQUEST)
        self._assert_family_revoked(token)

    def test_revoke_racing_with_rotation(self):
        """Revocation via RFC 7009 while the token is being rotated: the revocation includes
        the token the rotation issues"""
        provider, header = self._create_provider()
        token = self._create_refresh_token(provider)
        raw = token.token
        rotated, revoked = self._race(
            lambda: self._refresh(header, raw),
            lambda: Client().post(
                reverse("authentik_providers_oauth2:token-revoke"),
                data={"token": raw},
                HTTP_AUTHORIZATION=f"Basic {header}",
            ),
        )
        self.assertEqual(rotated.status_code, HTTPStatus.OK, rotated.content)
        self.assertEqual(revoked.status_code, HTTPStatus.OK, revoked.content)
        issued = loads(rotated.content.decode())["refresh_token"]
        self.assertEqual(self._refresh(header, issued).status_code, HTTPStatus.BAD_REQUEST)
        self._assert_family_revoked(token)

    def test_revoke_racing_with_first_rotation(self):
        """Revocation via RFC 7009 of a token issued before refresh token families existed,
        while it is being rotated (and starts a family): the revocation includes the token the
        rotation issues"""
        provider, header = self._create_provider()
        token = self._create_refresh_token(provider)
        raw = token.token
        RefreshToken.objects.filter(pk=token.pk).update(family=None)
        rotated, revoked = self._race(
            lambda: self._refresh(header, raw),
            lambda: Client().post(
                reverse("authentik_providers_oauth2:token-revoke"),
                data={"token": raw},
                HTTP_AUTHORIZATION=f"Basic {header}",
            ),
        )
        self.assertEqual(rotated.status_code, HTTPStatus.OK, rotated.content)
        self.assertEqual(revoked.status_code, HTTPStatus.OK, revoked.content)
        issued = loads(rotated.content.decode())["refresh_token"]
        self.assertEqual(self._refresh(header, issued).status_code, HTTPStatus.BAD_REQUEST)
        self.assertFalse(RefreshToken.objects.exists())
        self.assertFalse(AccessToken.objects.exists())
