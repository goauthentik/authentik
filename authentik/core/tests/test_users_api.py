"""Test Users API"""

from datetime import datetime, timedelta
from json import loads

from django.conf import settings
from django.contrib.auth.hashers import (
    PBKDF2PasswordHasher,
    check_password,
    make_password,
)
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls.base import reverse
from django.utils.module_loading import import_string
from django.utils.timezone import now
from rest_framework.test import APITestCase

from authentik.brands.models import Brand
from authentik.core.models import (
    USER_ATTRIBUTE_TOKEN_EXPIRING,
    AuthenticatedSession,
    Group,
    Session,
    Token,
    User,
    UserTypes,
)
from authentik.core.tests.utils import (
    create_test_admin_user,
    create_test_brand,
    create_test_flow,
    create_test_session,
    create_test_user,
)
from authentik.events.models import Event, EventAction
from authentik.flows.models import FlowAuthenticationRequirement, FlowDesignation
from authentik.lib.generators import generate_id, generate_key
from authentik.rbac.models import Role
from authentik.stages.email.models import EmailStage

INVALID_PASSWORD_HASH = "not-a-valid-hash"
ALLOWED_ALGORITHMS = ", ".join(
    import_string(path)().algorithm for path in settings.PASSWORD_HASHERS_IMPORT_ALLOWED
)
INVALID_PASSWORD_HASH_ERROR = (
    f"Cannot identify hash function. Password hash must use one of: {ALLOWED_ALGORITHMS}."
)


