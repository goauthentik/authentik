"""SCIM Group tests"""

from json import loads
from unittest.mock import patch

from django.test import TestCase
from jsonschema import validate
from requests_mock import Mocker

from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Application, Group, User
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.providers.scim.clients.groups import SCIMGroupClient
from authentik.providers.scim.models import (
    SCIMCompatibilityMode,
    SCIMMapping,
    SCIMProvider,
    SCIMProviderGroup,
)
from authentik.providers.scim.tasks import scim_sync
from authentik.tasks.models import Task, TaskStatus


@patch("authentik.providers.scim.clients.base.SCIMClient.can_discover", False)
class SCIMGroupTests(TestCase):
    """SCIM Group tests"""

    @apply_blueprint("system/providers-scim.yaml")
    def setUp(self) -> None:
        # Delete all users and groups as the mocked HTTP responses only return one ID
        # which will cause errors with multiple users
        User.objects.all().exclude_anonymous().delete()
        Group.objects.all().delete()
        self.provider: SCIMProvider = SCIMProvider.objects.create(
            name=generate_id(),
            url="https://localhost",
            token=generate_id(),
        )
        self.app: Application = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        self.app.backchannel_providers.add(self.provider)
        self.provider.property_mappings.set(
            [SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/user")]
        )
        self.provider.property_mappings_group.set(
            [SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/group")]
        )

    @Mocker()
    def test_group_create(self, mock: Mocker):
        """Test group creation"""
        scim_id = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Groups",
            json={
                "id": scim_id,
            },
        )
        uid = generate_id()
        group = Group.objects.create(
            name=uid,
        )
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertJSONEqual(
            mock.request_history[1].body,
            {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
                "externalId": str(group.pk),
                "displayName": group.name,
                "members": [],
            },
        )

    def _test_group_create_conflict_unmatched(self, mock: Mocker, search_response):
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={"filter": {"supported": True}},
        )
        mock.post(
            "https://localhost/Groups",
            status_code=409,
            json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:Error"],
                "status": "409",
                "detail": "Group already exists",
            },
        )
        mock.get("https://localhost/Groups", json=search_response)

        group = Group.objects.create(name=generate_id())

        self.assertFalse(
            SCIMProviderGroup.objects.filter(provider=self.provider, group=group).exists()
        )
        self.assertFalse(Event.objects.filter(action=EventAction.SYSTEM_TASK_EXCEPTION).exists())
        log = Task.objects.get(_uid=f"{self.provider.name}:group:{group.pk}:direct").tasklogs.get(
            log_level=TaskStatus.WARNING
        )
        self.assertIn(f"Failed to sync {group}", log.event)
        self.assertIn("Group already exists", log.event)
        self.assertIn("Delete or rename the conflicting object", log.event)

    @Mocker()
    def test_group_create_conflict_not_list_response(self, mock: Mocker):
        """A conflict is reported when the search response isn't a SCIM ListResponse"""
        self._test_group_create_conflict_unmatched(mock, [])

    @Mocker()
    def test_group_create_conflict_filter_ignored(self, mock: Mocker):
        """A remote system that ignores the filter doesn't get another group linked"""
        self._test_group_create_conflict_unmatched(
            mock, {"Resources": [{"id": generate_id(), "displayName": generate_id()}]}
        )

    @Mocker()
    def test_group_create_update(self, mock: Mocker):
        """Test group creation and update"""
        scim_id = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Groups",
            json={
                "id": scim_id,
            },
        )
        mock.put(
            "https://localhost/Groups",
            json={
                "id": scim_id,
            },
        )
        uid = generate_id()
        group = Group.objects.create(
            name=uid,
        )
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        body = loads(mock.request_history[1].body)
        with open("schemas/scim-group.schema.json", encoding="utf-8") as schema:
            validate(body, loads(schema.read()))
        self.assertEqual(
            body,
            {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
                "externalId": str(group.pk),
                "displayName": group.name,
                "members": [],
            },
        )
        group.name = generate_id()
        group.save()
        self.assertEqual(mock.call_count, 3)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertEqual(mock.request_history[2].method, "PUT")

    @Mocker()
    def test_group_create_delete(self, mock: Mocker):
        """Test group creation"""
        scim_id = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Groups",
            json={
                "id": scim_id,
            },
        )
        mock.delete(f"https://localhost/Groups/{scim_id}", status_code=204)
        uid = generate_id()
        group = Group.objects.create(
            name=uid,
        )
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertJSONEqual(
            mock.request_history[1].body,
            {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
                "externalId": str(group.pk),
                "displayName": group.name,
                "members": [],
            },
        )
        group.delete()
        self.assertEqual(mock.call_count, 3)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[2].method, "DELETE")
        self.assertEqual(mock.request_history[2].url, f"https://localhost/Groups/{scim_id}")

    @Mocker()
    def test_group_create_update_noop(self, mock: Mocker):
        """Test group creation and noop update"""
        scim_id = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Groups",
            json={
                "id": scim_id,
            },
        )
        uid = generate_id()
        group = Group.objects.create(
            name=uid,
        )
        self.assertEqual(mock.call_count, 2)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        body = loads(mock.request_history[1].body)
        with open("schemas/scim-group.schema.json", encoding="utf-8") as schema:
            validate(body, loads(schema.read()))
        self.assertEqual(
            body,
            {
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
                "externalId": str(group.pk),
                "displayName": group.name,
                "members": [],
            },
        )
        conn = SCIMProviderGroup.objects.filter(group=group).first()
        conn.attributes = {
            "id": scim_id,
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
            "externalId": str(group.pk),
            "displayName": group.name,
            "members": [],
        }
        conn.save()
        mock.get(
            f"https://localhost/Groups/{scim_id}",
            json={
                "id": scim_id,
                "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
                "externalId": str(group.pk),
                "displayName": group.name,
                "members": [],
            },
        )
        group.save()
        self.assertEqual(mock.call_count, 3)
        self.assertEqual(mock.request_history[0].method, "GET")
        self.assertEqual(mock.request_history[1].method, "POST")
        self.assertEqual(mock.request_history[2].method, "GET")
        self.assertNotIn("PUT", [req.method for req in mock.request_history])

    @Mocker()
    def test_group_update_records_remote_state(self, mock: Mocker):
        """Test that the remote state is recorded on update, so the next write is a noop"""
        scim_id = generate_id()
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.post(
            "https://localhost/Groups",
            json={
                "id": scim_id,
            },
        )
        group = Group.objects.create(
            name=generate_id(),
        )
        group.name = generate_id()
        remote_group = {
            "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
            "id": scim_id,
            "externalId": str(group.pk),
            "displayName": group.name,
            "members": [],
        }
        mock.put(f"https://localhost/Groups/{scim_id}", json=remote_group)
        mock.get(f"https://localhost/Groups/{scim_id}", json=remote_group)

        group.save()
        connection = SCIMProviderGroup.objects.filter(provider=self.provider, group=group).first()
        self.assertEqual(connection.attributes, remote_group)

        group.save()
        self.assertEqual([req.method for req in mock.request_history].count("PUT"), 1)

    @Mocker()
    def test_group_diff_nested_attribute(self, mock: Mocker):
        """Test nested attribute changes are detected without mutating cached data"""
        mock.get("https://localhost/ServiceProviderConfig", json={})
        connection = SCIMProviderGroup(attributes={"custom": {"value": "old"}})

        self.assertTrue(
            SCIMGroupClient(self.provider).diff(
                {"custom": {"value": "new"}},
                connection,
            )
        )
        self.assertEqual(connection.attributes["custom"]["value"], "old")

    @Mocker()
    def test_discover(self, mock: Mocker):
        group = Group.objects.create(name="acl_admins")
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.get(
            "https://localhost/Groups",
            json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
                "totalResults": 2,
                "startIndex": 1,
                "itemsPerPage": 1,
                "Resources": [
                    {
                        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
                        "id": "3",
                        "displayName": "acl_admins",
                        "meta": {"resourceType": "Group"},
                        "members": [],
                    },
                ],
            },
        )
        mock.get(
            "https://localhost/Groups?startIndex=2",
            json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
                "totalResults": 2,
                "startIndex": 2,
                "itemsPerPage": 1,
                "Resources": [
                    {
                        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
                        "id": "10",
                        "displayName": "test",
                        "meta": {"resourceType": "Group"},
                        "members": [],
                    },
                ],
            },
        )
        self.provider.client_for_model(Group).discover()
        connection = SCIMProviderGroup.objects.filter(provider=self.provider, group=group).first()
        self.assertIsNotNone(connection)
        self.assertEqual(connection.scim_id, "3")

    @Mocker()
    def test_discover_aws(self, mock: Mocker):
        """AWS only supports cursor-based pagination and ignores startIndex"""
        self.provider.compatibility_mode = SCIMCompatibilityMode.AWS
        self.provider.save()
        first = Group.objects.create(name="acl_admins")
        second = Group.objects.create(name="acl_users")
        mock.get(
            "https://localhost/ServiceProviderConfig",
            json={},
        )
        mock.get(
            "https://localhost/Groups",
            json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
                "itemsPerPage": 1,
                "nextCursor": "page2",
                "Resources": [
                    {
                        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
                        "id": "3",
                        "displayName": "acl_admins",
                        "meta": {"resourceType": "Group"},
                        "members": [],
                    },
                ],
            },
        )
        mock.get(
            "https://localhost/Groups?cursor=page2",
            json={
                "schemas": ["urn:ietf:params:scim:api:messages:2.0:ListResponse"],
                "itemsPerPage": 1,
                "Resources": [
                    {
                        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:Group"],
                        "id": "10",
                        "displayName": "acl_users",
                        "meta": {"resourceType": "Group"},
                        "members": [],
                    },
                ],
            },
        )
        self.provider.client_for_model(Group).discover()
        self.assertEqual(
            SCIMProviderGroup.objects.get(provider=self.provider, group=first).scim_id, "3"
        )
        self.assertEqual(
            SCIMProviderGroup.objects.get(provider=self.provider, group=second).scim_id, "10"
        )
        list_urls = [
            req.url
            for req in mock.request_history
            if req.url.startswith("https://localhost/Groups")
        ]
        self.assertEqual(
            list_urls,
            [
                "https://localhost/Groups?cursor=&count=100",
                "https://localhost/Groups?cursor=page2&count=100",
            ],
        )

    def _create_stale_provider_group(self, scim_id: str) -> Group:
        """Create a group that is outside the provider's scope (via group_filters) with an
        existing SCIMProviderGroup, simulating a previously synced group now out of scope."""
        self.app.backchannel_providers.remove(self.provider)
        anchor = Group.objects.create(name=generate_id())
        stale = Group.objects.create(name=generate_id())
        self.app.backchannel_providers.add(self.provider)

        self.provider.group_filters.set([anchor])
        SCIMProviderGroup.objects.create(provider=self.provider, group=stale, scim_id=scim_id)
        return stale

    @Mocker()
    def test_sync_cleanup_stale_group_delete(self, mock: Mocker):
        """Stale (out-of-scope) groups are deleted during full sync cleanup"""
        scim_id = generate_id()
        mock.get("https://localhost/ServiceProviderConfig", json={})

        mock.post("https://localhost/Groups", json={"id": generate_id()})
        mock.delete(f"https://localhost/Groups/{scim_id}", status_code=204)
        self._create_stale_provider_group(scim_id)

        scim_sync.send(self.provider.pk).get_result()

        delete_reqs = [r for r in mock.request_history if r.method == "DELETE"]
        self.assertEqual(len(delete_reqs), 1)
        self.assertEqual(delete_reqs[0].url, f"https://localhost/Groups/{scim_id}")
        self.assertFalse(
            SCIMProviderGroup.objects.filter(provider=self.provider, scim_id=scim_id).exists()
        )

    @Mocker()
    def test_sync_cleanup_stale_group_not_found(self, mock: Mocker):
        """Stale group cleanup handles 404 from the remote gracefully"""
        scim_id = generate_id()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.post("https://localhost/Groups", json={"id": generate_id()})
        mock.delete(f"https://localhost/Groups/{scim_id}", status_code=404)
        self._create_stale_provider_group(scim_id)

        scim_sync.send(self.provider.pk).get_result()

        delete_reqs = [r for r in mock.request_history if r.method == "DELETE"]
        self.assertEqual(len(delete_reqs), 1)

        self.assertFalse(
            SCIMProviderGroup.objects.filter(provider=self.provider, scim_id=scim_id).exists()
        )

    @Mocker()
    def test_sync_cleanup_stale_group_transient_error(self, mock: Mocker):
        """Stale group cleanup logs and retries on transient HTTP errors"""
        scim_id = generate_id()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        mock.post("https://localhost/Groups", json={"id": generate_id()})
        mock.delete(f"https://localhost/Groups/{scim_id}", status_code=429)
        self._create_stale_provider_group(scim_id)

        scim_sync.send(self.provider.pk)

        delete_reqs = [r for r in mock.request_history if r.method == "DELETE"]
        self.assertEqual(len(delete_reqs), 1)

    @Mocker()
    def test_sync_cleanup_stale_group_dry_run(self, mock: Mocker):
        """Stale group cleanup skips HTTP DELETE in dry_run mode"""
        self.provider.dry_run = True
        self.provider.save()
        scim_id = generate_id()
        mock.get("https://localhost/ServiceProviderConfig", json={})
        self._create_stale_provider_group(scim_id)

        scim_sync.send(self.provider.pk)

        delete_reqs = [r for r in mock.request_history if r.method == "DELETE"]
        self.assertEqual(len(delete_reqs), 0)
