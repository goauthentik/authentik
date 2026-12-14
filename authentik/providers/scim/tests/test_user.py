"""SCIM User tests"""

from json import loads
from unittest.mock import patch

from django.test import TestCase
from jsonschema import validate
from requests_mock import Mocker

from authentik.admin.models import SystemSettings
from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Application, Group, User, UserTypes
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.lib.sync.outgoing.base import SAFE_METHODS
from authentik.lib.sync.outgoing.exceptions import TransientSyncException
from authentik.lib.sync.outgoing.models import OutgoingSyncDeleteAction
from authentik.lib.sync.outgoing.signals import sync_outgoing_inhibit_dispatch
from authentik.providers.scim.clients.users import SCIMUserClient
from authentik.providers.scim.models import (
    SCIMCompatibilityMode,
    SCIMMapping,
    SCIMProvider,
    SCIMProviderUser,
)
from authentik.providers.scim.tasks import scim_sync, scim_sync_objects, sync_tasks
from authentik.tasks.models import Task, TaskStatus


@patch("authentik.providers.scim.clients.base.SCIMClient.can_discover", False)
class SCIMUserTests(TestCase):
    """SCIM User tests"""

    @apply_blueprint("system/providers-scim.yaml")
    def setUp(self) -> None:
        # Delete all users and groups as the mocked HTTP responses only return one ID
        # which will cause errors with multiple users
        SystemSettings.objects.update(avatars="none")
        User.objects.all().exclude_anonymous().delete()
        Group.objects.all().delete()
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

    @Mocker()
    def test_user_create(self, mock: Mocker):
        """Test user creation"""
        scim_id = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Users",
            json={
                "id": scim_id,
            },
        )
        uid = generate_id()
        user = User.objects.create(
            username=uid,
            name=f"{uid} {uid}",
            email=f"{uid}@goauthentik.io",
        )
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertJSONEqual(
            mock.request_history[1].body,
            {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                "active": True,
                "emails": [
                    {
                        "primary": True,
                        "type": "other",
                        "value": f"{uid}@goauthentik.io",
                    }
                ],
                "externalId": user.uid,
                "name": {
                    "familyName": uid,
                    "formatted": f"{uid} {uid}",
                    "givenName": uid,
                },
                "displayName": f"{uid} {uid}",
                "userName": uid,
            },
        )

    def _test_user_create_conflict(self, mock: Mocker, resources_key: str):
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={
                "authenticationSchemes": [],
                "patch": {"supported": False},
                "bulk": {"supported": False},
                "filter": {"supported": True},
                "changePassword": {"supported": False},
                "sort": {"supported": False},
                "etag": {"supported": False},
            },
        )
        mock.post("https://localhost/Users", status_code=409)
        scim_id = generate_id()
        uid = generate_id()
        remote_user = {
            "id": scim_id,
            "userName": uid,
            "displayName": "Remote display name",
        }
        mock.get("https://localhost/Users", json={resources_key: [remote_user]})

        user = User.objects.create(username=uid, name=uid, email=f"{uid}@goauthentik.io")

        connection = SCIMProviderUser.objects.get(provider=self.provider, user=user)
        self.assertEqual(connection.scim_id, scim_id)
        self.assertEqual(connection.attributes, remote_user)
        self.assertEqual(
            [request.method for request in mock.request_history], ["GET", "POST", "GET"]
        )

    @Mocker()
    def test_user_create_conflict_standard_resources_key(self, mock: Mocker):
        """An existing user is adopted from a standard-cased list response"""
        self._test_user_create_conflict(mock, "Resources")

    @Mocker()
    def test_user_create_conflict_lowercase_resources_key(self, mock: Mocker):
        """An existing user is adopted from a lowercase list response"""
        self._test_user_create_conflict(mock, "resources")

    def _mock_user_conflict(self, mock: Mocker, conflict_uid: str, filter_supported: bool):
        """Answer 409 for user creation of `conflict_uid`, and create any other user"""
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={
                "authenticationSchemes": [],
                "patch": {"supported": False},
                "bulk": {"supported": False},
                "filter": {"supported": filter_supported},
                "changePassword": {"supported": False},
                "sort": {"supported": False},
                "etag": {"supported": False},
            },
        )

        def create(request, context):
            if request.json()["userName"] == conflict_uid:
                context.status_code = 409
                return {
                    "schemas": ["urn:ietf:params:scim:api:messages:2.0:Error"],
                    "status": "409",
                    "scimType": "uniqueness",
                    "detail": "User already exists",
                }
            return {"id": generate_id()}

        mock.post("https://localhost/Users", json=create)

    def _assert_conflict_logged(self, task: Task, user: User):
        log = task.tasklogs.get(log_level=TaskStatus.WARNING)
        self.assertIn(f"Failed to sync {user}", log.event)
        self.assertIn("User already exists", log.event)
        self.assertIn("Delete or rename the conflicting object", log.event)
        self.assertEqual(log.attributes["obj"]["pk"], user.pk)

    @Mocker()
    def test_sync_task_user_conflict(self, mock: Mocker):
        """A user that conflicts with an unmatched remote user is reported, and the sync
        continues with the next user"""
        conflict_uid = generate_id()
        self._mock_user_conflict(mock, conflict_uid, filter_supported=True)
        # Not a SCIM ListResponse, so the conflicting user can't be matched
        mock.get("https://localhost/Users", json=[])
        with sync_outgoing_inhibit_dispatch():
            conflict_user = User.objects.create(username=conflict_uid)
            other_user = User.objects.create(username=generate_id())

        scim_sync.send(self.provider.pk).get_result()

        self.assertFalse(
            SCIMProviderUser.objects.filter(provider=self.provider, user=conflict_user).exists()
        )
        self.assertTrue(
            SCIMProviderUser.objects.filter(provider=self.provider, user=other_user).exists()
        )
        self.assertFalse(Event.objects.filter(action=EventAction.SYSTEM_TASK_EXCEPTION).exists())
        task = (
            Task.objects.filter(
                actor_name=scim_sync_objects.actor_name,
                _uid=f"{self.provider.name}:user:1",
            )
            .order_by("-mtime")
            .first()
        )
        self._assert_conflict_logged(task, conflict_user)

    @Mocker()
    def test_direct_sync_user_conflict(self, mock: Mocker):
        """A user that conflicts with a remote user is reported by direct sync"""
        conflict_uid = generate_id()
        self._mock_user_conflict(mock, conflict_uid, filter_supported=False)

        conflict_user = User.objects.create(username=conflict_uid)

        self.assertFalse(
            SCIMProviderUser.objects.filter(provider=self.provider, user=conflict_user).exists()
        )
        self.assertFalse(Event.objects.filter(action=EventAction.SYSTEM_TASK_EXCEPTION).exists())
        task = Task.objects.get(
            _uid=f"{self.provider.name}:user:{conflict_user.pk}:direct",
        )
        self._assert_conflict_logged(task, conflict_user)

    @Mocker()
    def test_user_create_conflict_filter_ignored(self, mock: Mocker):
        """A remote system that ignores the filter doesn't get another user linked"""
        conflict_uid = generate_id()
        self._mock_user_conflict(mock, conflict_uid, filter_supported=True)
        mock.get(
            "https://localhost/Users",
            json={"Resources": [{"id": generate_id(), "userName": generate_id()}]},
        )

        conflict_user = User.objects.create(username=conflict_uid)

        self.assertFalse(
            SCIMProviderUser.objects.filter(provider=self.provider, user=conflict_user).exists()
        )
        task = Task.objects.get(
            _uid=f"{self.provider.name}:user:{conflict_user.pk}:direct",
        )
        self._assert_conflict_logged(task, conflict_user)

    @Mocker()
    def test_user_create_conflict_search_failed(self, mock: Mocker):
        """A conflict is reported when searching for the conflicting user fails"""
        conflict_uid = generate_id()
        self._mock_user_conflict(mock, conflict_uid, filter_supported=True)
        mock.get("https://localhost/Users", status_code=400, json={"detail": "Invalid filter"})

        conflict_user = User.objects.create(username=conflict_uid)

        self.assertFalse(
            SCIMProviderUser.objects.filter(provider=self.provider, user=conflict_user).exists()
        )
        self.assertFalse(Event.objects.filter(action=EventAction.SYSTEM_TASK_EXCEPTION).exists())
        task = Task.objects.get(
            _uid=f"{self.provider.name}:user:{conflict_user.pk}:direct",
        )
        self._assert_conflict_logged(task, conflict_user)

    @Mocker()
    def test_user_delete_error(self, mock: Mocker):
        """An error deleting a user in the remote system is logged in the delete task"""
        scim_id = generate_id()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.delete(
            f"https://localhost/Users/{scim_id}",
            status_code=409,
            json={"detail": "User is locked"},
        )
        with sync_outgoing_inhibit_dispatch():
            user = User.objects.create(username=generate_id())
        SCIMProviderUser.objects.create(provider=self.provider, user=user, scim_id=scim_id)

        user.delete()

        self.assertFalse(Event.objects.filter(action=EventAction.SYSTEM_TASK_EXCEPTION).exists())
        log = Task.objects.get(
            _uid=f"{self.provider.name}:user:{scim_id}:delete",
        ).tasklogs.get(log_level=TaskStatus.WARNING)
        self.assertIn(f"Failed to delete User {scim_id}", log.event)
        self.assertIn("User is locked", log.event)

    @Mocker()
    def test_direct_sync_stop_sync(self, mock: Mocker):
        """An error that stops direct sync is reported with the user it happened for"""
        mock.get("https://localhost/ServiceProviderConfig", json={})
        self.provider.property_mappings.clear()

        user = User.objects.create(username=generate_id())

        self.assertEqual(mock.call_count, 1)
        log = Task.objects.get(
            _uid=f"{self.provider.name}:user:{user.pk}:direct",
        ).tasklogs.get(log_level=TaskStatus.WARNING)
        self.assertEqual(
            log.event,
            f"Failed to sync {user}: Error No mappings configured, caused by {user}",
        )
        self.assertEqual(log.attributes["obj"]["pk"], user.pk)

    @Mocker()
    def test_user_create_custom_schema(self, mock: Mocker):
        """Test user creation with custom schema"""
        schema = SCIMMapping.objects.create(
            name="custom_schema",
            expression="""return {
                "schemas": ["urn:ietf:params:scim:schemas:extension:slack:profile:2.0:User"],
                "urn:ietf:params:scim:schemas:extension:slack:profile:2.0:User": {
                    "startDate": "2024-04-10T00:00:00+0000",
                },
            }""",
        )
        self.provider.property_mappings.add(schema)
        scim_id = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Users",
            json={
                "id": scim_id,
            },
        )
        uid = generate_id()
        user = User.objects.create(
            username=uid,
            name=f"{uid} {uid}",
            email=f"{uid}@goauthentik.io",
        )
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertJSONEqual(
            mock.request_history[1].body,
            {
                "schemas": [
                    "urn:ietf:params:scim:schemas:core:2.0:User",
                    "urn:ietf:params:scim:schemas:extension:slack:profile:2.0:User",
                ],
                "active": True,
                "emails": [
                    {
                        "primary": True,
                        "type": "other",
                        "value": f"{uid}@goauthentik.io",
                    }
                ],
                "externalId": user.uid,
                "name": {
                    "familyName": uid,
                    "formatted": f"{uid} {uid}",
                    "givenName": uid,
                },
                "displayName": f"{uid} {uid}",
                "userName": uid,
                "urn:ietf:params:scim:schemas:extension:slack:profile:2.0:User": {
                    "startDate": "2024-04-10T00:00:00+0000",
                },
            },
        )

    @Mocker()
    def test_user_create_different_provider_same_id(self, mock: Mocker):
        """Test user creation with multiple providers that happen
        to return the same object ID"""
        # Create duplicate provider
        provider: SCIMProvider = SCIMProvider.objects.create(
            name=generate_id(),
            url="https://localhost",
            token=generate_id(),
            exclude_users_service_account=True,
        )
        app: Application = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        app.backchannel_providers.add(provider)
        provider.property_mappings.add(
            SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/user")
        )
        provider.property_mappings_group.add(
            SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/group")
        )

        scim_id = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Users",
            json={
                "id": scim_id,
            },
        )
        uid = generate_id()
        user = User.objects.create(
            username=uid,
            name=f"{uid} {uid}",
            email=f"{uid}@goauthentik.io",
        )
        self.assertEqual(mock.call_count, 4)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertJSONEqual(
            mock.request_history[1].body,
            {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                "active": True,
                "emails": [
                    {
                        "primary": True,
                        "type": "other",
                        "value": f"{uid}@goauthentik.io",
                    }
                ],
                "externalId": user.uid,
                "name": {
                    "familyName": uid,
                    "formatted": f"{uid} {uid}",
                    "givenName": uid,
                },
                "displayName": f"{uid} {uid}",
                "userName": uid,
            },
        )

    @Mocker()
    def test_user_create_update(self, mock: Mocker):
        """Test user creation and update"""
        scim_id = generate_id()
        mock: Mocker
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Users",
            json={
                "id": scim_id,
            },
        )
        mock.put(
            "https://localhost/Users",
            json={
                "id": scim_id,
            },
        )
        uid = generate_id()
        user = User.objects.create(
            username=uid,
            name=f"{uid} {uid}",
            email=f"{uid}@goauthentik.io",
        )
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        body = loads(mock.request_history[1].body)
        with open("schemas/scim-user.schema.json", encoding="utf-8") as schema:
            validate(body, loads(schema.read()))
        self.assertEqual(
            body,
            {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                "active": True,
                "emails": [
                    {
                        "primary": True,
                        "type": "other",
                        "value": f"{uid}@goauthentik.io",
                    }
                ],
                "displayName": f"{uid} {uid}",
                "externalId": user.uid,
                "name": {
                    "familyName": uid,
                    "formatted": f"{uid} {uid}",
                    "givenName": uid,
                },
                "userName": uid,
            },
        )
        # Update user
        user.name = "foo bar"
        user.save()
        self.assertEqual(mock.call_count, 3)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertEqual(mock.request_history[2].method, "PUT")

    @Mocker()
    def test_user_create_delete(self, mock: Mocker):
        """Test user creation"""
        scim_id = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Users",
            json={
                "id": scim_id,
            },
        )
        mock.delete(f"https://localhost/Users/{scim_id}", status_code=204)
        uid = generate_id()
        user = User.objects.create(
            username=uid,
            name=f"{uid} {uid}",
            email=f"{uid}@goauthentik.io",
        )
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertJSONEqual(
            mock.request_history[1].body,
            {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                "active": True,
                "emails": [
                    {
                        "primary": True,
                        "type": "other",
                        "value": f"{uid}@goauthentik.io",
                    }
                ],
                "externalId": user.uid,
                "name": {
                    "familyName": uid,
                    "formatted": f"{uid} {uid}",
                    "givenName": uid,
                },
                "displayName": f"{uid} {uid}",
                "userName": uid,
            },
        )
        user.delete()
        self.assertEqual(mock.call_count, 3)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertEqual(mock.request_history[2].method, "DELETE")
        self.assertEqual(mock.request_history[2].url, f"https://localhost/Users/{scim_id}")

    @Mocker()
    def test_sync_task(self, mock: Mocker):
        """Test sync tasks"""
        user_scim_id = generate_id()
        group_scim_id = generate_id()
        uid = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Users",
            json={
                "id": user_scim_id,
            },
        )
        mock.put(
            f"https://localhost/Users/{user_scim_id}",
            json={
                "id": user_scim_id,
            },
        )
        mock.post(
            "https://localhost/Groups",
            json={
                "id": group_scim_id,
            },
        )
        user = User.objects.create(
            username=uid,
            name=f"{uid} {uid}",
            email=f"{uid}@goauthentik.io",
        )

        scim_sync.send(self.provider.pk)

        self.assertEqual(mock.call_count, 3)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertEqual(mock.request_history[2].method, "PUT")
        self.assertJSONEqual(
            mock.request_history[1].body,
            {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                "active": True,
                "emails": [
                    {
                        "primary": True,
                        "type": "other",
                        "value": f"{uid}@goauthentik.io",
                    }
                ],
                "externalId": user.uid,
                "name": {
                    "familyName": uid,
                    "formatted": f"{uid} {uid}",
                    "givenName": uid,
                },
                "displayName": f"{uid} {uid}",
                "userName": uid,
            },
        )

    def test_user_create_dry_run(self):
        """Test user creation (dry_run)"""
        # Update the provider before we start mocking as saving the provider triggers a full sync
        self.provider.dry_run = True
        self.provider.save()
        with Mocker() as mock:
            scim_id = generate_id()
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json={},
            )
            mock.post(
                "https://localhost/Users",
                json={
                    "id": scim_id,
                },
            )
            uid = generate_id()
            User.objects.create(
                username=uid,
                name=f"{uid} {uid}",
                email=f"{uid}@goauthentik.io",
            )
            self.assertEqual(mock.call_count, 1, mock.request_history)
            self.assertEqual(mock.request_history[0].method, "GET")

    def test_sync_task_dry_run(self):
        """Test sync tasks"""
        # Update the provider before we start mocking as saving the provider triggers a full sync
        self.provider.dry_run = True
        self.provider.save()
        with Mocker() as mock:
            uid = generate_id()
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json={},
            )
            User.objects.create(
                username=uid,
                name=f"{uid} {uid}",
                email=f"{uid}@goauthentik.io",
            )

            scim_sync.send(self.provider.pk)

            self.assertEqual(mock.call_count, 1)
            for request in mock.request_history:
                self.assertIn(request.method, SAFE_METHODS)
        task = list(
            Task.objects.filter(
                actor_name=scim_sync_objects.actor_name,
                _uid__startswith=self.provider.name,
            ).order_by("-mtime")
        )[1]
        self.assertIsNotNone(task)
        log = task.tasklogs.filter(event="Dropping mutating request due to dry run").first()
        self.assertIsNotNone(log)
        self.assertIsNotNone(log.attributes["url"])
        self.assertIsNotNone(log.attributes["body"])
        self.assertIsNotNone(log.attributes["method"])

    @Mocker()
    def test_user_create_update_noop(self, mock: Mocker):
        """Test user creation and update"""
        scim_id = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Users",
            json={
                "id": scim_id,
            },
        )
        mock.put(
            "https://localhost/Users",
            json={
                "id": scim_id,
            },
        )
        uid = generate_id()
        user = User.objects.create(
            username=uid,
            name=f"{uid} {uid}",
            email=f"{uid}@goauthentik.io",
        )
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        body = loads(mock.request_history[1].body)
        self.assertEqual(
            body,
            {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                "active": True,
                "emails": [
                    {
                        "primary": True,
                        "type": "other",
                        "value": f"{uid}@goauthentik.io",
                    }
                ],
                "displayName": f"{uid} {uid}",
                "externalId": user.uid,
                "name": {
                    "familyName": uid,
                    "formatted": f"{uid} {uid}",
                    "givenName": uid,
                },
                "userName": uid,
            },
        )
        conn = SCIMProviderUser.objects.filter(user=user).first()
        conn.attributes = {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
            "active": True,
            "emails": [
                {
                    "primary": True,
                    "type": "other",
                    "value": f"{uid}@goauthentik.io",
                }
            ],
            "displayName": f"{uid} {uid}",
            "externalId": user.uid,
            "name": {
                "familyName": uid,
                "formatted": f"{uid} {uid}",
                "givenName": uid,
            },
            "userName": uid,
            "id": scim_id,
        }
        conn.save()
        user.save()
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")

    @Mocker()
    def test_user_diff_nested_attribute(self, mock: Mocker):
        """Test nested attribute changes are detected without mutating cached data"""
        mock.get("https://localhost/ServiceProviderConfig", json={})
        connection = SCIMProviderUser(
            attributes={
                "urn:ietf:params:scim:schemas:extension:example:2.0:User": {
                    "birthDate": "1990-01-31"
                }
            }
        )

        self.assertTrue(
            SCIMUserClient(self.provider).diff(
                {
                    "urn:ietf:params:scim:schemas:extension:example:2.0:User": {
                        "birthDate": "1991-02-01"
                    }
                },
                connection,
            )
        )
        self.assertEqual(
            connection.attributes["urn:ietf:params:scim:schemas:extension:example:2.0:User"][
                "birthDate"
            ],
            "1990-01-31",
        )

    @Mocker()
    def test_discover(self, mock: Mocker):
        user = User.objects.create(username="admin@goauthentik.io")
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.get(
            "https://localhost/Users",
            json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
                "totalResults": 2,
                "startIndex": 1,
                "itemsPerPage": 1,
                "Resources": [
                    {
                        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                        "id": "1",
                        "userName": "admin@goauthentik.io",
                        "name": {"givenName": "N/A", "familyName": "N/A"},
                        "emails": [
                            {"primary": True, "value": "admin@goauthentik.io", "type": "work"}
                        ],
                        "meta": {"resourceType": "User"},
                        "sentryOrgRole": "owner",
                        "active": True,
                    },
                ],
            },
        )
        mock.get(
            "https://localhost/Users?startIndex=2",
            json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
                "totalResults": 2,
                "startIndex": 2,
                "itemsPerPage": 1,
                "Resources": [
                    {
                        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                        "id": "2",
                        "userName": "jens@goauthentik.io",
                        "name": {"givenName": "N/A", "familyName": "N/A"},
                        "emails": [
                            {"primary": True, "value": "jens@goauthentik.io", "type": "work"}
                        ],
                        "meta": {"resourceType": "User"},
                        "sentryOrgRole": "member",
                        "active": True,
                    },
                ],
            },
        )
        self.provider.client_for_model(User).discover()
        connection = SCIMProviderUser.objects.filter(provider=self.provider, user=user).first()
        self.assertIsNotNone(connection)
        self.assertEqual(connection.scim_id, "1")

    @Mocker()
    def test_discover_aws(self, mock: Mocker):
        """AWS only supports cursor-based pagination and ignores startIndex"""
        self.provider.compatibility_mode = SCIMCompatibilityMode.AWS
        self.provider.save()
        first = User.objects.create(username="admin@goauthentik.io")
        second = User.objects.create(username="jens@goauthentik.io")
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.get(
            "https://localhost/Users",
            json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
                "itemsPerPage": 1,
                "nextCursor": "page2",
                "Resources": [
                    {
                        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                        "id": "1",
                        "userName": "admin@goauthentik.io",
                        "name": {"givenName": "N/A", "familyName": "N/A"},
                        "meta": {"resourceType": "User"},
                        "active": True,
                    },
                ],
            },
        )
        mock.get(
            "https://localhost/Users?cursor=page2",
            json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
                "itemsPerPage": 1,
                "Resources": [
                    {
                        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
                        "id": "2",
                        "userName": "jens@goauthentik.io",
                        "name": {"givenName": "N/A", "familyName": "N/A"},
                        "meta": {"resourceType": "User"},
                        "active": True,
                    },
                ],
            },
        )
        self.provider.client_for_model(User).discover()
        self.assertEqual(
            SCIMProviderUser.objects.get(provider=self.provider, user=first).scim_id, "1"
        )
        self.assertEqual(
            SCIMProviderUser.objects.get(provider=self.provider, user=second).scim_id, "2"
        )
        list_urls = [
            req.url for req in mock.request_history if req.url.startswith("https://localhost/Users")
        ]
        self.assertEqual(
            list_urls,
            [
                "https://localhost/Users?cursor=&count=100",
                "https://localhost/Users?cursor=page2&count=100",
            ],
        )

    def _create_stale_provider_user(self, scim_id: str, uid: str) -> User:
        """Create a service-account user (excluded from provider scope) with an existing
        SCIMProviderUser, simulating a previously synced user that is now out of scope."""
        user = User.objects.create(
            username=uid,
            name=f"{uid} {uid}",
            email=f"{uid}@goauthentik.io",
            type=UserTypes.SERVICE_ACCOUNT,
        )
        SCIMProviderUser.objects.create(provider=self.provider, user=user, scim_id=scim_id)
        return user

    @Mocker()
    def test_sync_cleanup_stale_user_delete(self, mock: Mocker):
        """Stale (out-of-scope) users are deleted during full sync cleanup"""
        scim_id = generate_id()
        uid = generate_id()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.delete(f"https://localhost/Users/{scim_id}", status_code=204)
        self._create_stale_provider_user(scim_id, uid)

        scim_sync.send(self.provider.pk).get_result()

        delete_reqs = [r for r in mock.request_history if r.method == "DELETE"]
        self.assertEqual(len(delete_reqs), 1)
        self.assertEqual(delete_reqs[0].url, f"https://localhost/Users/{scim_id}")
        self.assertFalse(
            SCIMProviderUser.objects.filter(provider=self.provider, scim_id=scim_id).exists()
        )

    @Mocker()
    def test_sync_cleanup_stale_user_error(self, mock: Mocker):
        """An error deleting a stale user during cleanup is logged in the sync task"""
        scim_id = generate_id()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.delete(
            f"https://localhost/Users/{scim_id}",
            status_code=409,
            json={"detail": "User is locked"},
        )
        self._create_stale_provider_user(scim_id, generate_id())

        scim_sync.send(self.provider.pk).get_result()

        self.assertFalse(Event.objects.filter(action=EventAction.SYSTEM_TASK_EXCEPTION).exists())
        task = Task.objects.filter(actor_name=scim_sync.actor_name).order_by("-mtime").first()
        log = task.tasklogs.get(log_level=TaskStatus.ERROR)
        self.assertIn("User is locked", log.event)

    @Mocker()
    def test_sync_cleanup_stale_user_not_found(self, mock: Mocker):
        """Stale user cleanup handles 404 from the remote gracefully"""
        scim_id = generate_id()
        uid = generate_id()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.delete(f"https://localhost/Users/{scim_id}", status_code=404)
        self._create_stale_provider_user(scim_id, uid)

        scim_sync.send(self.provider.pk).get_result()

        delete_reqs = [r for r in mock.request_history if r.method == "DELETE"]
        self.assertEqual(len(delete_reqs), 1)

        self.assertFalse(
            SCIMProviderUser.objects.filter(provider=self.provider, scim_id=scim_id).exists()
        )

    @Mocker()
    def test_sync_cleanup_stale_user_transient_error(self, mock: Mocker):
        """Stale user cleanup logs and retries on transient HTTP errors"""
        scim_id = generate_id()
        uid = generate_id()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.delete(f"https://localhost/Users/{scim_id}", status_code=429)
        self._create_stale_provider_user(scim_id, uid)

        scim_sync.send(self.provider.pk)

        delete_reqs = [r for r in mock.request_history if r.method == "DELETE"]
        self.assertEqual(len(delete_reqs), 1)

    @Mocker()
    def test_sync_cleanup_stale_user_dry_run(self, mock: Mocker):
        """Stale user cleanup skips HTTP DELETE in dry_run mode"""
        self.provider.dry_run = True
        self.provider.save()
        scim_id = generate_id()
        uid = generate_id()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        self._create_stale_provider_user(scim_id, uid)

        scim_sync.send(self.provider.pk)

        delete_reqs = [r for r in mock.request_history if r.method == "DELETE"]
        self.assertEqual(len(delete_reqs), 0)

    def test_sync_cleanup_client_for_model_transient(self):
        """Cleanup silently skips an object type when client_for_model raises
        TransientSyncException"""
        with Mocker() as mock:
            mock.get("https://localhost/ServiceProviderConfig", json={})
            with (
                patch.object(
                    SCIMProvider,
                    "client_for_model",
                    side_effect=TransientSyncException("connection failed"),
                ),
                patch.object(sync_tasks, "_discover"),
            ):
                scim_sync.send(self.provider.pk).get_result()

    def test_sync_transient_exception(self):
        """TransientSyncException in _sync_cleanup is caught by sync() which then
        schedules a retry"""
        with Mocker() as mock:
            mock.get("https://localhost/ServiceProviderConfig", json={})
            with patch.object(
                sync_tasks,
                "_sync_cleanup",
                side_effect=TransientSyncException("connection failed"),
            ):
                scim_sync.send(self.provider.pk)

    @Mocker()
    def test_sync_cleanup_stale_user_suspend_once(self, mock: Mocker):
        """A stale user is only suspended once, not again on every full sync"""
        scim_id = generate_id()
        self.provider.user_delete_action = OutgoingSyncDeleteAction.SUSPEND
        self.provider.save()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.get(f"https://localhost/Users/{scim_id}", json={"id": scim_id, "active": True})
        mock.put(f"https://localhost/Users/{scim_id}", json={"id": scim_id, "active": False})
        self._create_stale_provider_user(scim_id, generate_id())

        scim_sync.send(self.provider.pk).get_result()
        scim_sync.send(self.provider.pk).get_result()

        self.assertEqual([r.method for r in mock.request_history].count("PUT"), 1)

    @Mocker()
    def test_user_suspend_reactivate(self, mock: Mocker):
        """A suspended user that is synced again is re-activated in the remote system"""
        scim_id = generate_id()
        self.provider.user_delete_action = OutgoingSyncDeleteAction.SUSPEND
        self.provider.save()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.post("https://localhost/Users", json={"id": scim_id})
        mock.get(f"https://localhost/Users/{scim_id}", json={"id": scim_id, "active": True})
        mock.put(f"https://localhost/Users/{scim_id}", json={"id": scim_id})
        uid = generate_id()
        user = User.objects.create(username=uid, name=f"{uid} {uid}", email=f"{uid}@goauthentik.io")

        self.provider.client_for_model(User).delete(scim_id)
        connection = SCIMProviderUser.objects.get(provider=self.provider, user=user)
        self.assertFalse(connection.attributes["active"])

        user.save()

        puts = [r for r in mock.request_history if r.method == "PUT"]
        self.assertEqual(len(puts), 2)
        self.assertFalse(loads(puts[0].body)["active"])
        self.assertTrue(loads(puts[1].body)["active"])
