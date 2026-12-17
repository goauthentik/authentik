"""Kerberos ticket decision trigger tests"""

from contextlib import contextmanager
from unittest.mock import MagicMock, patch

from django.core.cache import cache
from django.test import TestCase
from django.utils.timezone import now

from authentik.core.models import Application, Group, UserTypes
from authentik.core.tests.utils import create_test_user
from authentik.enterprise.providers.kerberos.models import (
    KerberosPolicySnapshot,
    KerberosProvider,
    KerberosService,
)
from authentik.enterprise.providers.kerberos.tasks import CACHE_KEY_COMPUTE_PENDING
from authentik.lib.generators import generate_id
from authentik.outposts.models import Outpost, OutpostType
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding

SEND = "authentik.enterprise.providers.kerberos.tasks.kerberos_policy_compute.send_with_options"


class TestKerberosPolicySignals(TestCase):
    """Each change that can affect decisions queues a compute; others don't"""

    def setUp(self):
        self.provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.service = KerberosService.objects.create(
            provider=self.provider, name="NFS", principal="nfs/nfs.example.com"
        )
        self.user = create_test_user(username=generate_id())
        self.group = Group.objects.create(name=generate_id())
        self.policy = ExpressionPolicy.objects.create(name=generate_id(), expression="return True")
        cache.delete(CACHE_KEY_COMPUTE_PENDING % self.provider.pk)

    @contextmanager
    def assert_compute(self, expected: bool = True):
        """Run the block, commit, and check whether exactly one compute for the realm was
        queued (or none)"""
        cache.delete(CACHE_KEY_COMPUTE_PENDING % self.provider.pk)
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            yield send
        sent = [call.kwargs["args"] for call in send.call_args_list]
        if expected:
            self.assertEqual(sent, [(self.provider.pk,)])
        else:
            self.assertEqual(sent, [])
        cache.delete(CACHE_KEY_COMPUTE_PENDING % self.provider.pk)

    def test_provider_created(self):
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=True):
            provider = KerberosProvider.objects.create(name=generate_id(), realm="OTHER.COM")
        self.assertEqual([call.kwargs["args"] for call in send.call_args_list], [(provider.pk,)])

    def test_service_create_update_delete(self):
        with self.assert_compute():
            service = KerberosService.objects.create(
                provider=self.provider, name="HTTP", principal="HTTP/www.example.com"
            )
        with self.assert_compute():
            service.principal = "HTTP/web.example.com"
            service.save()
        with self.assert_compute():
            service.delete()

    def test_binding_create_update_delete(self):
        for kwargs in [{"policy": self.policy}, {"group": self.group}, {"user": self.user}]:
            with self.subTest(target=list(kwargs)[0]):
                with self.assert_compute():
                    binding = PolicyBinding.objects.create(target=self.service, order=0, **kwargs)
                with self.assert_compute():
                    binding.negate = True
                    binding.save()
                with self.assert_compute():
                    binding.delete()

    def test_binding_moved_off_service(self):
        binding = PolicyBinding.objects.create(target=self.service, order=0, user=self.user)
        app = Application.objects.create(name=generate_id(), slug=generate_id())
        with self.assert_compute():
            binding.target = app
            binding.save()

    def test_binding_unrelated_target(self):
        """A binding on something that isn't a Kerberos service doesn't trigger"""
        app = Application.objects.create(name=generate_id(), slug=generate_id())
        with self.assert_compute(expected=False):
            binding = PolicyBinding.objects.create(target=app, order=0, policy=self.policy)
        with self.assert_compute(expected=False):
            binding.delete()

    def test_bound_policy_saved(self):
        PolicyBinding.objects.create(target=self.service, order=0, policy=self.policy)
        with self.assert_compute():
            self.policy.expression = "return False"
            self.policy.save()

    def test_unbound_policy_saved(self):
        with self.assert_compute(expected=False):
            self.policy.expression = "return False"
            self.policy.save()

    def test_bound_policy_deleted(self):
        PolicyBinding.objects.create(target=self.service, order=0, policy=self.policy)
        with self.assert_compute():
            self.policy.delete()

    def test_membership(self):
        """Membership changes from either side trigger"""
        with self.assert_compute():
            self.user.groups.add(self.group)
        with self.assert_compute():
            self.group.users.remove(self.user)
        with self.assert_compute():
            self.group.users.add(self.user)
        with self.assert_compute():
            self.user.groups.clear()

    def test_membership_without_services(self):
        """Group changes can't affect a realm without services"""
        self.service.delete()
        with self.assert_compute(expected=False):
            self.user.groups.add(self.group)

    def test_group_hierarchy(self):
        parent = Group.objects.create(name=generate_id())
        with self.assert_compute():
            self.group.parents.add(parent)

    def test_group_saved_and_deleted(self):
        with self.assert_compute():
            self.group.attributes = {"foo": "bar"}
            self.group.save()
        with self.assert_compute():
            self.group.delete()

    def test_user_relevant_fields(self):
        for field, value in [
            ("is_active", False),
            ("username", generate_id()),
            ("type", UserTypes.EXTERNAL),
            ("attributes", {"foo": "bar"}),
        ]:
            with self.subTest(field=field):
                with self.assert_compute():
                    setattr(self.user, field, value)
                    self.user.save()

    def test_user_relevant_fields_with_update_fields(self):
        with self.assert_compute():
            self.user.is_active = False
            self.user.save(update_fields=["is_active"])

    def test_user_created_and_deleted(self):
        with self.assert_compute():
            user = create_test_user(username=generate_id())
        with self.assert_compute():
            user.delete()

    def test_user_login_only(self):
        """A login only writes last_login, which doesn't trigger"""
        with self.assert_compute(expected=False):
            self.user.last_login = now()
            self.user.save(update_fields=["last_login"])
        # Nor does a full save that changes nothing relevant
        with self.assert_compute(expected=False):
            self.user.last_login = now()
            self.user.name = generate_id()
            self.user.save()

    def test_unrelated_save(self):
        with self.assert_compute(expected=False):
            Application.objects.create(name=generate_id(), slug=generate_id())

    def test_debounce(self):
        """A burst of changes before the queued compute starts queues one compute"""
        with self.assert_compute() as send:
            for _ in range(5):
                self.group.save()
                self.user.groups.add(Group.objects.create(name=generate_id()))
        self.assertEqual(send.call_count, 1)

    def test_debounce_separate_transactions(self):
        """Changes committed separately while the compute is still queued are absorbed"""
        with patch(SEND) as send:
            for _ in range(3):
                with self.captureOnCommitCallbacks(execute=True):
                    self.group.save()
        self.assertEqual(send.call_count, 1)
        # Once the compute starts, the next change queues another
        cache.delete(CACHE_KEY_COMPUTE_PENDING % self.provider.pk)
        with patch(SEND) as send:
            with self.captureOnCommitCallbacks(execute=True):
                self.group.save()
        self.assertEqual(send.call_count, 1)

    def test_rolled_back_change(self):
        """Nothing is queued for a change that doesn't commit"""
        with patch(SEND) as send, self.captureOnCommitCallbacks(execute=False) as callbacks:
            self.group.save()
        self.assertEqual(len(callbacks), 1)
        send.assert_not_called()

    def test_version_change_updates_outpost(self):
        """End to end through the real task: a change that alters decisions recomputes and tells
        the realm's outposts to fetch them"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        outpost.providers.add(self.provider)
        push = MagicMock()
        with (
            patch(
                "authentik.enterprise.providers.kerberos.tasks.outpost_send_update"
                ".send_with_options",
                push,
            ),
            self.captureOnCommitCallbacks(execute=True),
        ):
            PolicyBinding.objects.create(target=self.service, order=0, user=self.user)
        self.assertEqual([call.kwargs["args"] for call in push.call_args_list], [(outpost.pk,)])
        snapshot = KerberosPolicySnapshot.objects.get(provider=self.provider)
        self.assertEqual(
            snapshot.data["services"][0]["allowed"],
            [snapshot.data["principals"].index(f"{self.user.username}@EXAMPLE.COM")],
        )
        # The task cleared the debounce key, so the next change queues again
        self.assertIsNone(cache.get(CACHE_KEY_COMPUTE_PENDING % self.provider.pk))
