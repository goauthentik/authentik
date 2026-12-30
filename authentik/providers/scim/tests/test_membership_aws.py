"""SCIM membership tests for AWS IAM Identity Center"""

from json import loads
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from requests_mock import Mocker

from authentik.admin.models import SystemSettings
from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Application, Group, User
from authentik.lib.generators import generate_id
from authentik.providers.scim.clients.schema import ServiceProviderConfiguration
from authentik.providers.scim.models import (
    SCIMCompatibilityMode,
    SCIMMapping,
    SCIMProvider,
    SCIMProviderGroup,
    SCIMProviderUser,
)

GROUP_SCIM_ID = "aws-group"


@patch("authentik.providers.scim.clients.base.SCIMClient.can_discover", False)
class SCIMMembershipAWSTests(TestCase):
    """AWS accepts up to 100 membership changes per PATCH request, but advertises
    `bulk.maxOperations` of 1, which must not result in one request per member."""

    @apply_blueprint("system/providers-scim.yaml")
    def setUp(self) -> None:
        cache.clear()
        SystemSettings.objects.update(avatars="none")
        User.objects.all().exclude_anonymous().delete()
        Group.objects.all().delete()
        # Objects are created before the provider, so that no sync signals are sent
        self.group = Group.objects.create(name=generate_id())
        self.provider = SCIMProvider.objects.create(
            name=generate_id(),
            url="https://localhost",
            token=generate_id(),
            compatibility_mode=SCIMCompatibilityMode.AWS,
        )
        self.provider.property_mappings.add(
            SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/user")
        )
        self.provider.property_mappings_group.add(
            SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/group")
        )
        app = Application.objects.create(name=generate_id(), slug=generate_id())
        app.backchannel_providers.add(self.provider)
        self.connection = SCIMProviderGroup.objects.create(
            provider=self.provider, group=self.group, scim_id=GROUP_SCIM_ID
        )

    def mock_aws(self, mock: Mocker, remote_members: list[str]):
        """Mock the endpoints used by AWS group membership sync"""
        config = ServiceProviderConfiguration.default()
        config.patch.supported = True
        config.filter.supported = True
        config.bulk.maxOperations = 1
        mock.get("https://localhost/ServiceProviderConfig", json=config.model_dump())
        mock.get(
            "https://localhost/Users",
            json={"Resources": [{"id": member, "userName": member} for member in remote_members]},
        )
        mock.patch(f"https://localhost/Groups/{GROUP_SCIM_ID}", status_code=204)

    def create_synced_users(self, count: int) -> list[User]:
        """Create users which already exist in AWS"""
        users = User.objects.bulk_create(
            [User(username=f"user-{idx}-{generate_id(5)}") for idx in range(count)]
        )
        SCIMProviderUser.objects.bulk_create(
            [
                SCIMProviderUser(provider=self.provider, user=user, scim_id=user.username)
                for user in users
            ]
        )
        return users

    def patch_requests(self, mock: Mocker) -> list[dict]:
        """Bodies of all PATCH requests sent"""
        return [loads(req.body) for req in mock.request_history if req.method == "PATCH"]

    def assert_member_batches(self, requests: list[dict], op: str, sizes: list[int]):
        """Each request contains exactly one operation with a list of members"""
        self.assertEqual(len(requests), len(sizes))
        for request, size in zip(requests, sizes, strict=True):
            self.assertEqual(len(request["Operations"]), 1)
            operation = request["Operations"][0]
            self.assertEqual(operation["op"], op)
            self.assertEqual(operation["path"], "members")
            self.assertEqual(len(operation["value"]), size)

    @Mocker()
    def test_compare_users_add_batched(self, mock: Mocker):
        """Missing members are added with up to 100 members per request"""
        users = self.create_synced_users(150)
        self.group.users.add(*users)
        self.mock_aws(mock, [])

        self.provider.client_for_model(Group).patch_compare_users(self.group)

        requests = self.patch_requests(mock)
        self.assert_member_batches(requests, "add", [100, 50])
        self.assertCountEqual(
            [member["value"] for req in requests for member in req["Operations"][0]["value"]],
            [user.username for user in users],
        )

    @Mocker()
    def test_compare_users_remove_batched(self, mock: Mocker):
        """Stale members are removed with up to 100 members per request"""
        self.mock_aws(mock, [f"stale-{idx}" for idx in range(150)])

        self.provider.client_for_model(Group).patch_compare_users(self.group)

        self.assert_member_batches(self.patch_requests(mock), "remove", [100, 50])

    @Mocker()
    def test_compare_users_remove_all_split(self, mock: Mocker):
        """Removing all members of a group is never sent in a single request"""
        self.mock_aws(mock, ["stale-1", "stale-2", "stale-3"])

        self.provider.client_for_model(Group).patch_compare_users(self.group)

        self.assert_member_batches(self.patch_requests(mock), "remove", [2, 1])

    @Mocker()
    def test_compare_users_add_and_remove(self, mock: Mocker):
        """Adds are sent before removes, so removing all previous members is a single request"""
        users = self.create_synced_users(2)
        self.group.users.add(*users)
        self.mock_aws(mock, ["stale-1", "stale-2"])

        self.provider.client_for_model(Group).patch_compare_users(self.group)

        requests = self.patch_requests(mock)
        self.assertEqual(len(requests), 2)
        self.assert_member_batches(requests[:1], "add", [2])
        self.assert_member_batches(requests[1:], "remove", [2])

    @Mocker()
    def test_compare_users_in_sync(self, mock: Mocker):
        """No PATCH requests are sent when members already match"""
        users = self.create_synced_users(3)
        self.group.users.add(*users)
        self.mock_aws(mock, [user.username for user in users])

        self.provider.client_for_model(Group).patch_compare_users(self.group)

        self.assertEqual(self.patch_requests(mock), [])

    @Mocker()
    def test_patch_add_users_batched(self, mock: Mocker):
        """Membership signals add members in batches of 100"""
        users = self.create_synced_users(101)
        self.mock_aws(mock, [])

        self.provider.client_for_model(Group)._patch_add_users(
            self.connection, {user.pk for user in users}
        )

        self.assert_member_batches(self.patch_requests(mock), "add", [100, 1])

    @Mocker()
    def test_patch_remove_users(self, mock: Mocker):
        """Members are removed with a list of members as documented by AWS"""
        users = self.create_synced_users(2)
        self.mock_aws(mock, [])

        self.provider.client_for_model(Group)._patch_remove_users(
            self.connection, {user.pk for user in users}
        )

        requests = self.patch_requests(mock)
        self.assert_member_batches(requests, "remove", [2])
        self.assertCountEqual(
            [member["value"] for member in requests[0]["Operations"][0]["value"]],
            [user.username for user in users],
        )

    @Mocker()
    def test_update_attributes_single_request(self, mock: Mocker):
        """displayName and externalId are updated with a single PATCH request"""
        self.connection.attributes = {"displayName": "old-name"}
        self.connection.save()
        self.mock_aws(mock, [])

        self.provider.client_for_model(Group).update(self.group, self.connection)

        requests = self.patch_requests(mock)
        self.assertEqual(len(requests), 1)
        self.assertEqual(
            [(op["op"], op["path"]) for op in requests[0]["Operations"]],
            [("replace", "displayName"), ("replace", "externalId")],
        )

    @Mocker()
    def test_compare_users_members_paginated(self, mock: Mocker):
        """AWS doesn't return members with the group, they're listed via a users filter with
        cursor-based pagination"""
        users = self.create_synced_users(3)
        self.group.users.add(*users[:2])
        self.mock_aws(mock, [])
        mock.get(
            "https://localhost/Users",
            [
                {
                    "json": {
                        "Resources": [{"id": users[0].username, "userName": users[0].username}],
                        "nextCursor": "page2",
                    }
                },
                {
                    "json": {
                        "Resources": [{"id": users[2].username, "userName": users[2].username}],
                    }
                },
            ],
        )

        self.provider.client_for_model(Group).patch_compare_users(self.group)

        list_requests = [
            req.qs for req in mock.request_history if req.path == "/users" and req.method == "GET"
        ]
        self.assertEqual(len(list_requests), 2)
        for qs, cursor in zip(list_requests, ["", "page2"], strict=True):
            self.assertEqual(qs.get("cursor", [""]), [cursor])
            self.assertEqual(qs["filter"], [f'groups.value eq "{GROUP_SCIM_ID}"'])
        requests = self.patch_requests(mock)
        self.assertEqual(len(requests), 2)
        self.assert_member_batches(requests[:1], "add", [1])
        self.assertEqual(requests[0]["Operations"][0]["value"], [{"value": users[1].username}])
        self.assert_member_batches(requests[1:], "remove", [1])
        self.assertEqual(requests[1]["Operations"][0]["value"], [{"value": users[2].username}])
