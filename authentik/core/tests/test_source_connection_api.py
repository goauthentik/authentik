"""Test source connection API"""

from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.models import Group
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.lib.generators import generate_id
from authentik.sources.ldap.models import (
    GroupLDAPSourceConnection,
    LDAPSource,
    UserLDAPSourceConnection,
)


class TestSourceConnectionAPI(APITestCase):
    """Test source connection API"""

    def setUp(self) -> None:
        self.source = LDAPSource.objects.create(name=generate_id(), slug=generate_id())
        self.user = create_test_user()
        self.group = Group.objects.create(name=generate_id())

    def create_user_connection(self):
        return self.client.post(
            reverse("authentik_api:userldapsourceconnection-list"),
            data={"source": self.source.pk, "user": self.user.pk, "identifier": generate_id()},
        )

    def create_group_connection(self, group: Group):
        return self.client.post(
            reverse("authentik_api:groupldapsourceconnection-list"),
            data={"source": self.source.pk, "group": group.pk, "identifier": generate_id()},
        )

    def test_create(self):
        """Test creating user and group connections"""
        self.client.force_login(create_test_admin_user())
        self.assertEqual(self.create_user_connection().status_code, 201)
        self.assertEqual(self.create_group_connection(self.group).status_code, 201)
        self.assertTrue(UserLDAPSourceConnection.objects.filter(user=self.user).exists())
        self.assertTrue(GroupLDAPSourceConnection.objects.filter(group=self.group).exists())

    def test_create_no_perm(self):
        """Test source connection permissions alone are not enough to link a user or group"""
        actor = create_test_user()
        actor.assign_perms_to_managed_role(
            [
                "authentik_sources_ldap.add_userldapsourceconnection",
                "authentik_sources_ldap.add_groupldapsourceconnection",
            ]
        )
        self.client.force_login(actor)
        self.assertEqual(self.create_user_connection().status_code, 400)
        self.assertEqual(self.create_group_connection(self.group).status_code, 400)

    def test_create_superuser_group(self):
        """Test linking a superuser group requires enable_group_superuser"""
        group = Group.objects.create(name=generate_id(), is_superuser=True)
        actor = create_test_user()
        actor.assign_perms_to_managed_role("authentik_sources_ldap.add_groupldapsourceconnection")
        actor.assign_perms_to_managed_role("authentik_core.view_group")
        actor.assign_perms_to_managed_role("authentik_core.add_user_to_group", group)
        self.client.force_login(actor)
        self.assertEqual(self.create_group_connection(group).status_code, 400)

    def test_update(self):
        """Test user and group cannot be changed"""
        user_conn = UserLDAPSourceConnection.objects.create(
            source=self.source, user=self.user, identifier=generate_id()
        )
        group_conn = GroupLDAPSourceConnection.objects.create(
            source=self.source, group=self.group, identifier=generate_id()
        )
        self.client.force_login(create_test_admin_user())
        response = self.client.patch(
            reverse("authentik_api:userldapsourceconnection-detail", kwargs={"pk": user_conn.pk}),
            data={"user": create_test_user().pk},
        )
        self.assertEqual(response.status_code, 400)
        response = self.client.patch(
            reverse("authentik_api:groupldapsourceconnection-detail", kwargs={"pk": group_conn.pk}),
            data={"group": Group.objects.create(name=generate_id()).pk},
        )
        self.assertEqual(response.status_code, 400)
        user_conn.refresh_from_db()
        group_conn.refresh_from_db()
        self.assertEqual(user_conn.user, self.user)
        self.assertEqual(group_conn.group, self.group)
