"""User client"""

from copy import deepcopy
from typing import Any

from django.db import transaction
from django.db.models import Q, QuerySet
from pydantic import ValidationError

from authentik.core.models import User
from authentik.lib.merge import MERGE_LIST_UNIQUE
from authentik.lib.sync.mapper import PropertyMappingManager
from authentik.lib.sync.outgoing.exceptions import (
    NotFoundSyncException,
    ObjectExistsSyncException,
    StopSync,
)
from authentik.lib.sync.outgoing.models import OutgoingSyncDeleteAction
from authentik.policies.utils import delete_none_values
from authentik.providers.scim.clients.base import SCIMClient
from authentik.providers.scim.clients.schema import (
    SCIM_USER_SCHEMA,
    PatchOp,
    PatchOperation,
    PatchRequest,
)
from authentik.providers.scim.clients.schema import User as SCIMUserSchema
from authentik.providers.scim.models import SCIMMapping, SCIMProvider, SCIMProviderUser


class SCIMUserClient(SCIMClient[User, SCIMProviderUser, SCIMUserSchema]):
    """SCIM client for users"""

    connection_type = SCIMProviderUser
    connection_type_query = "user"
    mapper: PropertyMappingManager

    def __init__(self, provider: SCIMProvider):
        super().__init__(provider)
        self.mapper = PropertyMappingManager(
            self.provider.property_mappings.all().order_by("name").select_subclasses(),
            SCIMMapping,
            ["provider", "connection"],
        )

    def to_schema(self, obj: User, connection: SCIMProviderUser) -> SCIMUserSchema:
        """Convert authentik user into SCIM"""
        raw_scim_user = super().to_schema(obj, connection)
        try:
            scim_user = SCIMUserSchema.model_validate(delete_none_values(raw_scim_user))
        except ValidationError as exc:
            raise StopSync(exc, obj) from exc
        if SCIM_USER_SCHEMA not in scim_user.schemas:
            scim_user.schemas.insert(0, SCIM_USER_SCHEMA)
        # As this might be unset, we need to tell pydantic it's set so ensure the schemas
        # are included, even if its just the defaults
        scim_user.schemas = list(scim_user.schemas)
        if not scim_user.externalId:
            scim_user.externalId = str(obj.uid)
        return scim_user

    def delete(self, identifier: str):
        """Delete user"""
        if self.provider.user_delete_action == OutgoingSyncDeleteAction.DO_NOTHING:
            return
        connection = SCIMProviderUser.objects.filter(
            provider=self.provider, scim_id=identifier
        ).first()
        if self.provider.user_delete_action == OutgoingSyncDeleteAction.DELETE:
            try:
                self._request("DELETE", f"/Users/{identifier}")
            except NotFoundSyncException:
                # allow not found exception, the user didn't exist anyways
                pass
            if connection:
                connection.delete()
        if self.provider.user_delete_action == OutgoingSyncDeleteAction.SUSPEND:
            if connection and connection.attributes.get("active") is False:
                return
            self._suspend(identifier)
            if connection:
                connection.attributes["active"] = False
                connection.save()

    def _suspend(self, identifier: str):
        """Set a remote user inactive"""
        if self._config.patch.supported:
            return self._request(
                "PATCH",
                f"/Users/{identifier}",
                json=PatchRequest(
                    Operations=[PatchOperation(op=PatchOp.replace, path="active", value=False)],
                ).model_dump(mode="json", exclude_unset=True, exclude_none=True),
            )
        # Without PATCH, the full object has to be replaced, so fetch the current remote state
        remote_user = self._request("GET", f"/Users/{identifier}")
        remote_user["active"] = False
        # Read-only attributes (RFC 7643) which stricter servers reject in a PUT
        remote_user.pop("meta", None)
        remote_user.pop("groups", None)
        return self._request("PUT", f"/Users/{identifier}", json=remote_user)

    def create(self, user: User):
        """Create user from scratch and create a connection object"""
        scim_user = self.to_schema(user, None)
        with transaction.atomic():
            try:
                response = self._request(
                    "POST",
                    "/Users",
                    json=scim_user.model_dump(
                        mode="json",
                        exclude_unset=True,
                    ),
                )
            except ObjectExistsSyncException as exc:
                remote_user = self.find_conflicting("/Users", "userName", scim_user.userName)
                if not remote_user:
                    raise exc
                return SCIMProviderUser.objects.create(
                    provider=self.provider,
                    user=user,
                    scim_id=remote_user["id"],
                    attributes=remote_user,
                )
            else:
                scim_id = response.get("id")
                if not scim_id or scim_id == "":
                    raise StopSync("SCIM Response with missing or invalid `id`")
                return SCIMProviderUser.objects.create(
                    provider=self.provider, user=user, scim_id=scim_id, attributes=response
                )

    def diff(self, local_created: dict[str, Any], connection: SCIMProviderUser):
        """Check if a user is different than what we last wrote to the remote system.
        Returns true if there is a difference in data."""
        local_known = connection.attributes
        local_updated = deepcopy(local_known)
        MERGE_LIST_UNIQUE.merge(local_updated, local_created)
        return self._json_encoder.encode(local_updated) != self._json_encoder.encode(local_known)

    def update(self, user: User, connection: SCIMProviderUser):
        """Update existing user"""
        scim_user = self.to_schema(user, connection)
        scim_user.id = connection.scim_id
        payload = scim_user.model_dump(
            mode="json",
            exclude_unset=True,
        )
        if not self.diff(payload, connection):
            self.logger.debug("Skipping user write as data has not changed")
            return
        response = self._request(
            "PUT",
            f"/Users/{connection.scim_id}",
            json=payload,
        )
        connection.attributes = response
        connection.save()

    def discover(self):
        users = self.provider.get_object_qs(User)
        for user in self.paginate_resources("/Users"):
            try:
                self._discover_user_single(user, users)
            except ValidationError:
                self.logger.warning("failed to discover user", scim_user=user.get("externalId"))

    def _discover_user_single(self, user: dict, users: QuerySet[User]):
        scim_user = SCIMUserSchema.model_validate(user)
        if SCIMProviderUser.objects.filter(scim_id=scim_user.id, provider=self.provider).exists():
            return
        user_query = Q(username=scim_user.userName)
        for email in scim_user.emails or []:
            user_query |= Q(username=email.value) | Q(email=email.value)
        # Only adopt accounts that this provider is configured to manage.
        ak_user = users.filter(user_query).first()
        if not ak_user:
            return
        SCIMProviderUser.objects.create(
            provider=self.provider,
            user=ak_user,
            scim_id=scim_user.id,
            attributes=user,
        )
