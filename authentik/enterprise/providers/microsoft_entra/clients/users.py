from deepmerge import always_merger
from django.db import transaction
from msgraph.generated.models.user import User as MSUser
from msgraph.generated.users.users_request_builder import UsersRequestBuilder

from authentik.core.models import User
from authentik.enterprise.providers.microsoft_entra.clients.base import (
    DISCOVERY_PAGE_SIZE,
    MicrosoftEntraSyncClient,
    entity_as_dict,
)
from authentik.enterprise.providers.microsoft_entra.models import (
    MicrosoftEntraProvider,
    MicrosoftEntraProviderMapping,
    MicrosoftEntraProviderUser,
)
from authentik.lib.sync.mapper import PropertyMappingManager
from authentik.lib.sync.outgoing.exceptions import (
    ObjectExistsSyncException,
    StopSync,
    TransientSyncException,
)
from authentik.lib.sync.outgoing.models import OutgoingSyncDeleteAction
from authentik.policies.utils import delete_none_values


class MicrosoftEntraUserClient(MicrosoftEntraSyncClient[User, MicrosoftEntraProviderUser, MSUser]):
    """Sync authentik users into microsoft entra"""

    connection_type = MicrosoftEntraProviderUser
    connection_type_query = "user"
    can_discover = True

    def __init__(self, provider: MicrosoftEntraProvider) -> None:
        super().__init__(provider)
        self.mapper = PropertyMappingManager(
            self.provider.property_mappings.all().order_by("name").select_subclasses(),
            MicrosoftEntraProviderMapping,
            ["provider", "connection"],
        )

    def to_schema(self, obj: User, connection: MicrosoftEntraProviderUser) -> MSUser:
        """Convert authentik user"""
        raw_microsoft_user = super().to_schema(obj, connection)
        try:
            return MSUser(**delete_none_values(raw_microsoft_user))
        except TypeError as exc:
            raise StopSync(exc, obj) from exc

    def delete(self, identifier: str):
        """Delete user"""
        MicrosoftEntraProviderUser.objects.filter(
            provider=self.provider, microsoft_id=identifier
        ).delete()
        if self.provider.user_delete_action == OutgoingSyncDeleteAction.DELETE:
            return self._request(self.client.users.by_user_id(identifier).delete())
        if self.provider.user_delete_action == OutgoingSyncDeleteAction.SUSPEND:
            return self._request(
                self.client.users.by_user_id(identifier).patch(MSUser(account_enabled=False))
            )

    def get_select_fields(self) -> list[str]:
        """All fields that should be selected when we fetch user data."""
        # TODO: Make this customizable in the future
        return [
            # Default fields
            "businessPhones",
            "displayName",
            "givenName",
            "jobTitle",
            "mail",
            "mobilePhone",
            "officeLocation",
            "preferredLanguage",
            "surname",
            "userPrincipalName",
            "id",
            # Required for logging into M365 using authentik
            "onPremisesImmutableId",
        ]

    def create(self, user: User):
        """Create user from scratch and create a connection object"""
        microsoft_user = self.to_schema(user, None)
        if microsoft_user.user_principal_name:
            self.check_email_valid(microsoft_user.user_principal_name)
        with transaction.atomic():
            try:
                response = self._request(self.client.users.post(microsoft_user))
            except ObjectExistsSyncException as exc:
                # user already exists in microsoft entra, so we can connect them manually
                request_configuration = (
                    UsersRequestBuilder.UsersRequestBuilderGetRequestConfiguration(
                        query_parameters=UsersRequestBuilder.UsersRequestBuilderGetQueryParameters(
                            filter=f"mail eq '{microsoft_user.mail}'",
                            select=self.get_select_fields(),
                        ),
                    )
                )
                user_data = self._request(self.client.users.get(request_configuration))
                if not user_data.value:
                    raise exc
                ms_user = user_data.value[0]
                return MicrosoftEntraProviderUser.objects.create(
                    provider=self.provider,
                    user=user,
                    microsoft_id=ms_user.id,
                    attributes=entity_as_dict(ms_user),
                )
            except TransientSyncException as exc:
                raise exc
            else:
                return MicrosoftEntraProviderUser.objects.create(
                    provider=self.provider,
                    user=user,
                    microsoft_id=response.id,
                    attributes=entity_as_dict(response),
                )

    def update(self, user: User, connection: MicrosoftEntraProviderUser):
        """Update existing user"""
        microsoft_user = self.to_schema(user, connection)
        if microsoft_user.user_principal_name:
            self.check_email_valid(microsoft_user.user_principal_name)
        response = self._request(
            self.client.users.by_user_id(connection.microsoft_id).patch(microsoft_user)
        )
        if response:
            always_merger.merge(connection.attributes, entity_as_dict(response))
            connection.save()

    def discover(self):
        """Iterate through all users and connect them with authentik users if possible"""
        request_configuration = UsersRequestBuilder.UsersRequestBuilderGetRequestConfiguration(
            query_parameters=UsersRequestBuilder.UsersRequestBuilderGetQueryParameters(
                select=self.get_select_fields(),
                top=DISCOVERY_PAGE_SIZE,
            ),
        )
        users = self._request(self.client.users.get(request_configuration))
        next_link = True
        while next_link:
            self._discover_users(users.value)
            next_link = users.odata_next_link
            if not next_link:
                break
            users = self._request(self.client.users.with_url(next_link).get())

    def _discover_users(self, microsoft_users: list[MSUser]):
        """Connect a page of Microsoft users with authentik users"""
        by_id = {user.id: user for user in microsoft_users}
        # Refresh connected users, and match the others by email. Only the candidates
        # are checked against the provider's scope, not every user
        known = list(
            MicrosoftEntraProviderUser.objects.filter(
                provider=self.provider, microsoft_id__in=list(by_id)
            )
        )
        for connection in known:
            connection.attributes = entity_as_dict(by_id[connection.microsoft_id])
        MicrosoftEntraProviderUser.objects.bulk_update(known, ["attributes"])
        known_ids = {connection.microsoft_id for connection in known}
        new = [user for user in microsoft_users if user.id not in known_ids]
        emails = {user.mail for user in new if user.mail}
        if not emails:
            return
        matches: dict[str, User] = {}
        for user in self.provider.get_object_qs(User, email__in=emails):
            # Keep the first user (by primary key) with that email
            matches.setdefault(user.email, user)
        for microsoft_user in new:
            if match := matches.get(microsoft_user.mail):
                MicrosoftEntraProviderUser.objects.update_or_create(
                    provider=self.provider,
                    user=match,
                    microsoft_id=microsoft_user.id,
                    defaults={"attributes": entity_as_dict(microsoft_user)},
                )

    def update_single_attribute(self, connection: MicrosoftEntraProviderUser):
        request_configuration = UsersRequestBuilder.UsersRequestBuilderGetRequestConfiguration(
            query_parameters=UsersRequestBuilder.UsersRequestBuilderGetQueryParameters(
                select=self.get_select_fields(),
            ),
        )
        data = self._request(
            self.client.users.by_user_id(connection.microsoft_id).get(request_configuration)
        )
        connection.attributes = entity_as_dict(data)
