"""Test token API"""

from datetime import datetime, timedelta
from json import loads

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls.base import reverse
from django.utils.timezone import now
from guardian.shortcuts import get_anonymous_user
from rest_framework.test import APITestCase

from authentik.core.api.tokens import TokenSerializer
from authentik.core.models import (
    USER_ATTRIBUTE_TOKEN_EXPIRING,
    USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME,
    Group,
    Token,
    TokenIntents,
    default_token_duration,
)
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.lib.generators import generate_id


class TestTokenAPI(APITestCase):
    """Test token API"""

    def setUp(self) -> None:
        super().setUp()
        self.user = create_test_user()
        self.admin = create_test_admin_user()
        self.client.force_login(self.user)

    def test_token_create(self):
        """Test token creation endpoint"""
        response = self.client.post(
            reverse("authentik_api:token-list"), {"identifier": "test-token"}
        )
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertEqual(token.user, self.user)
        self.assertEqual(token.intent, TokenIntents.INTENT_API)
        self.assertEqual(token.expiring, True)
        self.assertTrue(self.user.has_perm("authentik_core.view_token_key", token))

    def test_token_set_key(self):
        """Test token creation endpoint"""
        response = self.client.post(
            reverse("authentik_api:token-list"), {"identifier": "test-token"}
        )
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertEqual(token.user, self.user)
        self.assertEqual(token.intent, TokenIntents.INTENT_API)
        self.assertEqual(token.expiring, True)
        self.assertTrue(self.user.has_perm("authentik_core.view_token_key", token))

        self.client.force_login(self.admin)
        new_key = generate_id()
        response = self.client.post(
            reverse("authentik_api:token-set-key", kwargs={"identifier": token.identifier}),
            {"key": new_key},
        )
        self.assertEqual(response.status_code, 204)
        token.refresh_from_db()
        self.assertEqual(token.key, new_key)

    def test_token_create_invalid(self):
        """Test token creation endpoint (invalid data)"""
        response = self.client.post(
            reverse("authentik_api:token-list"),
            {"identifier": "test-token", "intent": TokenIntents.INTENT_RECOVERY},
        )
        self.assertEqual(response.status_code, 400)

    def test_token_create_non_expiring(self):
        """Test token creation endpoint"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = False
        self.user.save()
        response = self.client.post(
            reverse("authentik_api:token-list"), {"identifier": "test-token"}
        )
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertEqual(token.user, self.user)
        self.assertEqual(token.intent, TokenIntents.INTENT_API)
        self.assertEqual(token.expiring, False)

    def test_token_create_expiring(self):
        """Test token creation endpoint"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = True
        self.user.save()
        response = self.client.post(
            reverse("authentik_api:token-list"), {"identifier": "test-token"}
        )
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertEqual(token.user, self.user)
        self.assertEqual(token.intent, TokenIntents.INTENT_API)
        self.assertEqual(token.expiring, True)

    def test_token_create_expiring_custom_ok(self):
        """Test token creation endpoint"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = True
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=2"
        self.user.save()
        expires = datetime.now() + timedelta(hours=1)
        response = self.client.post(
            reverse("authentik_api:token-list"),
            {
                "identifier": "test-token",
                "expires": expires,
                "intent": TokenIntents.INTENT_APP_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertEqual(token.user, self.user)
        self.assertEqual(token.intent, TokenIntents.INTENT_APP_PASSWORD)
        self.assertEqual(token.expiring, True)
        self.assertEqual(token.expires.timestamp(), expires.timestamp())

    def test_token_create_expiring_custom_nok(self):
        """Test token creation endpoint"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = True
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=2"
        self.user.save()
        expires = datetime.now() + timedelta(hours=3)
        response = self.client.post(
            reverse("authentik_api:token-list"),
            {
                "identifier": "test-token",
                "expires": expires,
                "intent": TokenIntents.INTENT_APP_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_token_create_expiring_custom_api(self):
        """Test token creation endpoint"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = True
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=2"
        self.user.save()
        expires = datetime.now() + timedelta(seconds=3)
        response = self.client.post(
            reverse("authentik_api:token-list"),
            {
                "identifier": "test-token",
                "expires": expires,
                "intent": TokenIntents.INTENT_API,
            },
        )
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertEqual(token.user, self.user)
        self.assertEqual(token.intent, TokenIntents.INTENT_API)
        self.assertEqual(token.expiring, True)
        self.assertEqual(token.expires.timestamp(), expires.timestamp())

    def test_token_create_superuser_ignores_lifetime_limits(self):
        """Test that superuser token creation is not subject to maximum lifetime constraints"""
        self.client.force_login(self.admin)
        self.admin.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = True
        self.admin.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=2"
        self.admin.save()
        expires = datetime.now() + timedelta(days=365)
        response = self.client.post(
            reverse("authentik_api:token-list"),
            {
                "identifier": "test-token",
                "expires": expires,
                "intent": TokenIntents.INTENT_API,
            },
        )
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertEqual(token.expires.timestamp(), expires.timestamp())

    def test_token_create_api_exceeds_max_lifetime(self):
        """Test that API token creation is rejected when expires exceeds the user's
        maximum lifetime"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = True
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=2"
        self.user.save()
        expires = datetime.now() + timedelta(hours=2, minutes=1)
        response = self.client.post(
            reverse("authentik_api:token-list"),
            {
                "identifier": "test-token",
                "expires": expires,
                "intent": TokenIntents.INTENT_API,
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_token_create_no_expires_with_max_lifetime(self):
        """Test that omitting expires falls back to the user attribute maximum lifetime"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = True
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=2"
        self.user.save()
        before = datetime.now() + timedelta(hours=2)
        response = self.client.post(
            reverse("authentik_api:token-list"),
            {
                "identifier": "test-token",
                "intent": TokenIntents.INTENT_API,
            },
        )
        after = datetime.now() + timedelta(hours=2)
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertEqual(token.user, self.user)
        self.assertEqual(token.intent, TokenIntents.INTENT_API)
        self.assertIsNotNone(token.expires)
        self.assertGreaterEqual(token.expires.timestamp(), before.timestamp())
        self.assertLessEqual(token.expires.timestamp(), after.timestamp())

    def test_token_create_no_expires_uses_system_default(self):
        """Test that omitting expires with no user attribute falls back to the system default"""
        before = default_token_duration()
        response = self.client.post(
            reverse("authentik_api:token-list"),
            {
                "identifier": "test-token",
                "intent": TokenIntents.INTENT_API,
            },
        )
        after = default_token_duration()
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertIsNotNone(token.expires)
        self.assertGreaterEqual(token.expires.timestamp(), before.timestamp())
        self.assertLessEqual(token.expires.timestamp(), after.timestamp())

    def test_token_create_non_expiring_ignores_max_lifetime(self):
        """Max lifetime enforcement does not apply when token-expires is false"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = False
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=2"
        self.user.save()
        expires = datetime.now() + timedelta(days=365)
        response = self.client.post(
            reverse("authentik_api:token-list"),
            {
                "identifier": "test-token",
                "expires": expires,
                "intent": TokenIntents.INTENT_API,
            },
        )
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertFalse(token.expiring)
        self.assertEqual(token.expires.timestamp(), expires.timestamp())

    def test_token_create_group_max_lifetime(self):
        """Maximum lifetime set on a group applies to its members"""
        group = Group.objects.create(
            name=generate_id(),
            attributes={USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME: "hours=1"},
        )
        group.users.add(self.user)
        for intent in [TokenIntents.INTENT_API, TokenIntents.INTENT_APP_PASSWORD]:
            with self.subTest(intent=intent):
                response = self.client.post(
                    reverse("authentik_api:token-list"),
                    {
                        "identifier": generate_id(),
                        "expires": datetime.now() + timedelta(hours=2),
                        "intent": intent,
                    },
                )
                self.assertEqual(response.status_code, 400)

    def test_token_create_superuser_for_capped_user(self):
        """Superusers may create tokens for other users beyond their maximum lifetime"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=1"
        self.user.save()
        self.client.force_login(self.admin)
        expires = datetime.now() + timedelta(days=7)
        response = self.client.post(
            reverse("authentik_api:token-list"),
            {
                "identifier": "test-token",
                "user": self.user.pk,
                "expires": expires,
                "intent": TokenIntents.INTENT_APP_PASSWORD,
            },
        )
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier="test-token")
        self.assertEqual(token.user, self.user)
        self.assertEqual(token.expires.timestamp(), expires.timestamp())

    def test_token_update_keeps_expires(self):
        """Updating a token without sending expires keeps its existing expiry"""
        expires = now() + timedelta(minutes=10)
        token = Token.objects.create(
            identifier=generate_id(),
            user=self.user,
            intent=TokenIntents.INTENT_API,
            expires=expires,
        )
        response = self.client.patch(
            reverse("authentik_api:token-detail", kwargs={"identifier": token.identifier}),
            {"description": generate_id()},
        )
        self.assertEqual(response.status_code, 200)
        token.refresh_from_db()
        self.assertEqual(token.expires, expires)

    def test_token_update_expires(self):
        """Updating a token honors the submitted expiry within the maximum lifetime"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=2"
        self.user.save()
        token = Token.objects.create(
            identifier=generate_id(),
            user=self.user,
            intent=TokenIntents.INTENT_API,
            expires=now() + timedelta(minutes=10),
        )
        url = reverse("authentik_api:token-detail", kwargs={"identifier": token.identifier})
        expires = now() + timedelta(hours=1)
        response = self.client.patch(url, {"expires": expires.isoformat()})
        self.assertEqual(response.status_code, 200)
        token.refresh_from_db()
        self.assertEqual(token.expires, expires)

        response = self.client.patch(url, {"expires": (now() + timedelta(hours=3)).isoformat()})
        self.assertEqual(response.status_code, 400)
        token.refresh_from_db()
        self.assertEqual(token.expires, expires)

    def test_token_update_expiring_cannot_be_disabled(self):
        """Non-superusers cannot turn off expiry on a token, which would bypass the
        maximum lifetime limit; superusers still can"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = True
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=1"
        self.user.save()
        token = Token.objects.create(
            identifier=generate_id(),
            user=self.user,
            intent=TokenIntents.INTENT_API,
            expires=now() + timedelta(hours=1),
            expiring=True,
        )
        url = reverse("authentik_api:token-detail", kwargs={"identifier": token.identifier})
        response = self.client.patch(url, {"expiring": False})
        self.assertEqual(response.status_code, 200)
        token.refresh_from_db()
        self.assertTrue(token.expiring)

        self.client.force_login(self.admin)
        response = self.client.patch(url, {"expiring": False, "user": self.user.pk})
        self.assertEqual(response.status_code, 200)
        token.refresh_from_db()
        self.assertFalse(token.expiring)

    def test_token_update_unchanged_expires_beyond_max_lifetime(self):
        """Resending a token's current expiry beyond the maximum lifetime (e.g. set by a
        superuser) is accepted, changing it to another value beyond the limit is not"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=1"
        self.user.save()
        expires = now() + timedelta(days=7)
        token = Token.objects.create(
            identifier=generate_id(),
            user=self.user,
            intent=TokenIntents.INTENT_APP_PASSWORD,
            expires=expires,
        )
        url = reverse("authentik_api:token-detail", kwargs={"identifier": token.identifier})
        data = {
            "identifier": token.identifier,
            "intent": TokenIntents.INTENT_APP_PASSWORD,
            "description": generate_id(),
            "expires": expires.isoformat(),
        }
        response = self.client.put(url, data)
        self.assertEqual(response.status_code, 200)
        token.refresh_from_db()
        self.assertEqual(token.description, data["description"])
        self.assertEqual(token.expires, expires)

        # The web UI forms resubmit `expires` at the minute precision of a
        # datetime-local input; an unchanged expiry sent that way is still not a change
        truncated = expires.replace(second=0, microsecond=0)
        data["expires"] = truncated.isoformat()
        response = self.client.put(url, data)
        self.assertEqual(response.status_code, 200)
        token.refresh_from_db()
        self.assertEqual(token.expires, truncated)

        data["expires"] = (expires + timedelta(days=1)).isoformat()
        response = self.client.put(url, data)
        self.assertEqual(response.status_code, 400)
        token.refresh_from_db()
        self.assertEqual(token.expires, truncated)

    def test_token_expire_action_clamps_to_max_lifetime(self):
        """Rotating an expired API token does not extend it beyond the user's
        maximum lifetime"""
        self.user.attributes[USER_ATTRIBUTE_TOKEN_EXPIRING] = True
        self.user.attributes[USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME] = "hours=1"
        self.user.save()
        token = Token.objects.create(
            identifier=generate_id(),
            user=self.user,
            intent=TokenIntents.INTENT_API,
            expires=now() - timedelta(minutes=1),
        )
        key = token.key
        token.expire_action()
        token.refresh_from_db()
        # The key was rotated, and the new expiry is clamped to the maximum
        # lifetime instead of the system default token duration of one day
        self.assertNotEqual(key, token.key)
        self.assertLessEqual(token.expires, now() + timedelta(hours=1))
        self.assertGreater(token.expires, now())

    def test_token_change_user(self):
        """Test creating a token and then changing the user"""
        ident = generate_id()
        response = self.client.post(reverse("authentik_api:token-list"), {"identifier": ident})
        self.assertEqual(response.status_code, 201)
        token = Token.objects.get(identifier=ident)
        self.assertEqual(token.user, self.user)
        self.assertEqual(token.intent, TokenIntents.INTENT_API)
        self.assertEqual(token.expiring, True)
        self.assertTrue(self.user.has_perm("authentik_core.view_token_key", token))
        response = self.client.put(
            reverse("authentik_api:token-detail", kwargs={"identifier": ident}),
            data={"identifier": "user_token_poc_v3", "intent": "api", "user": self.admin.pk},
        )
        self.assertEqual(response.status_code, 400)
        token.refresh_from_db()
        self.assertEqual(token.user, self.user)

    def test_list(self):
        """Test Token List (Test normal authentication)"""
        Token.objects.including_expired().all().delete()
        token_should: Token = Token.objects.create(
            identifier="test", expiring=False, user=self.user
        )
        Token.objects.create(identifier="test-2", expiring=False, user=get_anonymous_user())
        response = self.client.get(reverse("authentik_api:token-list"))
        body = loads(response.content)
        self.assertEqual(len(body["results"]), 1)
        self.assertEqual(body["results"][0]["identifier"], token_should.identifier)

    def test_list_with_permission(self):
        """Test Token List (Test with `view_token` permission)"""
        Token.objects.including_expired().all().delete()
        token_should: Token = Token.objects.create(
            identifier="test", expiring=False, user=self.user
        )
        token_should_not: Token = Token.objects.create(
            identifier="test-2", expiring=False, user=get_anonymous_user()
        )
        self.user.assign_perms_to_managed_role("authentik_core.view_token")
        response = self.client.get(reverse("authentik_api:token-list"))
        body = loads(response.content)
        self.assertEqual(len(body["results"]), 2)
        self.assertEqual(body["results"][0]["identifier"], token_should.identifier)
        self.assertEqual(body["results"][1]["identifier"], token_should_not.identifier)

    def test_list_owner_queries(self):
        """Listing tokens does not query each token's owner separately"""
        self.client.force_login(self.admin)
        url = reverse("authentik_api:token-list")

        def add_tokens(count: int):
            for _ in range(count):
                Token.objects.create(identifier=generate_id(), user=create_test_user())

        add_tokens(2)
        self.client.get(url)  # warm any per-process/session caches
        with CaptureQueriesContext(connection) as ctx_small:
            res = self.client.get(url)
        small = len(loads(res.content)["results"])
        baseline = len(ctx_small.captured_queries)

        add_tokens(10)
        self.client.get(url)
        with CaptureQueriesContext(connection) as ctx_large:
            res = self.client.get(url)
        self.assertEqual(len(loads(res.content)["results"]), small + 10)

        self.assertLessEqual(
            len(ctx_large.captured_queries),
            baseline + 2,
            (
                f"Query count grew from {baseline} to {len(ctx_large.captured_queries)} "
                "after adding 10 tokens with distinct owners. Owners are fetched per token."
            ),
        )

    def test_serializer_no_request(self):
        """Test serializer without request"""
        self.assertTrue(
            TokenSerializer(
                data={
                    "identifier": generate_id(),
                    "intent": TokenIntents.INTENT_APP_PASSWORD,
                    "key": generate_id(),
                    "user": self.user.pk,
                }
            ).is_valid(raise_exception=True)
        )
