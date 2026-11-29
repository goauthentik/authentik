from django.db import transaction
from django.utils.text import slugify

from authentik.core.models import Group
from authentik.enterprise.providers.google_workspace.clients.base import GoogleWorkspaceSyncClient
from authentik.enterprise.providers.google_workspace.models import (
    GoogleWorkspaceProvider,
    GoogleWorkspaceProviderGroup,
    GoogleWorkspaceProviderMapping,
    GoogleWorkspaceProviderUser,
)
from authentik.lib.sync.mapper import PropertyMappingManager
from authentik.lib.sync.outgoing.base import Direction
from authentik.lib.sync.outgoing.exceptions import (
    NotFoundSyncException,
    ObjectExistsSyncException,
    TransientSyncException,
)
from authentik.lib.sync.outgoing.models import OutgoingSyncDeleteAction


class GoogleWorkspaceGroupClient(
    GoogleWorkspaceSyncClient[Group, GoogleWorkspaceProviderGroup, dict]
):
    """Google client for groups"""

    connection_type = GoogleWorkspaceProviderGroup
    connection_type_query = "group"
    can_discover = True

    def __init__(self, provider: GoogleWorkspaceProvider) -> None:
        super().__init__(provider)
        self.mapper = PropertyMappingManager(
            self.provider.property_mappings_group.all().order_by("name").select_subclasses(),
            GoogleWorkspaceProviderMapping,
            ["group", "provider", "connection"],
        )

    def to_schema(self, obj: Group, connection: GoogleWorkspaceProviderGroup) -> dict:
        """Convert authentik group"""
        return super().to_schema(
            obj,
            connection=connection,
            email=f"{slugify(obj.name)}@{self.provider.default_group_email_domain}",
        )

    def delete(self, identifier: str):
        """Delete group"""
        GoogleWorkspaceProviderGroup.objects.filter(
            provider=self.provider, google_id=identifier
        ).delete()
        if self.provider.group_delete_action == OutgoingSyncDeleteAction.DELETE:
            return self._request(self.directory_service.groups().delete(groupKey=identifier))

    def create(self, group: Group):
        """Create group from scratch and create a connection object"""
        google_group = self.to_schema(group, None)
        self.check_email_valid(google_group["email"])
        with transaction.atomic():
            try:
                response = self._request(self.directory_service.groups().insert(body=google_group))
            except ObjectExistsSyncException as exc:
                # group already exists in google workspace, so we can connect them manually
                # for groups we need to fetch the group from google as we connect on
                # ID and not group email
                try:
                    group_data = self._request(
                        self.directory_service.groups().get(groupKey=google_group["email"])
                    )
                except NotFoundSyncException:
                    group_data = None
                # A user has the address, or it is an alias of another group
                if not group_data or group_data["email"].lower() != google_group["email"].lower():
                    raise exc
                return GoogleWorkspaceProviderGroup.objects.create(
                    provider=self.provider,
                    group=group,
                    google_id=group_data["id"],
                    attributes=group_data,
                )
            else:
                return GoogleWorkspaceProviderGroup.objects.create(
                    provider=self.provider,
                    group=group,
                    google_id=response["id"],
                    attributes=response,
                )

    def update(self, group: Group, connection: GoogleWorkspaceProviderGroup):
        """Update existing group"""
        google_group = self.to_schema(group, connection)
        self.check_email_valid(google_group["email"])
        try:
            response = self._request(
                self.directory_service.groups().update(
                    groupKey=connection.google_id,
                    body=google_group,
                )
            )
            connection.attributes = response
            connection.save()
        except NotFoundSyncException:
            # Resource missing is handled by self.write, which will re-create the group
            raise

    def write(self, obj: Group):
        google_group, created = super().write(obj)
        self.create_sync_members(obj, google_group)
        return google_group, created

    def create_sync_members(self, obj: Group, google_group: GoogleWorkspaceProviderGroup):
        """Sync all members after a group was created"""
        users = list(obj.users.order_by("id").values_list("id", flat=True))
        connections = GoogleWorkspaceProviderUser.objects.filter(
            provider=self.provider, user__pk__in=users
        ).values_list("google_id", flat=True)
        self._patch(google_group.google_id, Direction.add, connections)

    def update_group(self, group: Group, action: Direction, users_set: set[int]):
        """Update a groups members"""
        if action == Direction.add:
            return self._patch_add_users(group, users_set)
        if action == Direction.remove:
            return self._patch_remove_users(group, users_set)

    def _patch(self, google_group_id: str, direction: Direction, members: list[str]):
        for user in members:
            try:
                if direction == Direction.add:
                    self._request(
                        self.directory_service.members().insert(
                            groupKey=google_group_id, body={"email": user}
                        )
                    )
                if direction == Direction.remove:
                    self._request(
                        self.directory_service.members().delete(
                            groupKey=google_group_id, memberKey=user
                        )
                    )
            except ObjectExistsSyncException:
                pass
            except NotFoundSyncException:
                # A user who isn't a member anymore doesn't need to be removed
                if direction != Direction.remove:
                    raise
            except TransientSyncException:
                raise

    def _patch_add_users(self, group: Group, users_set: set[int]):
        """Add users in users_set to group"""
        if len(users_set) < 1:
            return
        google_group = GoogleWorkspaceProviderGroup.objects.filter(
            provider=self.provider, group=group
        ).first()
        if not google_group:
            self.logger.warning(
                "could not sync group membership, group does not exist", group=group
            )
            return
        user_ids = list(
            GoogleWorkspaceProviderUser.objects.filter(
                user__pk__in=users_set, provider=self.provider
            ).values_list("google_id", flat=True)
        )
        if len(user_ids) < 1:
            return
        self._patch(google_group.google_id, Direction.add, user_ids)

    def _patch_remove_users(self, group: Group, users_set: set[int]):
        """Remove users in users_set from group"""
        if len(users_set) < 1:
            return
        google_group = GoogleWorkspaceProviderGroup.objects.filter(
            provider=self.provider, group=group
        ).first()
        if not google_group:
            self.logger.warning(
                "could not sync group membership, group does not exist", group=group
            )
            return
        user_ids = list(
            GoogleWorkspaceProviderUser.objects.filter(
                user__pk__in=users_set, provider=self.provider
            ).values_list("google_id", flat=True)
        )
        if len(user_ids) < 1:
            return
        self._patch(google_group.google_id, Direction.remove, user_ids)

    def discover(self):
        """Iterate through all groups and connect them with authentik groups if possible"""
        request = self.directory_service.groups().list(
            customer="my_customer", maxResults=500, orderBy="email"
        )
        while request:
            response = request.execute()
            self._discover_groups(response.get("groups", []))
            request = self.directory_service.groups().list_next(
                previous_request=request, previous_response=response
            )

    def _discover_groups(self, google_groups: list[dict]):
        """Connect a page of Google groups with authentik groups"""
        by_id = {group["id"]: group for group in google_groups}
        # Refresh connected groups, and match the others by name
        known = list(
            GoogleWorkspaceProviderGroup.objects.filter(
                provider=self.provider, google_id__in=list(by_id)
            )
        )
        for connection in known:
            connection.attributes = by_id[connection.google_id]
        GoogleWorkspaceProviderGroup.objects.bulk_update(known, ["attributes"])
        known_ids = {connection.google_id for connection in known}
        new = [group for group in google_groups if group["id"] not in known_ids]
        if not new:
            return
        matches: dict[str, Group] = {}
        for group in self.provider.get_object_qs(Group, name__in={group["name"] for group in new}):
            # Keep the first group (by primary key) with that name
            matches.setdefault(group.name, group)
        for google_group in new:
            if match := matches.get(google_group["name"]):
                GoogleWorkspaceProviderGroup.objects.update_or_create(
                    provider=self.provider,
                    group=match,
                    google_id=google_group["id"],
                    defaults={"attributes": google_group},
                )

    def update_single_attribute(self, connection: GoogleWorkspaceProviderUser):
        group = self.directory_service.groups().get(connection.google_id)
        connection.attributes = group