class TestUsersAPI(APITestCase):
    """Test Users API"""

    def setUp(self) -> None:
        self.admin = create_test_admin_user()
        self.user = create_test_user()

    def _set_password_hash(
        self, user: User, password_hash: str, client=None, override: bool | None = None
    ):
        data: dict[str, str | bool] = {"password": password_hash}
        if override is not None:
            data["override"] = override
        return (client or self.client).post(
            reverse("authentik_api:user-set-password-hash", kwargs={"pk": user.pk}),
            data=data,
        )

    def _assert_password_hash_set(
        self, user: User, password: str, password_hash: str, response
    ) -> None:
        self.assertEqual(response.status_code, 204, response.data)
        user.refresh_from_db()
        self.assertEqual(user.password, password_hash)
        self.assertTrue(check_password(password, user.password))

    def _assert_password_hash_rejected(
        self,
        user: User,
        original_password_hash: str,
        response,
        errors: str | list[str] | None = INVALID_PASSWORD_HASH_ERROR,
    ) -> None:
        self.assertEqual(response.status_code, 400)
        if errors is not None:
            if isinstance(errors, str):
                errors = [errors]
            self.assertJSONEqual(response.content, {"password": errors})
        user.refresh_from_db()
        self.assertEqual(user.password, original_password_hash)

    def test_filter_type(self):
        """Test API filtering by type"""
        self.client.force_login(self.admin)
        path = generate_id()
        internal = create_test_user(path=path)
        external = create_test_user(path=path, type=UserTypes.EXTERNAL)
        service_account = create_test_user(path=path, type=UserTypes.SERVICE_ACCOUNT)
        for types, expected in (
            ([UserTypes.EXTERNAL], [external]),
            ([UserTypes.EXTERNAL, UserTypes.SERVICE_ACCOUNT], [external, service_account]),
            ([UserTypes.INTERNAL, UserTypes.EXTERNAL], [internal, external]),
        ):
            with self.subTest(types=types):
                response = self.client.get(
                    reverse("authentik_api:user-list"),
                    data={"path": path, "type": types},
                )
                self.assertEqual(response.status_code, 200)
                body = loads(response.content)
                self.assertCountEqual(
                    [user["pk"] for user in body["results"]], [user.pk for user in expected]
                )
                self.assertEqual(body["pagination"]["count"], len(expected))

    def test_password_dates_do_not_add_queries_per_user(self):
        """Listing more password dates does not query each user's device separately."""
        self.client.force_login(self.admin)
        path = generate_id()
        url = reverse("authentik_api:user-list")
        counts = []
        for size in (1, 5):
            for _ in range(size):
                create_test_user(path=path)
            self.client.get(url, data={"path": path})
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(url, data={"path": path})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(
                all(user["password_change_date"] for user in response.json()["results"])
            )
            counts.append(
                sum(
                    'FROM "authentik_stages_password_passworddevice"' in query["sql"]
                    for query in queries
                )
            )
        self.assertEqual(*counts)

    def test_filter_type_no_distinct(self):
        """Test that filtering by type doesn't make the list and count queries DISTINCT"""
        self.client.force_login(self.admin)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.get(
                reverse("authentik_api:user-list"),
                data={"type": UserTypes.INTERNAL},
            )
        self.assertEqual(response.status_code, 200)
        user_queries = [
            query["sql"]
            for query in queries.captured_queries
            if 'FROM "authentik_core_user"' in query["sql"]
        ]
        for sql in user_queries:
            self.assertNotIn("DISTINCT", sql)
        # The paginator counts the user table directly, not a DISTINCT subquery
        self.assertTrue(
            any(
                sql.startswith('SELECT COUNT(*) AS "__count" FROM "authentik_core_user"')
                for sql in user_queries
            )
        )

    def test_filter_type_with_groups(self):
        """Test filtering by type together with a to-many filter returns each user once"""
        self.client.force_login(self.admin)
        group_a = Group.objects.create(name=generate_id())
        group_b = Group.objects.create(name=generate_id())
        user = create_test_user(type=UserTypes.EXTERNAL)
        user.groups.add(group_a, group_b)
        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={
                "type": UserTypes.EXTERNAL,
                "groups_by_pk": [str(group_a.pk), str(group_b.pk)],
            },
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content)
        self.assertEqual([result["pk"] for result in body["results"]], [user.pk])
        self.assertEqual(body["pagination"]["count"], 1)

    def test_filter_is_superuser(self):
        """Test API filtering by superuser status"""
        User.objects.all().delete()
        admin = create_test_admin_user()
        self.client.force_login(admin)
        # Test superuser
        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={
                "is_superuser": True,
            },
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content)
        self.assertEqual(len(body["results"]), 1)
        self.assertEqual(body["results"][0]["username"], admin.username)
        # Test non-superuser
        user = create_test_user()
        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={
                "is_superuser": False,
            },
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content)
        self.assertEqual(len(body["results"]), 1, body)
        self.assertEqual(body["results"][0]["username"], user.username)

    def _create_superuser_hierarchy(self) -> dict[int, bool]:
        """Create users with direct, inherited and no superuser status, and return the
        expected is_superuser value for each of them"""
        superuser_group = Group.objects.create(name=generate_id(), is_superuser=True)
        child = Group.objects.create(name=generate_id())
        child.parents.add(superuser_group)
        grandchild = Group.objects.create(name=generate_id())
        grandchild.parents.add(child)
        parent = Group.objects.create(name=generate_id())
        non_superuser_child = Group.objects.create(name=generate_id())
        non_superuser_child.parents.add(parent)

        direct = create_test_user()
        superuser_group.users.add(direct)
        via_child = create_test_user()
        child.users.add(via_child)
        via_grandchild = create_test_user()
        grandchild.users.add(via_grandchild)
        via_non_superuser_child = create_test_user()
        non_superuser_child.users.add(via_non_superuser_child)
        no_groups = create_test_user()
        return {
            direct.pk: True,
            via_child.pk: True,
            via_grandchild.pk: True,
            via_non_superuser_child.pk: False,
            no_groups.pk: False,
        }

    def test_list_is_superuser(self):
        """Test is_superuser in the user list and detail for direct and inherited superuser
        group membership"""
        expected = self._create_superuser_hierarchy()
        self.client.force_login(self.admin)
        response = self.client.get(reverse("authentik_api:user-list"), {"page_size": 100})
        self.assertEqual(response.status_code, 200)
        listed = {user["pk"]: user["is_superuser"] for user in loads(response.content)["results"]}
        for pk, is_superuser in expected.items():
            self.assertEqual(User.objects.get(pk=pk).is_superuser, is_superuser, pk)
            self.assertEqual(listed[pk], is_superuser, pk)
            response = self.client.get(reverse("authentik_api:user-detail", kwargs={"pk": pk}))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(loads(response.content)["is_superuser"], is_superuser, pk)

    def test_list_is_superuser_query_count(self):
        """Test is_superuser in the user list doesn't add group queries per user"""

        def group_queries(ctx: CaptureQueriesContext) -> int:
            return len([q for q in ctx.captured_queries if "authentik_core_group" in q["sql"]])

        self._create_superuser_hierarchy()
        self.client.force_login(self.admin)
        url = reverse("authentik_api:user-list")
        with CaptureQueriesContext(connection) as before:
            self.assertEqual(self.client.get(url).status_code, 200)
        self._create_superuser_hierarchy()
        with CaptureQueriesContext(connection) as after:
            self.assertEqual(self.client.get(url).status_code, 200)
        self.assertEqual(group_queries(after), group_queries(before))

    def test_list_with_groups(self):
        """Test listing with groups"""
        self.client.force_login(self.admin)
        response = self.client.get(reverse("authentik_api:user-list"), {"include_groups": "true"})
        self.assertEqual(response.status_code, 200)

    def test_recovery_no_flow(self):
        """Test user recovery link (no recovery flow set)"""
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-recovery", kwargs={"pk": self.user.pk})
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(response.content, {"non_field_errors": "No recovery flow set."})

    def test_set_type(self):
        """Test type set"""
        self.client.force_login(self.admin)
        response = self.client.patch(
            reverse("authentik_api:user-detail", kwargs={"pk": self.admin.pk}),
            data={"type": UserTypes.INTERNAL_SERVICE_ACCOUNT},
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"type": ["Can't change internal service account to other user type."]},
        )

    def test_set_password(self):
        """Test Direct password set"""
        self.client.force_login(self.admin)
        new_pw = generate_key()
        response = self.client.post(
            reverse("authentik_api:user-set-password", kwargs={"pk": self.admin.pk}),
            data={"password": new_pw},
        )
        self.assertEqual(response.status_code, 204)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password(new_pw))

    def test_set_password_blank(self):
        """Test Direct password set"""
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-set-password", kwargs={"pk": self.admin.pk}),
            data={"password": ""},
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(response.content, {"password": ["This field may not be blank."]})

    def test_set_password_hash(self):
        """Test setting a user's password from a current hash."""
        self.client.force_login(self.admin)
        password = generate_key()
        password_hash = make_password(password)
        response = self._set_password_hash(self.user, password_hash)

        self._assert_password_hash_set(self.user, password, password_hash, response)

    def test_set_password_hash_invalid(self):
        """Test invalid password hashes are rejected."""
        self.client.force_login(self.admin)
        response = self._set_password_hash(self.user, INVALID_PASSWORD_HASH)

        self._assert_password_hash_rejected(self.user, self.user.password, response)

    def _noncurrent_pbkdf2_hash(self, password: str, salt: str | None = None) -> str:
        hasher = PBKDF2PasswordHasher()
        hasher.iterations -= 1
        return hasher.encode(password, salt or hasher.salt())

    def test_set_password_hash_override(self):
        """Test override imports a non-current hash, but not an invalid one."""
        self.client.force_login(self.admin)
        original_password = self.user.password
        password = generate_key()
        password_hash = self._noncurrent_pbkdf2_hash(password, "salt")

        response = self._set_password_hash(self.user, password_hash)
        errors = response.json()["password"]
        self._assert_password_hash_rejected(self.user, original_password, response, errors=errors)
        self.assertEqual(len(errors), 2)
        self.assertTrue(all("override" in error for error in errors))

        response = self._set_password_hash(self.user, password_hash, override=True)
        self._assert_password_hash_set(self.user, password, password_hash, response)
        self.assertTrue(
            Event.objects.filter(
                action=EventAction.PASSWORD_SET,
                user__pk=self.user.pk,
                context__hasher_defaults_overridden=True,
            ).exists()
        )

        response = self._set_password_hash(self.user, INVALID_PASSWORD_HASH, override=True)
        self._assert_password_hash_rejected(self.user, password_hash, response)

    def test_recovery(self):
        """Test user recovery link"""
        flow = create_test_flow(
            FlowDesignation.RECOVERY,
            authentication=FlowAuthenticationRequirement.REQUIRE_UNAUTHENTICATED,
        )
        brand: Brand = create_test_brand()
        brand.flow_recovery = flow
        brand.save()
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-recovery", kwargs={"pk": self.user.pk})
        )
        self.assertEqual(response.status_code, 200)

    def test_recovery_require_token(self):
        """Test user recovery link for a flow that requires a flow token"""
        flow = create_test_flow(
            FlowDesignation.RECOVERY,
            authentication=FlowAuthenticationRequirement.REQUIRE_TOKEN,
        )
        brand: Brand = create_test_brand()
        brand.flow_recovery = flow
        brand.save()
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-recovery", kwargs={"pk": self.user.pk})
        )
        self.assertEqual(response.status_code, 200)

    def test_recovery_duration(self):
        """Test user recovery token duration"""
        Token.objects.all().delete()
        flow = create_test_flow(
            FlowDesignation.RECOVERY,
            authentication=FlowAuthenticationRequirement.REQUIRE_UNAUTHENTICATED,
        )
        brand: Brand = create_test_brand()
        brand.flow_recovery = flow
        brand.save()
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-recovery", kwargs={"pk": self.user.pk}),
            data={"token_duration": "days=33"},
        )
        self.assertEqual(response.status_code, 200)
        expires = Token.objects.first().expires
        expected_expires = now() + timedelta(days=33)
        self.assertTrue(timedelta(minutes=-1) < expected_expires - expires < timedelta(minutes=1))

    def test_recovery_duration_update(self):
        """Test user recovery token duration update"""
        Token.objects.all().delete()
        flow = create_test_flow(
            FlowDesignation.RECOVERY,
            authentication=FlowAuthenticationRequirement.REQUIRE_UNAUTHENTICATED,
        )
        brand: Brand = create_test_brand()
        brand.flow_recovery = flow
        brand.save()
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-recovery", kwargs={"pk": self.user.pk}),
            data={"token_duration": "days=33"},
        )
        self.assertEqual(response.status_code, 200)
        expires = Token.objects.first().expires
        expected_expires = now() + timedelta(days=33)
        self.assertTrue(timedelta(minutes=-1) < expected_expires - expires < timedelta(minutes=1))
        response = self.client.post(
            reverse("authentik_api:user-recovery", kwargs={"pk": self.user.pk}),
            data={"token_duration": "days=66"},
        )
        expires = Token.objects.first().expires
        expected_expires = now() + timedelta(days=66)
        self.assertTrue(timedelta(minutes=-1) < expected_expires - expires < timedelta(minutes=1))

    def test_recovery_expired_token(self):
        """Test user recovery link when the previous token expired but wasn't cleaned up"""
        Token.objects.all().delete()
        flow = create_test_flow(
            FlowDesignation.RECOVERY,
            authentication=FlowAuthenticationRequirement.REQUIRE_UNAUTHENTICATED,
        )
        brand: Brand = create_test_brand()
        brand.flow_recovery = flow
        brand.save()
        self.client.force_login(self.admin)
        url = reverse("authentik_api:user-recovery", kwargs={"pk": self.user.pk})
        identifier = f"{self.user.uid}-password-reset"

        response = self.client.post(url)
        self.assertEqual(response.status_code, 200)
        key = Token.objects.get(identifier=identifier).key

        # A token that hasn't expired keeps its key, so links already sent keep working
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Token.objects.get(identifier=identifier).key, key)

        # An expired token is replaced with a new one
        Token.objects.filter(identifier=identifier).update(expires=now() - timedelta(minutes=1))
        response = self.client.post(url)
        self.assertEqual(response.status_code, 200)
        token = Token.objects.get(identifier=identifier)
        self.assertFalse(token.is_expired)
        self.assertNotEqual(token.key, key)

    def test_recovery_email_no_flow(self):
        """Test user recovery link (no recovery flow set)"""
        self.client.force_login(self.admin)
        self.user.email = ""
        self.user.save()
        stage = EmailStage.objects.create(name="email")
        response = self.client.post(
            reverse("authentik_api:user-recovery-email", kwargs={"pk": self.user.pk}),
            data={"email_stage": stage.pk},
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content, {"non_field_errors": "User does not have an email address set."}
        )
        self.user.email = "foo@bar.baz"
        self.user.save()
        response = self.client.post(
            reverse("authentik_api:user-recovery-email", kwargs={"pk": self.user.pk}),
            data={"email_stage": stage.pk},
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(response.content, {"non_field_errors": "No recovery flow set."})

    def test_recovery_email_no_stage(self):
        """Test user recovery link (no email stage)"""
        self.user.email = "foo@bar.baz"
        self.user.save()
        flow = create_test_flow(designation=FlowDesignation.RECOVERY)
        brand: Brand = create_test_brand()
        brand.flow_recovery = flow
        brand.save()
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-recovery-email", kwargs={"pk": self.user.pk})
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(response.content, {"email_stage": ["This field is required."]})

    def test_recovery_email(self):
        """Test user recovery link"""
        self.user.email = "foo@bar.baz"
        self.user.save()
        flow = create_test_flow(FlowDesignation.RECOVERY)
        brand: Brand = create_test_brand()
        brand.flow_recovery = flow
        brand.save()

        stage = EmailStage.objects.create(name="email")

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse(
                "authentik_api:user-recovery-email",
                kwargs={"pk": self.user.pk},
            ),
            data={"email_stage": stage.pk},
        )
        self.assertEqual(response.status_code, 204)

    def test_service_account(self):
        """Service account creation"""
        self.client.force_login(self.admin)
        response = self.client.post(reverse("authentik_api:user-service-account"))
        self.assertEqual(response.status_code, 400)
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 200)

        user_filter = User.objects.filter(
            username="test-sa",
            type=UserTypes.SERVICE_ACCOUNT,
            attributes={USER_ATTRIBUTE_TOKEN_EXPIRING: True},
        )
        self.assertTrue(user_filter.exists())
        user: User = user_filter.first()
        self.assertFalse(user.has_usable_password())

        token_filter = Token.objects.filter(user=user)
        self.assertTrue(token_filter.exists())
        self.assertTrue(token_filter.first().expiring)

    def test_service_account_set_password_hash(self):
        """Service account password hash can be set through the API."""
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "create_group": False,
            },
        )
        self.assertEqual(response.status_code, 200, response.data)
        body = loads(response.content)

        user = User.objects.get(pk=body["user_pk"])
        self.assertEqual(user.type, UserTypes.SERVICE_ACCOUNT)
        self.assertFalse(user.has_usable_password())

        password = generate_key()
        password_hash = make_password(password)
        response = self._set_password_hash(user, password_hash)

        self._assert_password_hash_set(user, password, password_hash, response)

    def test_service_account_no_expire(self):
        """Service account creation without token expiration"""
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "create_group": True,
                "expiring": False,
            },
        )
        self.assertEqual(response.status_code, 200)

        user_filter = User.objects.filter(
            username="test-sa",
            type=UserTypes.SERVICE_ACCOUNT,
            attributes={USER_ATTRIBUTE_TOKEN_EXPIRING: False},
        )
        self.assertTrue(user_filter.exists())
        user: User = user_filter.first()
        self.assertFalse(user.has_usable_password())

        token_filter = Token.objects.filter(user=user)
        self.assertTrue(token_filter.exists())
        self.assertFalse(token_filter.first().expiring)

    def test_service_account_with_custom_expire(self):
        """Service account creation with custom token expiration date"""
        self.client.force_login(self.admin)
        expire_on = datetime(2050, 11, 11, 11, 11, 11).astimezone()
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "create_group": True,
                "expires": expire_on.isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200)

        user_filter = User.objects.filter(
            username="test-sa",
            type=UserTypes.SERVICE_ACCOUNT,
            attributes={USER_ATTRIBUTE_TOKEN_EXPIRING: True},
        )
        self.assertTrue(user_filter.exists())
        user: User = user_filter.first()
        self.assertFalse(user.has_usable_password())

        token_filter = Token.objects.filter(user=user)
        self.assertTrue(token_filter.exists())
        token = token_filter.first()
        self.assertTrue(token.expiring)
        self.assertEqual(token.expires, expire_on)

    def test_service_account_invalid(self):
        """Service account creation (twice with same name, expect error)"""
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 200)

        user_filter = User.objects.filter(
            username="test-sa",
            type=UserTypes.SERVICE_ACCOUNT,
            attributes={USER_ATTRIBUTE_TOKEN_EXPIRING: True},
        )
        self.assertTrue(user_filter.exists())
        user: User = user_filter.first()
        self.assertFalse(user.has_usable_password())

        token_filter = Token.objects.filter(user=user)
        self.assertTrue(token_filter.exists())
        self.assertTrue(token_filter.first().expiring)

        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 400)

    def test_paths(self):
        """Test path"""
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("authentik_api:user-paths"),
        )
        self.assertEqual(response.status_code, 200)
        expected = list(
            User.objects.all()
            .values("path")
            .distinct()
            .order_by("path")
            .values_list("path", flat=True)
        )
        self.assertJSONEqual(response.content.decode(), {"paths": expected})

    def test_path_startswith(self):
        """Test path_startswith, which must not match sibling paths sharing a prefix"""
        root = generate_id(20)
        exact = create_test_user(path=f"{root}/group1")
        nested = create_test_user(path=f"{root}/group1/sub")
        sibling = create_test_user(path=f"{root}/group11")

        self.client.force_login(self.admin)
        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={"path_startswith": f"{root}/group1"},
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content)
        pks = [r["pk"] for r in body["results"]]
        self.assertCountEqual(pks, [exact.pk, nested.pk])
        self.assertNotIn(sibling.pk, pks)

        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={"path_startswith": root},
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content)
        pks = [r["pk"] for r in body["results"]]
        self.assertCountEqual(pks, [exact.pk, nested.pk, sibling.pk])

    def test_path_valid(self):
        """Test path"""
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-list"),
            data={"name": generate_id(), "username": generate_id(), "groups": [], "path": "foo"},
        )
        self.assertEqual(response.status_code, 201)

    def test_path_invalid(self):
        """Test path (invalid)"""
        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-list"),
            data={"name": generate_id(), "username": generate_id(), "groups": [], "path": "/foo"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(), {"path": ["No leading or trailing slashes allowed."]}
        )

        self.client.force_login(self.admin)
        response = self.client.post(
            reverse("authentik_api:user-list"),
            data={"name": generate_id(), "username": generate_id(), "groups": [], "path": ""},
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(response.content.decode(), {"path": ["This field may not be blank."]})

        response = self.client.post(
            reverse("authentik_api:user-list"),
            data={"name": generate_id(), "username": generate_id(), "groups": [], "path": "foo/"},
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(), {"path": ["No leading or trailing slashes allowed."]}
        )

        response = self.client.post(
            reverse("authentik_api:user-list"),
            data={
                "name": generate_id(),
                "username": generate_id(),
                "groups": [],
                "path": "fos//o",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content.decode(), {"path": ["No empty segments in user path allowed."]}
        )

    def test_me(self):
        """Test user's me endpoint"""
        self.client.force_login(self.admin)
        response = self.client.get(reverse("authentik_api:user-me"))
        self.assertEqual(response.status_code, 200)

    def test_session_delete(self):
        """Ensure sessions are deleted when a user is deactivated"""
        user = create_test_admin_user()
        session_id = generate_id()
        session = Session.objects.create(
            session_key=session_id,
            last_ip="255.255.255.255",
            last_user_agent="",
        )
        AuthenticatedSession.objects.create(
            session=session,
            user=user,
        )

        self.client.force_login(self.admin)
        response = self.client.patch(
            reverse("authentik_api:user-detail", kwargs={"pk": user.pk}),
            data={
                "is_active": False,
            },
        )
        self.assertEqual(response.status_code, 200)

        self.assertFalse(Session.objects.filter(session_key=session_id).exists())
        self.assertFalse(
            AuthenticatedSession.objects.filter(session__session_key=session_id).exists()
        )

    def test_session_delete_put(self):
        """Ensure sessions are deleted when a user is deactivated via PUT"""
        user = create_test_admin_user()
        session = create_test_session(user)
        session_id = session.session.session_key

        self.client.force_login(self.admin)
        response = self.client.put(
            reverse("authentik_api:user-detail", kwargs={"pk": user.pk}),
            data={
                "username": user.username,
                "name": user.name,
                "is_active": False,
            },
        )
        self.assertEqual(response.status_code, 200)

        self.assertFalse(Session.objects.filter(session_key=session_id).exists())
        self.assertFalse(
            AuthenticatedSession.objects.filter(session__session_key=session_id).exists()
        )

    def test_sort_by_last_updated(self):
        """Test API sorting by last_updated"""
        User.objects.all().delete()
        admin = create_test_admin_user()
        self.client.force_login(admin)

        user = create_test_user()
        admin.first_name = "Sample change"
        admin.last_name = "To trigger an update"
        admin.save()

        # Ascending
        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={
                "ordering": "last_updated",
            },
        )
        self.assertEqual(response.status_code, 200)

        body = loads(response.content)
        self.assertEqual(len(body["results"]), 2)
        self.assertEqual(body["results"][0]["pk"], user.pk)

        # Descending
        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={
                "ordering": "-last_updated",
            },
        )
        self.assertEqual(response.status_code, 200)

        body = loads(response.content)
        self.assertEqual(len(body["results"]), 2)
        self.assertEqual(body["results"][0]["pk"], admin.pk)

    def test_sort_by_date_joined(self):
        """Test API sorting by date_joined"""
        User.objects.all().delete()
        admin = create_test_admin_user()
        self.client.force_login(admin)

        user = create_test_user()

        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={
                "ordering": "date_joined",
            },
        )
        self.assertEqual(response.status_code, 200)

        body = loads(response.content)
        self.assertEqual(len(body["results"]), 2)
        self.assertEqual(body["results"][0]["pk"], admin.pk)

        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={
                "ordering": "-date_joined",
            },
        )
        self.assertEqual(response.status_code, 200)

        body = loads(response.content)
        self.assertEqual(len(body["results"]), 2)
        self.assertEqual(body["results"][0]["pk"], user.pk)

    def test_service_account_validation_empty_username(self):
        """Test service account creation with empty/blank username validation"""
        self.client.force_login(self.admin)

        # Test with empty string
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"name": ["This field may not be blank."]},
        )

        # Test with only whitespace
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "   ",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"name": ["This field may not be blank."]},
        )

        # Test with tab and newline characters
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "\t\n",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"name": ["This field may not be blank."]},
        )

    def test_service_account_validation_valid_username(self):
        """Test service account creation with valid username"""
        self.client.force_login(self.admin)

        # Test with valid username
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "valid-service-account",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 200)

        # Verify response structure
        body = loads(response.content)
        self.assertIn("username", body)
        self.assertIn("user_uid", body)
        self.assertIn("user_pk", body)
        self.assertIn("group_pk", body)  # Should exist since create_group=True
        self.assertIn("token", body)

        # Verify field types
        self.assertEqual(body["username"], "valid-service-account")
        self.assertIsInstance(body["user_pk"], int)
        self.assertIsInstance(body["user_uid"], str)
        self.assertIsInstance(body["token"], str)
        self.assertIsInstance(body["group_pk"], str)

    def test_service_account_validation_without_group(self):
        """Test service account creation without creating a group"""
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "no-group-service-account",
                "create_group": False,
            },
        )
        self.assertEqual(response.status_code, 200)

        body = loads(response.content)
        self.assertIn("username", body)
        self.assertIn("user_uid", body)
        self.assertIn("user_pk", body)
        self.assertIn("token", body)
        # Should NOT have group_pk when create_group=False
        self.assertNotIn("group_pk", body)

    def test_service_account_validation_duplicate_username(self):
        """Test service account creation with duplicate username"""
        self.client.force_login(self.admin)

        # Create first service account
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "duplicate-test",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 200)

        # Attempt to create second with same username
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "duplicate-test",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"name": ["This field must be unique."]},
        )

    def test_service_account_validation_invalid_create_group(self):
        """Test service account creation with invalid create_group field"""
        self.client.force_login(self.admin)

        # Test with string instead of boolean
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "create_group": "invalid",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"create_group": ["Must be a valid boolean."]},
        )

        # Test with number instead of boolean
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "create_group": 123,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"create_group": ["Must be a valid boolean."]},
        )

    def test_service_account_validation_invalid_expiring(self):
        """Test service account creation with invalid expiring field"""
        self.client.force_login(self.admin)

        # Test with string instead of boolean
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "expiring": "invalid",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"expiring": ["Must be a valid boolean."]},
        )

    def test_service_account_validation_invalid_expires(self):
        """Test service account creation with invalid expires field"""
        self.client.force_login(self.admin)

        # Test with invalid datetime string
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "expires": "invalid-datetime",
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {
                "expires": [
                    "Datetime has wrong format. Use one of these formats instead: "
                    "YYYY-MM-DDThh:mm[:ss[.uuuuuu]][+HH:MM|-HH:MM|Z]."
                ]
            },
        )

        # Test with invalid format
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "test-sa",
                "expires": "2024-13-45",  # Invalid month/day
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {
                "expires": [
                    "Datetime has wrong format. Use one of these formats instead: "
                    "YYYY-MM-DDThh:mm[:ss[.uuuuuu]][+HH:MM|-HH:MM|Z]."
                ]
            },
        )

    def test_service_account_validation_multiple_errors(self):
        """Test service account creation with multiple validation errors"""
        self.client.force_login(self.admin)

        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "",  # Empty username
                "create_group": "invalid",  # Invalid boolean
                "expiring": 123,  # Invalid boolean
                "expires": "not-a-date",  # Invalid datetime
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {
                "name": ["This field may not be blank."],
                "create_group": ["Must be a valid boolean."],
                "expiring": ["Must be a valid boolean."],
                "expires": [
                    "Datetime has wrong format. Use one of these formats instead: "
                    "YYYY-MM-DDThh:mm[:ss[.uuuuuu]][+HH:MM|-HH:MM|Z]."
                ],
            },
        )

    def test_service_account_validation_user_friendly_duplicate_error(self):
        """Test that duplicate username returns user-friendly error, not database error"""
        self.client.force_login(self.admin)

        # Create first service account
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "duplicate-username-test",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 200)

        # Attempt to create second with same username
        response = self.client.post(
            reverse("authentik_api:user-service-account"),
            data={
                "name": "duplicate-username-test",
                "create_group": True,
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertJSONEqual(
            response.content,
            {"name": ["This field must be unique."]},
        )

    def test_filter_last_login(self):
        """Test API filtering by last_login"""
        from datetime import timedelta

        from django.utils import timezone

        User.objects.all().delete()
        admin = create_test_admin_user()
        self.client.force_login(admin)

        # Create users with different last_login values
        user_recent = create_test_user()
        user_recent.last_login = timezone.now()
        user_recent.save()

        user_old = create_test_user()
        user_old.last_login = timezone.now() - timedelta(days=400)  # Over 1 year ago
        user_old.save()

        user_never = create_test_user()
        user_never.last_login = None  # Never logged in
        user_never.save()

        # Filter users who logged in before 1 year ago
        one_year_ago = (timezone.now() - timedelta(days=365)).isoformat()
        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={"last_login__lt": one_year_ago},
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content)
        self.assertEqual(len(body["results"]), 1)
        self.assertEqual(body["results"][0]["pk"], user_old.pk)

        # Filter users who have never logged in
        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={"last_login__isnull": True},
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content)
        # Should include user_never and admin (who hasn't logged in via the app)
        pks = [r["pk"] for r in body["results"]]
        self.assertIn(user_never.pk, pks)

    def test_sort_by_last_login(self):
        """Test API sorting by last_login"""
        from datetime import timedelta

        from django.utils import timezone

        User.objects.all().delete()
        admin = create_test_admin_user()
        self.client.force_login(admin)

        user1 = create_test_user()
        user1.last_login = timezone.now() - timedelta(days=10)
        user1.save()

        user2 = create_test_user()
        user2.last_login = timezone.now() - timedelta(days=5)
        user2.save()

        # Ascending order (oldest first)
        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={"ordering": "last_login"},
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content)
        # Users with null last_login come first, then user1 (older), then user2 (newer)
        self.assertEqual(len(body["results"]), 3)

        # Descending order (newest first)
        response = self.client.get(
            reverse("authentik_api:user-list"),
            data={"ordering": "-last_login"},
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content)
        # user2 should come before user1 (more recent login)
        pks = [r["pk"] for r in body["results"]]
        self.assertIn(user1.pk, pks)
        self.assertIn(user2.pk, pks)
        # Verify user2 comes before user1 in descending order
        self.assertLess(pks.index(user2.pk), pks.index(user1.pk))


