"""SCIM delete action tests"""

from json import loads
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse
from requests_mock import Mocker

from authentik.admin.models import SystemSettings
from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Application, Group, User
from authentik.core.tests.utils import create_test_admin_user
from authentik.lib.generators import generate_id
from authentik.lib.sync.outgoing.exceptions import TransientSyncException
from authentik.lib.sync.outgoing.models import OutgoingSyncDeleteAction
from authentik.lib.sync.outgoing.signals import sync_outgoing_inhibit_dispatch
from authentik.providers.scim.models import (
    SCIMMapping,
    SCIMProvider,
    SCIMProviderGroup,
    SCIMProviderUser,
)


@patch("authentik.providers.scim.clients.base.SCIMClient.can_discover", False)
class SCIMDeleteActionTests(TestCase):
    """SCIM delete action tests"""

    @apply_blueprint("system/providers-scim.yaml")
    def setUp(self) -> None:
        SystemSettings.objects.update(avatars="none")
        self.provider: SCIMProvider = SCIMProvider.objects.create(
            name=generate_id(),
            url="https://localhost",
            token=generate_id(),
            exclude_users_service_account=True,
        )
        self.app: Application = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        self.app.backchannel_providers.add(self.provider)
        self.provider.property_mappings.add(
            SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/user")
        )
        self.provider.property_mappings_group.add(
            SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/group")
        )
        self.scim_id = generate_id()
        with sync_outgoing_inhibit_dispatch():
            self.user = User.objects.create(username=generate_id(), email="a@goauthentik.io")
            self.group = Group.objects.create(name=generate_id())
        self.user_conn = SCIMProviderUser.objects.create(
            provider=self.provider,
            user=self.user,
            scim_id=self.scim_id,
            attributes={"active": True},
        )
        self.group_conn = SCIMProviderGroup.objects.create(
            provider=self.provider, group=self.group, scim_id=self.scim_id, attributes={}
        )

    def _set(self, user=None, group=None):
        if user:
            self.provider.user_delete_action = user
        if group:
            self.provider.group_delete_action = group
        self.provider.save()

    def test_defaults(self):
        """Default to delete, matching previous behavior"""
        self.assertEqual(self.provider.user_delete_action, OutgoingSyncDeleteAction.DELETE)
        self.assertEqual(self.provider.group_delete_action, OutgoingSyncDeleteAction.DELETE)

    @Mocker()
    def test_user_delete(self, mock: Mocker):
        """Delete action sends DELETE and removes the connection"""
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.delete(f"https://localhost/Users/{self.scim_id}", status_code=204)
        self.provider.client_for_model(User).delete(self.scim_id)
        self.assertEqual([r.method for r in mock.request_history if r.method != "GET"], ["DELETE"])
        self.assertFalse(SCIMProviderUser.objects.filter(pk=self.user_conn.pk).exists())

    @Mocker()
    def test_user_delete_error(self, mock: Mocker):
        """A failed remote DELETE keeps the connection so the delete can be retried"""
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.delete(f"https://localhost/Users/{self.scim_id}", status_code=503)
        with self.assertRaises(TransientSyncException):
            self.provider.client_for_model(User).delete(self.scim_id)
        self.assertTrue(SCIMProviderUser.objects.filter(pk=self.user_conn.pk).exists())

    @Mocker()
    def test_user_do_nothing(self, mock: Mocker):
        """Do-nothing action sends no write request and keeps the connection"""
        self._set(user=OutgoingSyncDeleteAction.DO_NOTHING)
        mock.get("https://localhost/ServiceProviderConfig", json={})
        self.provider.client_for_model(User).delete(self.scim_id)
        self.assertEqual([r for r in mock.request_history if r.method != "GET"], [])
        self.assertTrue(SCIMProviderUser.objects.filter(pk=self.user_conn.pk).exists())

    @Mocker()
    def test_user_suspend_put(self, mock: Mocker):
        """Without PATCH support, suspend fetches the remote user and PUTs it with active=false"""
        self._set(user=OutgoingSyncDeleteAction.SUSPEND)
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.get(
            f"https://localhost/Users/{self.scim_id}",
            json={
                "id": self.scim_id,
                "userName": self.user.username,
                "active": True,
                "meta": {"resourceType": "User"},
                "groups": [{"value": generate_id()}],
            },
        )
        mock.put(f"https://localhost/Users/{self.scim_id}", json={"id": self.scim_id})
        self.provider.client_for_model(User).delete(self.scim_id)
        writes = [r for r in mock.request_history if r.method != "GET"]
        self.assertEqual([r.method for r in writes], ["PUT"])
        self.assertEqual(
            loads(writes[0].body),
            {"id": self.scim_id, "userName": self.user.username, "active": False},
        )
        # The local user itself must not be deactivated
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)
        self.assertTrue(SCIMProviderUser.objects.filter(pk=self.user_conn.pk).exists())

    @Mocker()
    def test_user_suspend_patch(self, mock: Mocker):
        """With PATCH support, suspend only replaces the active attribute"""
        self._set(user=OutgoingSyncDeleteAction.SUSPEND)
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={
                "patch": {"supported": True},
                "bulk": {"supported": False},
                "filter": {"supported": False},
                "changePassword": {"supported": False},
                "sort": {"supported": False},
                "etag": {"supported": False},
                "authenticationSchemes": [],
            },
        )
        mock.patch(f"https://localhost/Users/{self.scim_id}", json={"id": self.scim_id})
        self.provider.client_for_model(User).delete(self.scim_id)
        writes = [r for r in mock.request_history if r.method != "GET"]
        self.assertEqual([r.method for r in writes], ["PATCH"])
        self.assertEqual(
            loads(writes[0].body),
            {
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:PatchOp"],
                "Operations": [{"op": "replace", "path": "active", "value": False}],
            },
        )
        self.assertTrue(SCIMProviderUser.objects.filter(pk=self.user_conn.pk).exists())

    @Mocker()
    def test_user_missing_connection(self, mock: Mocker):
        """Deleting an identifier without a connection (e.g. the user was already deleted and
        the connection cascaded before the async delete task ran) must not crash"""
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.get(f"https://localhost/Users/{self.scim_id}", json={"id": self.scim_id})
        mock.put(f"https://localhost/Users/{self.scim_id}", json={"id": self.scim_id})
        mock.delete(f"https://localhost/Users/{self.scim_id}", status_code=204)
        self.user_conn.delete()
        for action in OutgoingSyncDeleteAction.values:
            with self.subTest(action=action):
                self._set(user=action)
                self.provider.client_for_model(User).delete(self.scim_id)

    @Mocker()
    def test_group_delete(self, mock: Mocker):
        """Delete action sends DELETE and removes the connection"""
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.delete(f"https://localhost/Groups/{self.scim_id}", status_code=204)
        self.provider.client_for_model(Group).delete(self.scim_id)
        self.assertEqual([r.method for r in mock.request_history if r.method != "GET"], ["DELETE"])
        self.assertFalse(SCIMProviderGroup.objects.filter(pk=self.group_conn.pk).exists())

    @Mocker()
    def test_group_no_delete(self, mock: Mocker):
        """Do-nothing and suspend (unsupported for groups) send no request"""
        mock.get("https://localhost/ServiceProviderConfig", json={})
        for action in (OutgoingSyncDeleteAction.DO_NOTHING, OutgoingSyncDeleteAction.SUSPEND):
            with self.subTest(action=action):
                self._set(group=action)
                SCIMProviderGroup.objects.get_or_create(
                    provider=self.provider, group=self.group, scim_id=self.scim_id
                )
                self.provider.client_for_model(Group).delete(self.scim_id)
                self.assertEqual([r for r in mock.request_history if r.method != "GET"], [])
                self.assertFalse(SCIMProviderGroup.objects.filter(provider=self.provider).exists())

    def test_api(self):
        """Delete actions are writable via the API"""
        self.client.force_login(create_test_admin_user())
        res = self.client.patch(
            reverse("authentik_api:scimprovider-detail", kwargs={"pk": self.provider.pk}),
            data={
                "user_delete_action": OutgoingSyncDeleteAction.SUSPEND,
                "group_delete_action": OutgoingSyncDeleteAction.DO_NOTHING,
            },
            content_type="application/json",
        )
        self.assertEqual(res.status_code, 200)
        self.provider.refresh_from_db()
        self.assertEqual(self.provider.user_delete_action, OutgoingSyncDeleteAction.SUSPEND)
        self.assertEqual(self.provider.group_delete_action, OutgoingSyncDeleteAction.DO_NOTHING)
