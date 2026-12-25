"""Test RoleAssignedPermissionViewSet api"""

from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from guardian.models import RoleModelPermission, RoleObjectPermission
from rest_framework.test import APITestCase

from authentik.core.models import Group
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.rbac.api.rbac_assigned_by_roles import RoleAssignedObjectPermissionSerializer
from authentik.rbac.models import Role
from authentik.stages.invitation.models import Invitation


class TestRBACRoleAPI(APITestCase):
    """Test RoleAssignedPermissionViewSet api"""

    def setUp(self) -> None:
        # Make sure we have no roles to start with (e.g. Read-only from blueprints)
        Role.objects.all().delete()

        self.superuser = create_test_admin_user()

        self.user = create_test_user()
        self.role = Role.objects.create(name=generate_id())
        self.group = Group.objects.create(name=generate_id())
        self.group.roles.add(self.role)
        self.group.users.add(self.user)

    def test_filter_assigned(self):
        """Test RoleAssignedPermissionViewSet's filters"""
        inv = Invitation.objects.create(
            name=generate_id(),
            created_by=self.superuser,
        )
        self.role.assign_perms("authentik_stages_invitation.view_invitation", obj=inv)
        # self.user doesn't have permissions to see their (object) permissions
        self.client.force_login(self.superuser)
        res = self.client.get(
            reverse("authentik_api:permissions-assigned-by-roles-list"),
            {
                "model": "authentik_stages_invitation.invitation",
                "object_pk": str(inv.pk),
                "ordering": "pk",
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertJSONEqual(
            res.content.decode(),
            {
                "autocomplete": {},
                "pagination": {
                    "next": 0,
                    "previous": 0,
                    "count": 1,
                    "current": 1,
                    "total_pages": 1,
                    "start_index": 1,
                    "end_index": 1,
                },
                "results": [
                    RoleAssignedObjectPermissionSerializer(instance=self.role).data,
                ],
            },
        )

    def test_filter_assigned_scoped_and_bounded_queries(self):
        """Test list endpoint scopes permissions to requested model/object and avoids N+1 queries"""
        inv = Invitation.objects.create(
            name=generate_id(),
            created_by=self.superuser,
        )
        inv_ct = ContentType.objects.get_for_model(Invitation)
        group_ct = ContentType.objects.get_for_model(Group)
        view_inv = Permission.objects.get(content_type=inv_ct, codename="view_invitation")
        change_inv = Permission.objects.get(content_type=inv_ct, codename="change_invitation")
        view_group = Permission.objects.get(content_type=group_ct, codename="view_group")

        RoleObjectPermission.objects.create(
            role=self.role,
            permission=view_inv,
            content_type=inv_ct,
            object_pk=str(inv.pk),
        )
        RoleModelPermission.objects.create(
            role=self.role,
            permission=change_inv,
            content_type=inv_ct,
        )

        self.client.force_login(self.superuser)
        url = reverse("authentik_api:permissions-assigned-by-roles-list")
        params_object = {
            "model": "authentik_stages_invitation.invitation",
            "object_pk": str(inv.pk),
        }
        params_model = {
            "model": "authentik_stages_invitation.invitation",
        }

        def get_with_query_count(params: dict[str, str]):
            with CaptureQueriesContext(connection) as ctx:
                response = self.client.get(url, params)
            self.assertEqual(response.status_code, 200)
            return response, len(ctx.captured_queries)

        # Warm middleware and license caches before measuring query counts
        self.client.get(url, params_object)
        _, small_object_queries = get_with_query_count(params_object)
        _, small_model_queries = get_with_query_count(params_model)

        extra_roles = Role.objects.bulk_create([Role(name=generate_id()) for _ in range(9)])
        roles = [self.role, *extra_roles]
        other_inv_pks = [generate_id() for _ in range(20)]
        RoleObjectPermission.objects.bulk_create(
            [
                RoleObjectPermission(
                    role=role,
                    permission=view_inv,
                    content_type=inv_ct,
                    object_pk=str(inv.pk),
                )
                for role in extra_roles
            ]
            + [
                RoleObjectPermission(
                    role=role,
                    permission=view_inv,
                    content_type=inv_ct,
                    object_pk=other_pk,
                )
                for role in roles
                for other_pk in other_inv_pks
            ]
            + [
                RoleObjectPermission(
                    role=role,
                    permission=view_group,
                    content_type=group_ct,
                    object_pk=str(self.group.pk),
                )
                for role in roles
            ]
        )
        RoleModelPermission.objects.bulk_create(
            [
                RoleModelPermission(role=role, permission=view_group, content_type=group_ct)
                for role in roles
            ]
        )

        res, large_object_queries = get_with_query_count(params_object)
        self.assertEqual(large_object_queries, small_object_queries)
        results = res.json()["results"]
        self.assertEqual(len(results), len(roles))
        for item in results:
            self.assertEqual(
                [
                    (p["app_label"], p["model"], p["codename"], p["object_pk"])
                    for p in item["object_permissions"]
                ],
                [("authentik_stages_invitation", "invitation", "view_invitation", str(inv.pk))],
            )
            if item["role_pk"] == str(self.role.pk):
                self.assertEqual(
                    [
                        (p["app_label"], p["model"], p["codename"])
                        for p in item["model_permissions"]
                    ],
                    [("authentik_stages_invitation", "invitation", "change_invitation")],
                )
            else:
                self.assertEqual(item["model_permissions"], [])

        res_model_only, large_model_queries = get_with_query_count(params_model)
        self.assertEqual(large_model_queries, small_model_queries)
        model_only_results = res_model_only.json()["results"]
        self.assertEqual(len(model_only_results), 1)
        self.assertEqual(model_only_results[0]["role_pk"], str(self.role.pk))
        self.assertEqual(model_only_results[0]["object_permissions"], [])
        self.assertEqual(
            [
                (p["app_label"], p["model"], p["codename"])
                for p in model_only_results[0]["model_permissions"]
            ],
            [("authentik_stages_invitation", "invitation", "change_invitation")],
        )

    def test_assign_global(self):
        """Test permission assign"""
        self.client.force_login(self.superuser)
        res = self.client.post(
            reverse(
                "authentik_api:permissions-assigned-by-roles-assign",
                kwargs={
                    "pk": self.role.pk,
                },
            ),
            {
                "permissions": ["authentik_stages_invitation.view_invitation"],
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(self.user.has_perm("authentik_stages_invitation.view_invitation"))
        event = Event.objects.filter(
            action=EventAction.MODEL_UPDATED, context__model__pk=self.role.pk.hex
        ).first()
        self.assertEqual(
            event.context["permissions_assigned"], ["authentik_stages_invitation.view_invitation"]
        )

    def test_assign_object(self):
        """Test permission assign (object)"""
        inv = Invitation.objects.create(
            name=generate_id(),
            created_by=self.superuser,
        )
        self.client.force_login(self.superuser)
        res = self.client.post(
            reverse(
                "authentik_api:permissions-assigned-by-roles-assign",
                kwargs={
                    "pk": self.role.pk,
                },
            ),
            {
                "permissions": ["authentik_stages_invitation.view_invitation"],
                "model": "authentik_stages_invitation.invitation",
                "object_pk": str(inv.pk),
            },
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(
            self.user.has_perm(
                "authentik_stages_invitation.view_invitation",
                inv,
            )
        )

    def test_unassign_global(self):
        """Test permission unassign"""
        self.role.assign_perms("authentik_stages_invitation.view_invitation")
        self.client.force_login(self.superuser)
        res = self.client.patch(
            reverse(
                "authentik_api:permissions-assigned-by-roles-unassign",
                kwargs={
                    "pk": str(self.role.pk),
                },
            ),
            {
                "permissions": ["authentik_stages_invitation.view_invitation"],
            },
        )
        self.assertEqual(res.status_code, 204)
        self.assertFalse(self.user.has_perm("authentik_stages_invitation.view_invitation"))

    def test_assign_object_deleted(self):
        """Test assigning permission to an object that doesn't exist (or no longer exists)"""
        inv = Invitation.objects.create(
            name=generate_id(),
            created_by=self.superuser,
        )
        object_pk = str(inv.pk)
        inv.delete()
        self.client.force_login(self.superuser)
        res = self.client.post(
            reverse(
                "authentik_api:permissions-assigned-by-roles-assign",
                kwargs={
                    "pk": self.role.pk,
                },
            ),
            {
                "permissions": ["authentik_stages_invitation.view_invitation"],
                "model": "authentik_stages_invitation.invitation",
                "object_pk": object_pk,
            },
        )
        self.assertEqual(res.status_code, 400)

    def test_unassign_object_deleted(self):
        """Test permission unassign of an object permission whose object was deleted."""
        inv = Invitation.objects.create(
            name=generate_id(),
            created_by=self.superuser,
        )
        object_pk = str(inv.pk)
        self.role.assign_perms("authentik_stages_invitation.view_invitation", obj=inv)
        self.role.assign_perms("authentik_stages_invitation.view_invitation")
        inv.delete()
        self.client.force_login(self.superuser)
        res = self.client.patch(
            reverse(
                "authentik_api:permissions-assigned-by-roles-unassign",
                kwargs={
                    "pk": str(self.role.pk),
                },
            ),
            {
                "permissions": ["authentik_stages_invitation.view_invitation"],
                "model": "authentik_stages_invitation.invitation",
                "object_pk": object_pk,
            },
        )
        self.assertEqual(res.status_code, 204)
        self.assertFalse(
            RoleObjectPermission.objects.filter(role=self.role, object_pk=object_pk).exists()
        )
        self.assertTrue(
            RoleModelPermission.objects.filter(
                role=self.role,
                permission__codename="view_invitation",
            ).exists()
        )

    def test_unassign_object(self):
        """Test permission unassign (object)"""
        inv = Invitation.objects.create(
            name=generate_id(),
            created_by=self.superuser,
        )
        self.role.assign_perms("authentik_stages_invitation.view_invitation", obj=inv)
        self.client.force_login(self.superuser)
        res = self.client.patch(
            reverse(
                "authentik_api:permissions-assigned-by-roles-unassign",
                kwargs={
                    "pk": str(self.role.pk),
                },
            ),
            {
                "permissions": ["authentik_stages_invitation.view_invitation"],
                "model": "authentik_stages_invitation.invitation",
                "object_pk": str(inv.pk),
            },
        )
        self.assertEqual(res.status_code, 204)
        self.assertFalse(
            self.user.has_perm(
                "authentik_stages_invitation.view_invitation",
                inv,
            )
        )
