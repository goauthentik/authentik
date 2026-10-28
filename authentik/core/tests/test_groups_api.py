"""Test Groups API"""

from django.db.models.signals import post_init
from django.urls.base import reverse
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory, APITestCase

from authentik.core.api.groups import GroupSerializer, GroupViewSet, PartialUserSerializer
from authentik.core.models import Group, User
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.lib.generators import generate_id


class TestGroupsAPI(APITestCase):
    """Test Groups API"""

    def setUp(self) -> None:
        self.login_user = create_test_user()
        self.user = create_test_user()

    def test_list_with_users(self):
        """Test listing with users"""
        admin = create_test_admin_user()
        self.client.force_login(admin)
        response = self.client.get(reverse("authentik_api:group-list"), {"include_users": "true"})
        self.assertEqual(response.status_code, 200)

    def test_list_without_users_includes_user_pks(self):
        """Test listing without users_obj still includes user PKs."""
        admin = create_test_admin_user()
        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)
        self.client.force_login(admin)

        response = self.client.get(
            reverse("authentik_api:group-list"),
            {"include_users": "false", "name": group.name},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data["results"]), 1)
        self.assertEqual(response.data["results"][0]["users"], [self.user.pk])
        self.assertIsNone(response.data["results"][0]["users_obj"])

    def test_list_without_users_unpaginated_includes_user_pks(self):
        """Test unpaginated listing without users_obj still includes user PKs."""
        admin = create_test_admin_user()
        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)
        self.client.force_login(admin)

        pagination_class = GroupViewSet.pagination_class
        GroupViewSet.pagination_class = None
        try:
            response = self.client.get(
                reverse("authentik_api:group-list"),
                {"include_users": "false", "name": group.name},
            )
        finally:
            GroupViewSet.pagination_class = pagination_class

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["users"], [self.user.pk])
        self.assertIsNone(response.data[0]["users_obj"])

    def test_list_without_users_batches_user_pks(self):
        """Test include_users=false uses batched raw user PKs for serialization."""
        users = [self.user, create_test_user()]
        groups = [Group.objects.create(name=generate_id()) for _ in range(3)]
        for group in groups:
            group.users.add(*users)
        groups = list(
            Group.objects.filter(pk__in=[group.pk for group in groups])
            .prefetch_related("roles", "parents", "children")
            .order_by("name")
        )

        view = GroupViewSet()
        with self.assertNumQueries(1):
            view._attach_user_pk_lists(groups)

        request = Request(APIRequestFactory().get("/", {"include_users": "false"}))
        with self.assertNumQueries(0):
            data = GroupSerializer(groups, many=True, context={"request": request}).data

        user_pks = [user.pk for user in users]
        for group_data in data:
            self.assertCountEqual(group_data["users"], user_pks)
            self.assertIsNone(group_data["users_obj"])

    def test_list_with_users_serializes_each_member_once(self):
        """users_obj is built from exactly two queries per page"""
        users = [create_test_user() for _ in range(3)]
        groups = [Group.objects.create(name=generate_id()) for _ in range(4)]
        for group in groups:
            group.users.add(*users)
        groups = list(
            Group.objects.filter(pk__in=[group.pk for group in groups])
            .prefetch_related("roles", "parents", "children")
            .order_by("name")
        )

        view = GroupViewSet()
        view.request = Request(APIRequestFactory().get("/", {"include_users": "true"}))
        view.format_kwarg = None
        view.action = "list"

        with self.assertNumQueries(1):
            memberships = view._load_memberships(groups)
        with self.assertNumQueries(1):
            view._attach_user_pk_lists(groups, memberships)
            view._attach_users_obj(groups, memberships)
        with self.assertNumQueries(0):
            data = GroupSerializer(groups, many=True, context={"request": view.request}).data

        expected_users = [user.pk for user in users]
        expected_users_obj = [PartialUserSerializer(user).data for user in users]
        for group_data in data:
            self.assertEqual(group_data["users"], expected_users)
            self.assertEqual(group_data["users_obj"], expected_users_obj)

    def test_list_with_users_shares_one_representation_per_member(self):
        """A member shared between groups is only serialized once"""
        group1 = Group.objects.create(name=generate_id())
        group2 = Group.objects.create(name=generate_id())
        group1.users.add(self.user)
        group2.users.add(self.user)

        view = GroupViewSet()
        view.request = Request(APIRequestFactory().get("/", {"include_users": "true"}))
        view.format_kwarg = None
        view.action = "list"
        memberships = view._load_memberships([group1, group2])
        view._attach_users_obj([group1, group2], memberships)

        self.assertIs(group1._users_obj[0], group2._users_obj[0])

    def test_list_with_users_matches_direct_serialization(self):
        """The batched payload is identical to what the plain serializer produces."""
        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)
        self.client.force_login(create_test_admin_user())

        response = self.client.get(
            reverse("authentik_api:group-list"),
            {"include_users": "true", "name": group.name},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["results"][0]["users_obj"],
            [PartialUserSerializer(self.user).data],
        )

    def test_retrieve_with_users(self):
        """Test retrieve with users"""
        admin = create_test_admin_user()
        group = Group.objects.create(name=generate_id())
        self.client.force_login(admin)
        response = self.client.get(
            reverse("authentik_api:group-detail", kwargs={"pk": group.pk}),
            {"include_users": "true"},
        )
        self.assertEqual(response.status_code, 200)

    def test_add_user(self):
        """Test add_user"""
        group = Group.objects.create(name=generate_id())
        self.login_user.assign_perms_to_managed_role("authentik_core.add_user_to_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.view_user")
        self.client.force_login(self.login_user)
        res = self.client.post(
            reverse("authentik_api:group-add-user", kwargs={"pk": group.pk}),
            data={
                "pk": self.user.pk,
            },
        )
        self.assertEqual(res.status_code, 204)
        group.refresh_from_db()
        self.assertEqual(list(group.users.all()), [self.user])

    def test_add_user_404(self):
        """Test add_user"""
        group = Group.objects.create(name=generate_id())
        self.login_user.assign_perms_to_managed_role("authentik_core.add_user_to_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.view_user")
        self.client.force_login(self.login_user)
        res = self.client.post(
            reverse("authentik_api:group-add-user", kwargs={"pk": group.pk}),
            data={
                "pk": self.user.pk + 3,
            },
        )
        self.assertEqual(res.status_code, 404)

    def test_remove_user(self):
        """Test remove_user"""
        group = Group.objects.create(name=generate_id())
        self.login_user.assign_perms_to_managed_role("authentik_core.remove_user_from_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.view_user")
        group.users.add(self.user)
        self.client.force_login(self.login_user)
        res = self.client.post(
            reverse("authentik_api:group-remove-user", kwargs={"pk": group.pk}),
            data={
                "pk": self.user.pk,
            },
        )
        self.assertEqual(res.status_code, 204)
        group.refresh_from_db()
        self.assertEqual(list(group.users.all()), [])

    def test_remove_user_404(self):
        """Test remove_user"""
        group = Group.objects.create(name=generate_id())
        self.login_user.assign_perms_to_managed_role("authentik_core.remove_user_from_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.view_user")
        group.users.add(self.user)
        self.client.force_login(self.login_user)
        res = self.client.post(
            reverse("authentik_api:group-remove-user", kwargs={"pk": group.pk}),
            data={
                "pk": self.user.pk + 3,
            },
        )
        self.assertEqual(res.status_code, 404)

    def test_membership_actions_dont_load_members(self):
        """Test that add_user and remove_user don't load the group's other members"""
        group = Group.objects.create(name=generate_id())
        members = [create_test_user() for _ in range(5)]
        group.users.add(*members)
        self.login_user.assign_perms_to_managed_role("authentik_core.add_user_to_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.remove_user_from_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.view_user")
        self.client.force_login(self.login_user)

        loaded = set()

        def record(sender, instance: User, **_):
            loaded.add(instance.pk)

        post_init.connect(record, sender=User)
        try:
            for action in ("add-user", "remove-user"):
                res = self.client.post(
                    reverse(f"authentik_api:group-{action}", kwargs={"pk": group.pk}),
                    data={"pk": self.user.pk},
                )
                self.assertEqual(res.status_code, 204)
        finally:
            post_init.disconnect(record, sender=User)
        self.assertFalse(loaded & {member.pk for member in members})

    def test_superuser_no_perm(self):
        """Test creating a superuser group without permission"""
        self.login_user.assign_perms_to_managed_role("authentik_core.add_group")
        self.client.force_login(self.login_user)
        res = self.client.post(
            reverse("authentik_api:group-list"),
            data={"name": generate_id(), "is_superuser": True},
        )
        self.assertEqual(res.status_code, 400)
        self.assertJSONEqual(
            res.content,
            {"is_superuser": ["User does not have permission to set superuser status to True."]},
        )

    def test_superuser_no_perm_no_superuser(self):
        """Test creating a group without permission and without superuser flag"""
        self.login_user.assign_perms_to_managed_role("authentik_core.add_group")
        self.client.force_login(self.login_user)
        res = self.client.post(
            reverse("authentik_api:group-list"),
            data={"name": generate_id(), "is_superuser": False},
        )
        self.assertEqual(res.status_code, 201)

    def test_superuser_update_no_perm(self):
        """Test updating a superuser group without permission"""
        group = Group.objects.create(name=generate_id(), is_superuser=True)
        self.login_user.assign_perms_to_managed_role("authentik_core.view_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.change_group", group)
        self.client.force_login(self.login_user)
        res = self.client.patch(
            reverse("authentik_api:group-detail", kwargs={"pk": group.pk}),
            data={"is_superuser": False},
        )
        self.assertEqual(res.status_code, 400)
        self.assertJSONEqual(
            res.content,
            {"is_superuser": ["User does not have permission to set superuser status to False."]},
        )

    def test_superuser_update_no_change(self):
        """Test updating a superuser group without permission
        and without changing the superuser status"""
        group = Group.objects.create(name=generate_id(), is_superuser=True)
        self.login_user.assign_perms_to_managed_role("authentik_core.view_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.change_group", group)
        self.client.force_login(self.login_user)
        res = self.client.patch(
            reverse("authentik_api:group-detail", kwargs={"pk": group.pk}),
            data={"name": generate_id(), "is_superuser": True},
        )
        self.assertEqual(res.status_code, 200)

    def test_superuser_create(self):
        """Test creating a superuser group with permission"""
        self.login_user.assign_perms_to_managed_role("authentik_core.add_group")
        self.login_user.assign_perms_to_managed_role("authentik_core.enable_group_superuser")
        self.client.force_login(self.login_user)
        res = self.client.post(
            reverse("authentik_api:group-list"),
            data={"name": generate_id(), "is_superuser": True},
        )
        self.assertEqual(res.status_code, 201)

    def test_patch_users_no_perm(self):
        """PATCH group with new users without add_user_to_group must be rejected."""
        group = Group.objects.create(name=generate_id())
        self.login_user.assign_perms_to_managed_role("authentik_core.view_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.change_group", group)
        self.client.force_login(self.login_user)
        res = self.client.patch(
            reverse("authentik_api:group-detail", kwargs={"pk": group.pk}),
            data={"users": [self.user.pk]},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 400)

    def test_patch_users_with_global_perm(self):
        """PATCH group with new users with global add_user_to_group must succeed."""
        group = Group.objects.create(name=generate_id())
        self.login_user.assign_perms_to_managed_role("authentik_core.view_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.change_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.add_user_to_group")
        self.client.force_login(self.login_user)
        res = self.client.patch(
            reverse("authentik_api:group-detail", kwargs={"pk": group.pk}),
            data={"users": [self.user.pk]},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)

    def test_patch_users_with_obj_perm(self):
        """PATCH group with new users with object-level add_user_to_group must succeed."""
        group = Group.objects.create(name=generate_id())
        self.login_user.assign_perms_to_managed_role("authentik_core.view_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.change_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.add_user_to_group", group)
        self.client.force_login(self.login_user)
        res = self.client.patch(
            reverse("authentik_api:group-detail", kwargs={"pk": group.pk}),
            data={"users": [self.user.pk]},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)

    def test_patch_existing_users_no_perm(self):
        """PATCH group keeping existing membership without add_user_to_group must succeed."""
        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)
        self.login_user.assign_perms_to_managed_role("authentik_core.view_group", group)
        self.login_user.assign_perms_to_managed_role("authentik_core.change_group", group)
        self.client.force_login(self.login_user)
        res = self.client.patch(
            reverse("authentik_api:group-detail", kwargs={"pk": group.pk}),
            data={"users": [self.user.pk]},
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
