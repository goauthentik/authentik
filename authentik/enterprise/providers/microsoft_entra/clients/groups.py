from deepmerge import always_merger
from django.db import transaction
from msgraph.generated.groups.groups_request_builder import GroupsRequestBuilder
from msgraph.generated.models.group import Group as MSGroup
from msgraph.generated.models.reference_create import ReferenceCreate

from authentik.core.models import Group
from authentik.enterprise.providers.microsoft_entra.clients.base import (
    DISCOVERY_PAGE_SIZE,
    MicrosoftEntraSyncClient,
    entity_as_dict,
)
from authentik.enterprise.providers.microsoft_entra.models import (
    MicrosoftEntraProvider,
    MicrosoftEntraProviderGroup,
    MicrosoftEntraProviderMapping,
    MicrosoftEntraProviderUser,
)
from authentik.lib.sync.mapper import PropertyMappingManager
from authentik.lib.sync.outgoing.base import Direction
from authentik.lib.sync.outgoing.exceptions import (
    NotFoundSyncException,
    ObjectExistsSyncException,
    StopSync,
    TransientSyncException,
)
from authentik.lib.sync.outgoing.models import OutgoingSyncDeleteAction


class MicrosoftEntraGroupClient(
    MicrosoftEntraSyncClient[Group, MicrosoftEntraProviderGroup, MSGroup]
):
    """Microsoft client for groups"""

    connection_type = MicrosoftEntraProviderGroup
    connection_type_query = "group"
    can_discover = True

    def __init__(self, provider: MicrosoftEntraProvider) -> None:
        super().__init__(provider)
        self.mapper = PropertyMappingManager(
            self.provider.property_mappings_group.all().order_by("name").select_subclasses(),
            MicrosoftEntraProviderMapping,
            ["group", "provider", "connection"],
        )

    def to_schema(self, obj: Group, connection: MicrosoftEntraProviderGroup) -> MSGroup:
        """Convert authentik group"""
        raw_microsoft_group = super().to_schema(obj, connection)
        try:
            return MSGroup(**raw_microsoft_group)
        except TypeError as exc:
            raise StopSync(exc, obj) from exc

    def delete(self, identifier: str):
        """Delete group"""
        MicrosoftEntraProviderGroup.objects.filter(
            provider=self.provider, microsoft_id=identifier
        ).delete()
        if self.provider.group_delete_action == OutgoingSyncDeleteAction.DELETE:
            return self._request(self.client.groups.by_group_id(identifier).delete())

    def create(self, group: Group):
        """Create group from scratch and create a connection object"""
        microsoft_group = self.to_schema(group, None)
        with transaction.atomic():
            try:
                response = self._request(self.client.groups.post(microsoft_group))
            except ObjectExistsSyncException as exc:
                # group already exists in microsoft entra, so we can connect them manually
                # for groups we need to fetch the group from microsoft as we connect on
                # ID and not group email
                query_params = GroupsRequestBuilder.GroupsRequestBuilderGetQueryParameters(
                    filter=f"displayName eq '{microsoft_group.display_name}'",
                )
                request_configuration = (
                    GroupsRequestBuilder.GroupsRequestBuilderGetRequestConfiguration(
                        query_parameters=query_params,
                    )
                )
                group_data = self._request(self.client.groups.get(request_configuration))
                if not group_data.value:
                    raise exc
                ms_group = group_data.value[0]
                return MicrosoftEntraProviderGroup.objects.create(
                    provider=self.provider,
                    group=group,
                    microsoft_id=ms_group.id,
                    attributes=entity_as_dict(ms_group),
                )
            else:
                return MicrosoftEntraProviderGroup.objects.create(
                    provider=self.provider,
                    group=group,
                    microsoft_id=response.id,
                    attributes=entity_as_dict(response),
                )

    def update(self, group: Group, connection: MicrosoftEntraProviderGroup):
        """Update existing group"""
        microsoft_group = self.to_schema(group, connection)
        microsoft_group.id = connection.microsoft_id
        try:
            response = self._request(
                self.client.groups.by_group_id(connection.microsoft_id).patch(microsoft_group)
            )
            if response:
                always_merger.merge(connection.attributes, entity_as_dict(response))
                connection.save()
        except NotFoundSyncException:
            # Resource missing is handled by self.write, which will re-create the group
            raise

    def write(self, obj: Group):
        microsoft_group, created = super().write(obj)
        self.create_sync_members(obj, microsoft_group)
        return microsoft_group, created

    def create_sync_members(self, obj: Group, microsoft_group: MicrosoftEntraProviderGroup):
        """Add members that are missing from the Microsoft group"""
        users = list(obj.users.order_by("id").values_list("id", flat=True))
        connections = MicrosoftEntraProviderUser.objects.filter(
            provider=self.provider, user__pk__in=users
        ).values_list("microsoft_id", flat=True)
        if not connections:
            return
        # Graph answers adding an existing member with a generic 400, so skip existing members
        members = self.client.groups.by_group_id(microsoft_group.microsoft_id).members
        page = self._request(members.get())
        existing = {member.id for member in page.value}
        while page.odata_next_link:
            page = self._request(members.with_url(page.odata_next_link).get())
            existing.update(member.id for member in page.value)
        self._patch(
            microsoft_group.microsoft_id,
            Direction.add,
            [connection for connection in connections if connection not in existing],
        )

    def update_group(self, group: Group, action: Direction, users_set: set[int]):
        """Update a groups members"""
        if action == Direction.add:
            return self._patch_add_users(group, users_set)
        if action == Direction.remove:
            return self._patch_remove_users(group, users_set)

    def _patch(self, microsoft_group_id: str, direction: Direction, members: list[str]):
        for user in members:
            try:
                if direction == Direction.add:
                    request_body = ReferenceCreate(
                        odata_id=f"https://graph.microsoft.com/v1.0/directoryObjects/{user}",
                    )
                    self._request(
                        self.client.groups.by_group_id(microsoft_group_id).members.ref.post(
                            request_body
                        )
                    )
                if direction == Direction.remove:
                    self._request(
                        self.client.groups.by_group_id(microsoft_group_id)
                        .members.by_directory_object_id(user)
                        .ref.delete()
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
        microsoft_group = MicrosoftEntraProviderGroup.objects.filter(
            provider=self.provider, group=group
        ).first()
        if not microsoft_group:
            self.logger.warning(
                "could not sync group membership, group does not exist", group=group
            )
            return
        user_ids = list(
            MicrosoftEntraProviderUser.objects.filter(
                user__pk__in=users_set, provider=self.provider
            ).values_list("microsoft_id", flat=True)
        )
        if len(user_ids) < 1:
            return
        self._patch(microsoft_group.microsoft_id, Direction.add, user_ids)

    def _patch_remove_users(self, group: Group, users_set: set[int]):
        """Remove users in users_set from group"""
        if len(users_set) < 1:
            return
        microsoft_group = MicrosoftEntraProviderGroup.objects.filter(
            provider=self.provider, group=group
        ).first()
        if not microsoft_group:
            self.logger.warning(
                "could not sync group membership, group does not exist", group=group
            )
            return
        user_ids = list(
            MicrosoftEntraProviderUser.objects.filter(
                user__pk__in=users_set, provider=self.provider
            ).values_list("microsoft_id", flat=True)
        )
        if len(user_ids) < 1:
            return
        self._patch(microsoft_group.microsoft_id, Direction.remove, user_ids)

    def discover(self):
        """Iterate through all groups and connect them with authentik groups if possible"""
        request_configuration = GroupsRequestBuilder.GroupsRequestBuilderGetRequestConfiguration(
            query_parameters=GroupsRequestBuilder.GroupsRequestBuilderGetQueryParameters(
                top=DISCOVERY_PAGE_SIZE,
            ),
        )
        groups = self._request(self.client.groups.get(request_configuration))
        next_link = True
        while next_link:
            self._discover_groups(groups.value)
            next_link = groups.odata_next_link
            if not next_link:
                break
            groups = self._request(self.client.groups.with_url(next_link).get())

    def _discover_groups(self, microsoft_groups: list[MSGroup]):
        """Connect a page of Microsoft groups with authentik groups"""
        by_id = {group.id: group for group in microsoft_groups}
        # Refresh connected groups, and match the others by name
        known = list(
            MicrosoftEntraProviderGroup.objects.filter(
                provider=self.provider, microsoft_id__in=list(by_id)
            )
        )
        for connection in known:
            connection.attributes = entity_as_dict(by_id[connection.microsoft_id])
        MicrosoftEntraProviderGroup.objects.bulk_update(known, ["attributes"])
        known_ids = {connection.microsoft_id for connection in known}
        new = [group for group in microsoft_groups if group.id not in known_ids]
        names = {group.unique_name for group in new if group.unique_name}
        if not names:
            return
        matches: dict[str, Group] = {}
        for group in self.provider.get_object_qs(Group, name__in=names):
            # Keep the first group (by primary key) with that name
            matches.setdefault(group.name, group)
        for microsoft_group in new:
            if match := matches.get(microsoft_group.unique_name):
                MicrosoftEntraProviderGroup.objects.update_or_create(
                    provider=self.provider,
                    group=match,
                    microsoft_id=microsoft_group.id,
                    defaults={"attributes": entity_as_dict(microsoft_group)},
                )

    def update_single_attribute(self, connection: MicrosoftEntraProviderGroup):
        data = self._request(self.client.groups.by_group_id(connection.microsoft_id).get())
        connection.attributes = entity_as_dict(data)
