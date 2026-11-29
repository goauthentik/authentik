"""Microsoft Entra discovery tests"""

from unittest.mock import AsyncMock, MagicMock, patch

from azure.identity.aio import ClientSecretCredential
from django.test import TestCase
from msgraph.generated.models.group import Group as MSGroup
from msgraph.generated.models.group_collection_response import GroupCollectionResponse
from msgraph.generated.models.organization import Organization
from msgraph.generated.models.organization_collection_response import OrganizationCollectionResponse
from msgraph.generated.models.user import User as MSUser
from msgraph.generated.models.user_collection_response import UserCollectionResponse
from msgraph.generated.models.verified_domain import VerifiedDomain

from authentik.admin.models import SystemSettings
from authentik.core.models import Application, Group, User
from authentik.enterprise.providers.microsoft_entra.clients.groups import (
    MicrosoftEntraGroupClient,
)
from authentik.enterprise.providers.microsoft_entra.clients.users import MicrosoftEntraUserClient
from authentik.enterprise.providers.microsoft_entra.models import (
    MicrosoftEntraProvider,
    MicrosoftEntraProviderGroup,
    MicrosoftEntraProviderUser,
)
from authentik.lib.generators import generate_id
from authentik.lib.sync.outgoing.signals import sync_outgoing_inhibit_dispatch
from authentik.policies.engine import FilterPolicyEngine
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding


class MicrosoftEntraDiscoveryTests(TestCase):
    """Microsoft Entra discovery tests"""

    def setUp(self) -> None:
        SystemSettings.objects.update(avatars="none")
        User.objects.all().exclude_anonymous().delete()
        Group.objects.all().delete()
        with sync_outgoing_inhibit_dispatch():
            self.provider = MicrosoftEntraProvider.objects.create(
                name=generate_id(),
                client_id=generate_id(),
                client_secret=generate_id(),
                tenant_id=generate_id(),
                exclude_users_service_account=True,
            )
            self.app = Application.objects.create(name=generate_id(), slug=generate_id())
            self.app.backchannel_providers.add(self.provider)
            # A non-static binding makes every scope check evaluate each user
            PolicyBinding.objects.create(
                target=self.app,
                policy=ExpressionPolicy.objects.create(
                    name=generate_id(),
                    expression="return not request.user.username.startswith('out-')",
                ),
                order=0,
            )
        self.creds = ClientSecretCredential(generate_id(), generate_id(), generate_id())

    def create_users(self, count: int, prefix: str = "user") -> list[User]:
        with sync_outgoing_inhibit_dispatch():
            return [
                User.objects.create(
                    username=f"{prefix}-{generate_id()}",
                    name=generate_id(),
                    email=f"{generate_id()}@goauthentik.io",
                )
                for _ in range(count)
            ]

    def discover(self, client_class, users=None, groups=None) -> int:
        """Run discovery against a mocked listing, return the number of scope evaluations"""
        evaluations = 0
        original = FilterPolicyEngine._evaluate_dynamic_bindings

        def counting(engine, *args, **kwargs):
            nonlocal evaluations
            evaluations += 1
            return original(engine, *args, **kwargs)

        with (
            patch(
                "authentik.enterprise.providers.microsoft_entra.models."
                "MicrosoftEntraProvider.microsoft_credentials",
                MagicMock(return_value={"credentials": self.creds}),
            ),
            patch(
                "msgraph.generated.organization.organization_request_builder."
                "OrganizationRequestBuilder.get",
                AsyncMock(
                    return_value=OrganizationCollectionResponse(
                        value=[
                            Organization(verified_domains=[VerifiedDomain(name="goauthentik.io")])
                        ]
                    )
                ),
            ),
            patch(
                "msgraph.generated.users.users_request_builder.UsersRequestBuilder.get",
                AsyncMock(return_value=UserCollectionResponse(value=users or [])),
            ),
            patch(
                "msgraph.generated.groups.groups_request_builder.GroupsRequestBuilder.get",
                AsyncMock(return_value=GroupCollectionResponse(value=groups or [])),
            ),
            patch.object(FilterPolicyEngine, "_evaluate_dynamic_bindings", counting),
        ):
            client_class(self.provider).discover()
        return evaluations

    def test_users(self):
        """Discovery links in-scope users by email, only checking the scope of users it
        could link, and refreshes already connected users (the default mapping reads
        on_premises_immutable_id)"""
        users = self.create_users(6)
        out_of_scope = self.create_users(1, prefix="out")
        self.create_users(3)
        ids = {user.email: generate_id() for user in users + out_of_scope}
        ids[f"{generate_id()}@goauthentik.io"] = generate_id()

        def remote(immutable_id: str) -> list[MSUser]:
            return [
                MSUser(mail=mail, id=microsoft_id, on_premises_immutable_id=immutable_id)
                for mail, microsoft_id in ids.items()
            ]

        self.assertEqual(self.discover(MicrosoftEntraUserClient, users=remote("old")), 7)
        connections = MicrosoftEntraProviderUser.objects.filter(provider=self.provider)
        self.assertCountEqual(connections.values_list("user", flat=True), [u.pk for u in users])
        self.assertEqual(self.discover(MicrosoftEntraUserClient, users=remote("new")), 1)
        self.assertEqual(connections.count(), 6)
        self.assertEqual(
            {connection.attributes["on_premises_immutable_id"] for connection in connections},
            {"new"},
        )

    def test_groups(self):
        """Discovery links groups by name and refreshes already connected groups"""
        with sync_outgoing_inhibit_dispatch():
            group = Group.objects.create(name=generate_id())
            Group.objects.create(name=generate_id())
        microsoft_id = generate_id()
        self.discover(
            MicrosoftEntraGroupClient,
            groups=[MSGroup(id=microsoft_id, unique_name=group.name, description="old")],
        )
        connection = MicrosoftEntraProviderGroup.objects.get(provider=self.provider)
        self.assertEqual(connection.group, group)
        self.assertEqual(connection.microsoft_id, microsoft_id)
        self.discover(
            MicrosoftEntraGroupClient,
            groups=[MSGroup(id=microsoft_id, unique_name=group.name, description="new")],
        )
        connection.refresh_from_db()
        self.assertEqual(connection.attributes["description"], "new")
        self.assertEqual(
            MicrosoftEntraProviderGroup.objects.filter(provider=self.provider).count(), 1
        )
