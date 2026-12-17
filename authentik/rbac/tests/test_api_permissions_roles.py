"""Test RolePermissionViewSet api"""

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from guardian.models import RoleObjectPermission
from rest_framework.test import APITestCase

from authentik.core.models import Group
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.lib.generators import generate_id
from authentik.rbac.models import Role
from authentik.stages.invitation.models import Invitation


class TestRBACPermissionRoles(APITestCase):
    """Test RolePermissionViewSet api"""

    def setUp(self) -> None:
        self.superuser = create_test_admin_user()

        self.user = create_test_user()
        self.role = Role.objects.create(name=generate_id())
        self.group = Group.objects.create(name=generate_id())
        self.group.roles.add(self.role)
        self.group.users.add(self.user)

    def test_list(self):
        """Test list of all permissions"""
        self.client.force_login(self.superuser)
        inv = Invitation.objects.create(
            name=generate_id(),
            created_by=self.superuser,
        )
        self.role.assign_perms("authentik_stages_invitation.view_invitation", obj=inv)
        res = self.client.get(reverse("authentik_api:permissions-roles-list"))
        self.assertEqual(res.status_code, 200)

    def test_list_role(self):
        """Test list of all permissions"""
        self.client.force_login(self.superuser)
        inv = Invitation.objects.create(
            name=generate_id(),
            created_by=self.superuser,
        )
        self.role.assign_perms("authentik_stages_invitation.view_invitation", obj=inv)
        res = self.client.get(
            reverse("authentik_api:permissions-roles-list") + f"?uuid={self.role.pk}"
        )
        self.assertEqual(res.status_code, 200)
        self.assertJSONEqual(
            res.content,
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
                    {
                        "id": RoleObjectPermission.objects.filter(object_pk=inv.pk).first().pk,
                        "codename": "view_invitation",
                        "model": "invitation",
                        "app_label": "authentik_stages_invitation",
                        "object_pk": str(inv.pk),
                        "name": "Can view Invitation",
                        "app_label_verbose": "authentik Stages.Invitation",
                        "model_verbose": "Invitation",
                        "object_description": str(inv),
                    }
                ],
            },
        )

    def test_list_role_queries(self):
        """Each extra row costs at most the object_description lookup"""
        self.client.force_login(self.superuser)
        url = reverse("authentik_api:permissions-roles-list") + f"?uuid={self.role.pk}"

        def list_queries() -> int:
            with CaptureQueriesContext(connection) as ctx:
                self.assertEqual(self.client.get(url).status_code, 200)
            return len(ctx.captured_queries)

        invitations = [
            Invitation.objects.create(name=generate_id(), created_by=self.superuser)
            for _ in range(3)
        ]
        self.role.assign_perms("authentik_stages_invitation.view_invitation", obj=invitations[0])
        # The first request also sets up the session
        list_queries()
        one = list_queries()
        for inv in invitations[1:]:
            self.role.assign_perms("authentik_stages_invitation.view_invitation", obj=inv)
        self.assertLessEqual(list_queries() - one, 2)