class TestUsersAPIGroupRoleValidation(APITestCase):
    """Test that the users API enforces group and role permission checks."""

    def setUp(self) -> None:
        self.actor = create_test_user()
        self.target = create_test_user()

    def _patch(self, data: dict):
        self.client.force_login(self.actor)
        return self.client.patch(
            reverse("authentik_api:user-detail", kwargs={"pk": self.target.pk}),
            data=data,
            content_type="application/json",
        )

    def test_patch_superuser_group_no_perm(self):
        """Assigning a superuser group without enable_group_superuser must be rejected."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        group = Group.objects.create(name=generate_id(), is_superuser=True)
        res = self._patch({"groups": [str(group.pk)]})
        self.assertEqual(res.status_code, 400)

    def test_patch_superuser_group_with_perm(self):
        """Assigning a superuser group with enable_group_superuser must succeed."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        self.actor.assign_perms_to_managed_role("authentik_core.enable_group_superuser")
        group = Group.objects.create(name=generate_id(), is_superuser=True)
        res = self._patch({"groups": [str(group.pk)]})
        self.assertEqual(res.status_code, 200)

    def test_patch_non_superuser_group_no_perm(self):
        """Assigning a non-superuser group without special permission must succeed."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        group = Group.objects.create(name=generate_id(), is_superuser=False)
        res = self._patch({"groups": [str(group.pk)]})
        self.assertEqual(res.status_code, 200)

    def test_patch_existing_superuser_group_no_perm(self):
        """Keeping an existing superuser group membership without the permission must succeed."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        group = Group.objects.create(name=generate_id(), is_superuser=True)
        self.target.groups.add(group)
        res = self._patch({"groups": [str(group.pk)]})
        self.assertEqual(res.status_code, 200)

    def test_patch_role_no_perm(self):
        """Assigning a new role without change_role must be rejected."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        role = Role.objects.create(name=generate_id())
        res = self._patch({"roles": [str(role.pk)]})
        self.assertEqual(res.status_code, 400)

    def test_patch_role_with_perm(self):
        """Assigning a new role with change_role must succeed."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        self.actor.assign_perms_to_managed_role("authentik_rbac.change_role")
        role = Role.objects.create(name=generate_id())
        res = self._patch({"roles": [str(role.pk)]})
        self.assertEqual(res.status_code, 200)

    def test_patch_existing_role_no_perm(self):
        """Keeping an existing role without change_role must succeed."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        role = Role.objects.create(name=generate_id())
        self.target.roles.add(role)
        res = self._patch({"roles": [str(role.pk)]})
        self.assertEqual(res.status_code, 200)

    def test_patch_inherited_superuser_group_no_perm(self):
        """Assigning a group which takes superuser status from its parent without
        enable_group_superuser must be rejected."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        superuser = Group.objects.create(name=generate_id(), is_superuser=True)
        group = Group.objects.create(name=generate_id())
        group.parents.add(superuser)
        res = self._patch({"groups": [str(group.pk)]})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(list(self.target.groups.all()), [])

    def test_patch_inherited_superuser_group_with_perm(self):
        """Assigning a group which takes superuser status from its parent with
        enable_group_superuser must succeed."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        self.actor.assign_perms_to_managed_role("authentik_core.enable_group_superuser")
        superuser = Group.objects.create(name=generate_id(), is_superuser=True)
        group = Group.objects.create(name=generate_id())
        group.parents.add(superuser)
        res = self._patch({"groups": [str(group.pk)]})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(list(self.target.groups.all()), [group])
        self.assertTrue(User.objects.get(pk=self.target.pk).is_superuser)

    def test_patch_inherited_non_superuser_group_no_perm(self):
        """Assigning a group whose parent is not a superuser group without special
        permission must succeed."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        parent = Group.objects.create(name=generate_id())
        group = Group.objects.create(name=generate_id())
        group.parents.add(parent)
        res = self._patch({"groups": [str(group.pk)]})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(list(self.target.groups.all()), [group])
        self.assertFalse(User.objects.get(pk=self.target.pk).is_superuser)

    def test_patch_existing_inherited_superuser_group_no_perm(self):
        """Keeping an existing membership in a group which takes superuser status from its
        parent without the permission must succeed."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.change_user", self.target)
        superuser = Group.objects.create(name=generate_id(), is_superuser=True)
        group = Group.objects.create(name=generate_id())
        group.parents.add(superuser)
        self.target.groups.add(group)
        res = self._patch({"groups": [str(group.pk)]})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(list(self.target.groups.all()), [group])

    def test_create_inherited_superuser_group_no_perm(self):
        """Creating a user in a group which takes superuser status from its parent without
        enable_group_superuser must be rejected."""
        self.actor.assign_perms_to_managed_role("authentik_core.view_user")
        self.actor.assign_perms_to_managed_role("authentik_core.add_user")
        superuser = Group.objects.create(name=generate_id(), is_superuser=True)
        group = Group.objects.create(name=generate_id())
        group.parents.add(superuser)
        self.client.force_login(self.actor)
        res = self.client.post(
            reverse("authentik_api:user-list"),
            data={"username": generate_id(), "name": generate_id(), "groups": [str(group.pk)]},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)
        self.assertEqual(list(group.users.all()), [])
