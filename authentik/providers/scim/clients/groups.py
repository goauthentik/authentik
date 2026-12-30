"""Group client"""

from copy import deepcopy
from itertools import batched
from typing import Any

from django.db import transaction
from django.db.models import QuerySet
from pydantic import ValidationError

from authentik.core.models import Group
from authentik.lib.merge import MERGE_LIST_UNIQUE
from authentik.lib.sync.mapper import PropertyMappingManager
from authentik.lib.sync.outgoing.base import Direction
from authentik.lib.sync.outgoing.exceptions import (
    NotFoundSyncException,
    ObjectExistsSyncException,
    StopSync,
)
from authentik.lib.sync.outgoing.models import OutgoingSyncDeleteAction
from authentik.policies.utils import delete_none_values
from authentik.providers.scim.clients.base import SCIMClient
from authentik.providers.scim.clients.exceptions import SCIMRequestException
from authentik.providers.scim.clients.schema import (
    SCIM_GROUP_SCHEMA,
    GroupMember,
    PatchOp,
    PatchOperation,
    PatchRequest,
)
from authentik.providers.scim.clients.schema import Group as SCIMGroupSchema
from authentik.providers.scim.clients.schema import User as SCIMUserSchema
from authentik.providers.scim.models import (
    SCIMCompatibilityMode,
    SCIMMapping,
    SCIMProvider,
    SCIMProviderGroup,
    SCIMProviderUser,
)

# https://docs.aws.amazon.com/singlesignon/latest/developerguide/patchgroup.html
AWS_MAX_MEMBERSHIP_CHANGES = 100


