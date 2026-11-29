"""Full sync paging tests"""

from unittest.mock import patch

from django.test import TestCase
from requests_mock import Mocker

from authentik.admin.models import SystemSettings
from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Application, Group, User
from authentik.lib.generators import generate_id
from authentik.lib.sync.outgoing.signals import sync_outgoing_inhibit_dispatch
from authentik.policies.engine import FilterPolicyEngine
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.providers.scim.models import SCIMMapping, SCIMProvider
from authentik.providers.scim.tasks import scim_sync, scim_sync_objects

PAGE_SIZE = 5


@patch("authentik.providers.scim.clients.base.SCIMClient.can_discover", False)
class SCIMFullSyncPageTests(TestCase):
    """Full sync splits in-scope objects into page tasks"""

    @apply_blueprint("system/providers-scim.yaml")
    def setUp(self) -> None:
        SystemSettings.objects.update(avatars="none")
        User.objects.all().exclude_anonymous().delete()
        Group.objects.all().delete()
        with sync_outgoing_inhibit_dispatch():
            self.provider = SCIMProvider.objects.create(
                name=generate_id(),
                url="https://localhost",
                token=generate_id(),
                exclude_users_service_account=True,
                sync_page_size=PAGE_SIZE,
            )
            self.app = Application.objects.create(name=generate_id(), slug=generate_id())
            self.app.backchannel_providers.add(self.provider)
            self.provider.property_mappings.add(
                SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/user")
            )
            self.provider.property_mappings_group.add(
                SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/group")
            )
            # A non-static binding makes every scope check evaluate each user
            PolicyBinding.objects.create(
                target=self.app,
                policy=ExpressionPolicy.objects.create(
                    name=generate_id(),
                    expression="return not request.user.username.startswith('out-')",
                ),
                order=0,
            )
        self.written = []

        def fake_write(client, obj):
            self.written.append(obj.pk)
            return None, False

        # A plain function, so that it's bound to the client when patched onto its class
        self._fake_write = fake_write

    def create_users(self, count: int, prefix: str = "user") -> list[User]:
        with sync_outgoing_inhibit_dispatch():
            return [
                User.objects.create(username=f"{prefix}-{generate_id()}", name=generate_id())
                for _ in range(count)
            ]

    def create_groups(self, count: int) -> list[Group]:
        with sync_outgoing_inhibit_dispatch():
            return [Group.objects.create(name=generate_id()) for _ in range(count)]

    def run_full_sync(self) -> int:
        """Run a full sync without remote writes, return how often bindings were evaluated"""
        evaluations = 0
        original = FilterPolicyEngine._evaluate_dynamic_bindings

        def counting(engine, *args, **kwargs):
            nonlocal evaluations
            evaluations += 1
            return original(engine, *args, **kwargs)

        with (
            Mocker() as mock,
            patch.object(FilterPolicyEngine, "_evaluate_dynamic_bindings", counting),
            patch(
                "authentik.lib.sync.outgoing.base.BaseOutgoingSyncClient.write_locked",
                self._fake_write,
            ),
        ):
            mock.get("https://localhost/ServiceProviderConfig", json={})
            scim_sync.send(self.provider.pk)
        return evaluations

    def test_scope_evaluated_linearly(self):
        """Doubling the number of users doubles the scope evaluations of a full sync"""
        self.create_users(10)
        small = self.run_full_sync()
        self.create_users(10)
        large = self.run_full_sync()
        self.assertEqual(large, 2 * small)

    def test_every_object_written_once(self):
        """Every in-scope user and group is written exactly once, at and past a page boundary"""
        for count in (PAGE_SIZE, PAGE_SIZE + 1):
            with self.subTest(count=count):
                User.objects.all().exclude_anonymous().delete()
                Group.objects.all().delete()
                self.written.clear()
                users = self.create_users(count)
                groups = self.create_groups(count + 2)
                self.create_users(2, prefix="out")
                self.run_full_sync()
                self.assertCountEqual(
                    self.written, [user.pk for user in users] + [group.pk for group in groups]
                )

    def test_page_without_object_list(self):
        """Page messages queued before full syncs passed objects select their page"""
        users = sorted(self.create_users(12), key=lambda user: user.pk)
        with (
            Mocker() as mock,
            patch(
                "authentik.lib.sync.outgoing.base.BaseOutgoingSyncClient.write_locked",
                self._fake_write,
            ),
        ):
            mock.get("https://localhost/ServiceProviderConfig", json={})
            scim_sync_objects.send_with_options(
                args=("authentik.core.models.User", 2, self.provider.pk)
            )
        self.assertEqual(self.written, [user.pk for user in users[PAGE_SIZE : PAGE_SIZE * 2]])

    def test_single_object(self):
        """Syncing a single object by primary key only writes it when it's in scope"""
        user = self.create_users(1)[0]
        out_of_scope = self.create_users(1, prefix="out")[0]
        with (
            Mocker() as mock,
            patch(
                "authentik.lib.sync.outgoing.base.BaseOutgoingSyncClient.write_locked",
                self._fake_write,
            ),
        ):
            mock.get("https://localhost/ServiceProviderConfig", json={})
            for obj in (user, out_of_scope):
                scim_sync_objects.send_with_options(
                    kwargs={
                        "object_type": "authentik.core.models.User",
                        "page": 1,
                        "provider_pk": self.provider.pk,
                        "pk": obj.pk,
                    }
                )
        self.assertEqual(self.written, [user.pk])
