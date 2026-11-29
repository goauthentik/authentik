from django.db import transaction

from authentik.core.models import User
from authentik.enterprise.providers.google_workspace.clients.base import GoogleWorkspaceSyncClient
from authentik.enterprise.providers.google_workspace.models import (
    GoogleWorkspaceProvider,
    GoogleWorkspaceProviderMapping,
    GoogleWorkspaceProviderUser,
)
from authentik.lib.sync.mapper import PropertyMappingManager
from authentik.lib.sync.outgoing.exceptions import (
    NotFoundSyncException,
    ObjectExistsSyncException,
    TransientSyncException,
)
from authentik.lib.sync.outgoing.models import OutgoingSyncDeleteAction
from authentik.policies.utils import delete_none_values


class GoogleWorkspaceUserClient(GoogleWorkspaceSyncClient[User, GoogleWorkspaceProviderUser, dict]):
    """Sync authentik users into google workspace"""

    connection_type = GoogleWorkspaceProviderUser
    connection_type_query = "user"
    can_discover = True

    def __init__(self, provider: GoogleWorkspaceProvider) -> None:
        super().__init__(provider)
        self.mapper = PropertyMappingManager(
            self.provider.property_mappings.all().order_by("name").select_subclasses(),
            GoogleWorkspaceProviderMapping,
            ["provider", "connection"],
        )

    def to_schema(self, obj: User, connection: GoogleWorkspaceProviderUser) -> dict:
        """Convert authentik user"""
        return delete_none_values(super().to_schema(obj, connection, primaryEmail=obj.email))

    def delete(self, identifier: str):
        """Delete user"""
        GoogleWorkspaceProviderUser.objects.filter(
            provider=self.provider, google_id=identifier
        ).delete()
        if self.provider.user_delete_action == OutgoingSyncDeleteAction.DELETE:
            return self._request(self.directory_service.users().delete(userKey=identifier))
        if self.provider.user_delete_action == OutgoingSyncDeleteAction.SUSPEND:
            return self._request(
                self.directory_service.users().update(userKey=identifier, body={"suspended": True})
            )

    def create(self, user: User):
        """Create user from scratch and create a connection object"""
        google_user = self.to_schema(user, None)
        self.check_email_valid(
            google_user["primaryEmail"], *[x["address"] for x in google_user.get("emails", [])]
        )
        with transaction.atomic():
            try:
                response = self._request(self.directory_service.users().insert(body=google_user))
            except ObjectExistsSyncException as exc:
                # user already exists in google workspace, so we can connect them manually
                try:
                    user_data = self._request(
                        self.directory_service.users().get(userKey=google_user["primaryEmail"])
                    )
                except NotFoundSyncException:
                    user_data = None
                # A group has the address, or it is an alias of another user
                if (
                    not user_data
                    or user_data["primaryEmail"].lower() != google_user["primaryEmail"].lower()
                ):
                    raise exc
                return GoogleWorkspaceProviderUser.objects.create(
                    provider=self.provider,
                    user=user,
                    google_id=user_data["primaryEmail"],
                    attributes=user_data,
                )
            except TransientSyncException as exc:
                raise exc
            else:
                return GoogleWorkspaceProviderUser.objects.create(
                    provider=self.provider,
                    user=user,
                    google_id=response["primaryEmail"],
                    attributes=response,
                )

    def update(self, user: User, connection: GoogleWorkspaceProviderUser):
        """Update existing user"""
        google_user = self.to_schema(user, connection)
        self.check_email_valid(
            google_user["primaryEmail"], *[x["address"] for x in google_user.get("emails", [])]
        )
        response = self._request(
            self.directory_service.users().update(userKey=connection.google_id, body=google_user)
        )
        connection.attributes = response
        connection.save()

    def discover(self):
        """Iterate through all users and connect them with authentik users if possible"""
        request = self.directory_service.users().list(
            customer="my_customer", maxResults=500, orderBy="email"
        )
        while request:
            response = request.execute()
            self._discover_users(response.get("users", []))
            request = self.directory_service.users().list_next(
                previous_request=request, previous_response=response
            )

    def _discover_users(self, google_users: list[dict]):
        """Connect a page of Google users with authentik users"""
        by_email = {user["primaryEmail"]: user for user in google_users}
        # Refresh connected users, and match the others by email. Only the candidates
        # are checked against the provider's scope, not every user
        known = list(
            GoogleWorkspaceProviderUser.objects.filter(
                provider=self.provider, google_id__in=list(by_email)
            )
        )
        for connection in known:
            connection.attributes = by_email[connection.google_id]
        GoogleWorkspaceProviderUser.objects.bulk_update(known, ["attributes"])
        known_ids = {connection.google_id for connection in known}
        new = {email: user for email, user in by_email.items() if email not in known_ids}
        if not new:
            return
        matches: dict[str, User] = {}
        for user in self.provider.get_object_qs(User, email__in=list(new)):
            # Keep the first user (by primary key) with that email
            matches.setdefault(user.email, user)
        for email, google_user in new.items():
            if match := matches.get(email):
                GoogleWorkspaceProviderUser.objects.update_or_create(
                    provider=self.provider,
                    user=match,
                    google_id=email,
                    defaults={"attributes": google_user},
                )

    def update_single_attribute(self, connection: GoogleWorkspaceProviderUser):
        user = self.directory_service.users().get(connection.google_id)
        connection.attributes = user
