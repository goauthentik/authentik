"""Google Workspace discovery tests"""

from unittest.mock import MagicMock, patch

from django.test import TestCase

from authentik.admin.models import SystemSettings
from authentik.core.models import Application, Group, User
from authentik.enterprise.providers.google_workspace.clients.groups import (
    GoogleWorkspaceGroupClient,
)
from authentik.enterprise.providers.google_workspace.clients.test_http import MockHTTP
from authentik.enterprise.providers.google_workspace.clients.users import (
    GoogleWorkspaceUserClient,
)
from authentik.enterprise.providers.google_workspace.models import (
    GoogleWorkspaceProvider,
    GoogleWorkspaceProviderGroup,
    GoogleWorkspaceProviderUser,
)
from authentik.lib.generators import generate_id
from authentik.lib.sync.outgoing.signals import sync_outgoing_inhibit_dispatch
from authentik.lib.tests.utils import load_fixture
from authentik.policies.engine import FilterPolicyEngine
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding

domains_list_v1_mock = load_fixture("fixtures/domains_list_v1.json")

LIST_URL = (
    "https://admin.googleapis.com/admin/directory/v1/{kind}"
    "?customer=my_customer&maxResults=500&orderBy=email&key={key}&alt=json"
)


class GoogleWorkspaceDiscoveryTests(TestCase):
    """Google Workspace discovery tests"""

    def setUp(self) -> None:
        SystemSettings.objects.update(avatars="none")
        User.objects.all().exclude_anonymous().delete()
        Group.objects.all().delete()
        with sync_outgoing_inhibit_dispatch():
            self.provider = GoogleWorkspaceProvider.objects.create(
                name=generate_id(),
                credentials={},
                delegated_subject="",
                exclude_users_service_account=True,
                default_group_email_domain="goauthentik.io",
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

    def discover(self, client_class, kind: str, remote: list[dict]) -> int:
        """Run discovery against a mocked listing, return the number of scope evaluations"""
        key = generate_id()
        http = MockHTTP()
        http.add_response(
            "https://admin.googleapis.com/admin/directory/v1/customer/my_customer/domains"
            f"?key={key}&alt=json",
            domains_list_v1_mock,
        )
        http.add_response(LIST_URL.format(kind=kind, key=key), body={kind: remote})
        evaluations = 0
        original = FilterPolicyEngine._evaluate_dynamic_bindings

        def counting(engine, *args, **kwargs):
            nonlocal evaluations
            evaluations += 1
            return original(engine, *args, **kwargs)

        with (
            patch(
                "authentik.enterprise.providers.google_workspace.models."
                "GoogleWorkspaceProvider.google_credentials",
                MagicMock(return_value={"developerKey": key, "http": http}),
            ),
            patch.object(FilterPolicyEngine, "_evaluate_dynamic_bindings", counting),
        ):
            client_class(self.provider).discover()
        return evaluations

    def test_users(self):
        """Discovery links in-scope users by email, only checking the scope of users it
        could link, and refreshes already connected users"""
        users = self.create_users(6)
        out_of_scope = self.create_users(1, prefix="out")
        self.create_users(3)
        remote = [{"primaryEmail": user.email, "v": 1} for user in users + out_of_scope]
        remote.append({"primaryEmail": f"{generate_id()}@goauthentik.io", "v": 1})
        self.assertEqual(self.discover(GoogleWorkspaceUserClient, "users", remote), 7)
        connections = GoogleWorkspaceProviderUser.objects.filter(provider=self.provider)
        self.assertCountEqual(connections.values_list("user", flat=True), [u.pk for u in users])
        remote = [user | {"v": 2} for user in remote]
        self.assertEqual(self.discover(GoogleWorkspaceUserClient, "users", remote), 1)
        self.assertEqual(connections.count(), 6)
        self.assertEqual({connection.attributes["v"] for connection in connections}, {2})

    def test_groups(self):
        """Discovery links groups by name and refreshes already connected groups"""
        with sync_outgoing_inhibit_dispatch():
            group = Group.objects.create(name=generate_id())
            Group.objects.create(name=generate_id())
        google_id = generate_id()
        remote = {"id": google_id, "name": group.name, "v": 1}
        self.discover(GoogleWorkspaceGroupClient, "groups", [remote])
        connection = GoogleWorkspaceProviderGroup.objects.get(provider=self.provider)
        self.assertEqual(connection.group, group)
        self.assertEqual(connection.google_id, google_id)
        self.discover(GoogleWorkspaceGroupClient, "groups", [remote | {"v": 2}])
        connection.refresh_from_db()
        self.assertEqual(connection.attributes["v"], 2)
        self.assertEqual(
            GoogleWorkspaceProviderGroup.objects.filter(provider=self.provider).count(), 1
        )