class SCIMGroupClient(SCIMClient[Group, SCIMProviderGroup, SCIMGroupSchema]):
    """SCIM client for groups"""

    connection_type = SCIMProviderGroup
    connection_type_query = "group"
    mapper: PropertyMappingManager

    def __init__(self, provider: SCIMProvider):
        super().__init__(provider)
        self.mapper = PropertyMappingManager(
            self.provider.property_mappings_group.all().order_by("name").select_subclasses(),
            SCIMMapping,
            ["group", "provider", "connection"],
        )

    def _create_group_member(self, id: str) -> GroupMember:
        member = GroupMember(value=id)
        # https://developer.webex.com/admin/docs/api/v1/scim-2-groups/create-a-group
        if self.provider.compatibility_mode == SCIMCompatibilityMode.WEBEX:
            member.type = "user"
        return member

    def to_schema(self, obj: Group, connection: SCIMProviderGroup) -> SCIMGroupSchema:
        """Convert authentik user into SCIM"""
        raw_scim_group = super().to_schema(obj, connection)
        try:
            scim_group = SCIMGroupSchema.model_validate(delete_none_values(raw_scim_group))
        except ValidationError as exc:
            raise StopSync(exc, obj) from exc
        if SCIM_GROUP_SCHEMA not in scim_group.schemas:
            scim_group.schemas.insert(0, SCIM_GROUP_SCHEMA)
        # As this might be unset, we need to tell pydantic it's set so ensure the schemas
        # are included, even if its just the defaults
        scim_group.schemas = list(scim_group.schemas)
        if not scim_group.externalId:
            scim_group.externalId = str(obj.pk)

        if not self._config.patch.supported:
            users = list(obj.users.order_by("id").values_list("id", flat=True))
            member_ids = SCIMProviderUser.objects.filter(
                provider=self.provider, user__pk__in=users
            ).values_list("scim_id", flat=True)
            # The member list is also sent when it is empty, as without PATCH that is the only
            # way to remove the last member of a group
            scim_group.members = [self._create_group_member(x) for x in member_ids]
        else:
            del scim_group.members
        return scim_group

    def delete(self, identifier: str):
        """Delete group"""
        SCIMProviderGroup.objects.filter(provider=self.provider, scim_id=identifier).delete()
        if self.provider.group_delete_action == OutgoingSyncDeleteAction.DELETE:
            return self._request("DELETE", f"/Groups/{identifier}")

    def create(self, group: Group):
        """Create group from scratch and create a connection object"""
        scim_group = self.to_schema(group, None)
        payload = scim_group.model_dump(mode="json", exclude_unset=True)
        connection = None
        with transaction.atomic():
            try:
                response = self._request("POST", "/Groups", json=payload)
            except ObjectExistsSyncException as exc:
                remote_group = self.find_conflicting(
                    "/Groups", "displayName", scim_group.displayName
                )
                if not remote_group:
                    raise exc
                connection = SCIMProviderGroup.objects.create(
                    provider=self.provider,
                    group=group,
                    scim_id=remote_group["id"],
                    attributes=remote_group,
                )
            else:
                scim_id = response.get("id")
                if not scim_id or scim_id == "":
                    raise StopSync("SCIM Response with missing or invalid `id`")
                connection = SCIMProviderGroup.objects.create(
                    provider=self.provider,
                    group=group,
                    scim_id=scim_id,
                    attributes=payload | response,
                )
        # Members are only sent separately when PATCH is supported, as to_schema otherwise
        # includes them in the request above
        if self._config.patch.supported:
            users = list(group.users.order_by("id").values_list("id", flat=True))
            self._patch_add_users(connection, users)
        return connection

    @staticmethod
    def _member_ids(group: dict[str, Any]) -> set[str]:
        """Get the IDs of a serialized group's members"""
        return {member["value"] for member in group.get("members") or [] if member.get("value")}

    def diff(self, local_created: dict[str, Any], connection: SCIMProviderGroup):
        """Check if a group is different than what we last wrote to the remote system.
        Returns true if there is a difference in data."""
        local_known = connection.attributes
        if "members" in local_created:
            # Members are compared by ID, as the remote system may return them with additional
            # attributes, and as merging lists cannot detect a removed member. A recorded state
            # without a member list cannot prove the members are unchanged.
            if "members" not in local_known:
                return True
            if self._member_ids(local_created) != self._member_ids(local_known):
                return True
        local_created = {key: value for key, value in local_created.items() if key != "members"}
        local_updated = deepcopy(local_known)
        MERGE_LIST_UNIQUE.merge(local_updated, local_created)
        return self._json_encoder.encode(local_updated) != self._json_encoder.encode(local_known)

    def update(self, group: Group, connection: SCIMProviderGroup):
        """Update existing group"""
        scim_group = self.to_schema(group, connection)
        scim_group.id = connection.scim_id
        payload = scim_group.model_dump(mode="json", exclude_unset=True)
        if not self.diff(payload, connection):
            self.logger.debug("Skipping group write as data has not changed")
            return self.patch_compare_users(group)
        try:
            if self._config.patch.supported:
                return self._update_patch(group, payload, connection)
            return self._update_put(group, payload, connection)
        except NotFoundSyncException:
            # Resource missing is handled by self.write, which will re-create the group
            raise

    def _update_patch(self, group: Group, payload: dict[str, Any], connection: SCIMProviderGroup):
        """Apply provider-specific PATCH requests"""
        match connection.provider.compatibility_mode:
            case SCIMCompatibilityMode.AWS:
                self._update_patch_aws(payload, connection)
            case _:
                self._update_patch_general(payload, connection)
        return self.patch_compare_users(group)

    def _update_patch_aws(self, payload: dict[str, Any], connection: SCIMProviderGroup):
        """Run PATCH requests for supported attributes"""
        response = self._patch_request(
            connection.scim_id,
            *[
                PatchOperation(
                    op=PatchOp.replace,
                    path=attr,
                    value=payload[attr],
                )
                for attr in ("displayName", "externalId")
            ],
        )
        self._record_written_state(connection, payload, response)

    def _update_patch_general(self, payload: dict[str, Any], connection: SCIMProviderGroup):
        """Update a group via PATCH request"""
        # Patch group's attributes instead of replacing it and re-adding users if we can
        value = {key: value for key, value in payload.items() if key != "id"}
        response = self._request(
            "PATCH",
            f"/Groups/{connection.scim_id}",
            json=PatchRequest(
                Operations=[
                    PatchOperation(
                        op=PatchOp.replace,
                        path=None,
                        value=value,
                    )
                ]
            ).model_dump(
                mode="json",
                exclude_unset=True,
                exclude_none=True,
            ),
        )
        self._record_written_state(connection, payload, response)

    def _record_written_state(
        self, connection: SCIMProviderGroup, payload: dict[str, Any], response: dict[str, Any]
    ):
        """Remember what we wrote to the remote system, so that writes which would not change
        anything can be skipped. The response takes precedence over the sent payload, but cannot
        be recorded alone: servers may answer 204 No Content or omit attributes such as the
        member list."""
        connection.attributes = payload | response
        connection.save()

    def _update_put(self, group: Group, payload: dict[str, Any], connection: SCIMProviderGroup):
        """Update a group via PUT request"""
        try:
            response = self._request("PUT", f"/Groups/{connection.scim_id}", json=payload)
            self._record_written_state(connection, payload, response)
            return self.patch_compare_users(group)
        except SCIMRequestException, ObjectExistsSyncException:
            # Some providers don't support PUT on groups, so this is mainly a fix for the initial
            # sync, send patch add requests for all the users the group currently has
            return self._update_patch(group, payload, connection)

    def update_group(self, group: Group, action: Direction, users_set: set[int]):
        """Update a group, either using PUT to replace it or PATCH if supported"""
        scim_group = SCIMProviderGroup.objects.filter(provider=self.provider, group=group).first()
        if not scim_group:
            self.logger.warning(
                "could not sync group membership, group does not exist", group=group
            )
            return
        if self._config.patch.supported:
            if action == Direction.add:
                return self._patch_add_users(scim_group, users_set)
            if action == Direction.remove:
                return self._patch_remove_users(scim_group, users_set)
        try:
            return self.write(group)
        except SCIMRequestException as exc:
            if self._config.is_fallback:
                # Assume that provider does not support PUT and also doesn't support
                # ServiceProviderConfig, so try PATCH as a fallback
                if action == Direction.add:
                    return self._patch_add_users(scim_group, users_set)
                if action == Direction.remove:
                    return self._patch_remove_users(scim_group, users_set)
            raise exc

    def _patch_chunked(
        self,
        group_id: str,
        *ops: PatchOperation,
    ):
        """Helper function that chunks patch requests based on the maxOperations attribute.
        This is not strictly according to specs but there's nothing in the schema that allows the
        us to know what the maximum patch operations per request should be."""
        chunk_size = self._config.bulk.maxOperations
        if chunk_size < 1:
            chunk_size = len(ops)
        if len(ops) < 1:
            return
        for chunk in batched(ops, chunk_size, strict=False):
            req = PatchRequest(Operations=list(chunk))
            self._request(
                "PATCH",
                f"/Groups/{group_id}",
                json=req.model_dump(mode="json", exclude_none=True),
            )

    def _patch_request(self, group_id: str, *ops: PatchOperation) -> dict[str, Any]:
        """Send all operations in a single PATCH request"""
        return self._request(
            "PATCH",
            f"/Groups/{group_id}",
            json=PatchRequest(Operations=list(ops)).model_dump(mode="json", exclude_none=True),
        )

    def _patch_members_aws(
        self,
        group_id: str,
        op: PatchOp,
        member_ids: list[str],
        removes_all_members: bool = False,
    ):
        """AWS accepts up to 100 membership changes per request as a single operation with a
        list of members, while its `bulk.maxOperations` of 1 would send one request per member.
        Removing all memberships of a group in a single request is rejected with HTTP 400, so
        when `removes_all_members` is set, the last member is removed in a separate request."""
        chunks = [
            list(chunk) for chunk in batched(member_ids, AWS_MAX_MEMBERSHIP_CHANGES, strict=False)
        ]
        if removes_all_members and len(chunks) == 1 and len(chunks[0]) > 1:
            chunks = [chunks[0][:-1], chunks[0][-1:]]
        for chunk in chunks:
            self._patch_request(
                group_id,
                PatchOperation(
                    op=op,
                    path="members",
                    value=[{"value": member_id} for member_id in chunk],
                ),
            )

    def _get_members_aws(self, group_id: str) -> list[str]:
        """AWS doesn't return members when getting a group, so get them by listing the users
        which are members of the group"""
        return [
            SCIMUserSchema.model_validate(user).id
            for user in self.paginate_resources_cursor(
                "/Users", filter=f'groups.value eq "{group_id}"'
            )
        ]

    def _get_members(self, group_id: str) -> list[str]:
        """Get the IDs of the current members of a remote group"""
        if self.provider.compatibility_mode == SCIMCompatibilityMode.AWS:
            return self._get_members_aws(group_id)
        current_group = SCIMGroupSchema.model_validate(self._request("GET", f"/Groups/{group_id}"))
        return [member.value for member in current_group.members or []]

    def _patch_add_member(self, user_id: str) -> PatchOperation:
        """Build a patch operation that adds a member to a group"""
        return PatchOperation(
            op=PatchOp.add,
            path="members",
            value=[
                self._create_group_member(user_id).model_dump(
                    mode="json",
                    exclude_unset=True,
                )
            ],
        )

    def _patch_remove_member(self, user_id: str) -> PatchOperation:
        """Build a patch operation that removes a member from a group"""
        return PatchOperation(
            op=PatchOp.remove,
            path=f'members[value eq "{user_id}"]',
        )

    @transaction.atomic
    def patch_compare_users(self, group: Group):
        """Compare users with a SCIM group and add/remove any differences"""
        # Get scim group first
        scim_group = SCIMProviderGroup.objects.filter(provider=self.provider, group=group).first()
        if not scim_group:
            self.logger.warning(
                "could not sync group membership, group does not exist", group=group
            )
            return
        # Get a list of all users in the authentik group
        raw_users_should = list(group.users.order_by("id").values_list("id", flat=True))
        # Lookup the SCIM IDs of the users
        users_should: list[str] = list(
            SCIMProviderUser.objects.filter(
                user__pk__in=raw_users_should, provider=self.provider
            ).values_list("scim_id", flat=True)
        )
        if len(raw_users_should) != len(users_should):
            self.logger.warning(
                "User count mismatch, not all users in the group are synced to SCIM yet.",
                group=group,
            )
        # Get current group status
        current_member_ids = self._get_members(scim_group.scim_id)
        users_to_add = []
        users_to_remove = []
        # Check users currently in group and if they shouldn't be in the group and remove them
        for user in current_member_ids:
            if user not in users_should:
                users_to_remove.append(user)
        # Check users that should be in the group and add them
        existing_member_ids = set(current_member_ids)
        for user in users_should:
            if user not in existing_member_ids:
                users_to_add.append(user)
        # Only send request if we need to make changes
        if len(users_to_add) < 1 and len(users_to_remove) < 1:
            return
        if self.provider.compatibility_mode == SCIMCompatibilityMode.AWS:
            self._patch_members_aws(scim_group.scim_id, PatchOp.add, users_to_add)
            self._patch_members_aws(
                scim_group.scim_id,
                PatchOp.remove,
                users_to_remove,
                # Adds are sent first, so only without them all memberships could be removed
                removes_all_members=not users_to_add
                and len(users_to_remove) == len(existing_member_ids),
            )
            return
        return self._patch_chunked(
            scim_group.scim_id,
            *[self._patch_add_member(x) for x in users_to_add],
            *[self._patch_remove_member(x) for x in users_to_remove],
        )

    def _patch_add_users(self, scim_group: SCIMProviderGroup, users_set: set[int]):
        """Add users in users_set to group"""
        if len(users_set) < 1:
            return
        user_ids = list(
            SCIMProviderUser.objects.filter(
                user__pk__in=users_set, provider=self.provider
            ).values_list("scim_id", flat=True)
        )
        if len(user_ids) < 1:
            return
        if self.provider.compatibility_mode == SCIMCompatibilityMode.AWS:
            self._patch_members_aws(scim_group.scim_id, PatchOp.add, user_ids)
            return
        self._patch_chunked(
            scim_group.scim_id,
            *[self._patch_add_member(x) for x in user_ids],
        )

    def _patch_remove_users(self, scim_group: SCIMProviderGroup, users_set: set[int]):
        """Remove users in users_set from group"""
        if len(users_set) < 1:
            return
        user_ids = list(
            SCIMProviderUser.objects.filter(
                user__pk__in=users_set, provider=self.provider
            ).values_list("scim_id", flat=True)
        )
        if len(user_ids) < 1:
            return
        if self.provider.compatibility_mode == SCIMCompatibilityMode.AWS:
            # AWS documents removals as a list of members, not as a filter in `path`
            self._patch_members_aws(scim_group.scim_id, PatchOp.remove, user_ids)
            return
        self._patch_chunked(
            scim_group.scim_id,
            *[self._patch_remove_member(x) for x in user_ids],
        )

    def discover(self):
        groups = self.provider.get_object_qs(Group)
        for group in self.paginate_resources("/Groups"):
            try:
                self._discover_group_single(group, groups)
            except ValidationError:
                self.logger.warning("failed to discover group", scim_group=group.get("externalId"))

    def _discover_group_single(self, group: dict, groups: QuerySet[Group]):
        scim_group = SCIMGroupSchema.model_validate(group)
        if SCIMProviderGroup.objects.filter(scim_id=scim_group.id, provider=self.provider).exists():
            return
        # Only adopt groups that this provider is configured to manage.
        ak_group = groups.filter(name=scim_group.displayName).first()
        if not ak_group:
            return
        SCIMProviderGroup.objects.create(
            provider=self.provider,
            group=ak_group,
            scim_id=scim_group.id,
            attributes=group,
        )
