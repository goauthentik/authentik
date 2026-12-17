"""Kerberos ticket decision compute tests"""

from datetime import timedelta
from unittest.mock import patch

from django.test import TestCase

from authentik.core.models import Group, User, UserTypes
from authentik.core.tests.utils import create_test_user
from authentik.enterprise.providers.kerberos.models import (
    KerberosPolicySnapshot,
    KerberosProvider,
    KerberosService,
)
from authentik.enterprise.providers.kerberos.policy import (
    PolicyComputeResult,
    canonical_version,
    compute_policy,
    principal_for_user,
    save_snapshot,
)
from authentik.enterprise.providers.kerberos.tasks import update_policy
from authentik.lib.generators import generate_id
from authentik.outposts.models import Outpost, OutpostType
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import Policy, PolicyBinding, PolicyEngineMode

REALM = "EXAMPLE.COM"


def allowed_names(result: PolicyComputeResult, principal: str) -> set[str]:
    """Users allowed for a service, as principal strings"""
    service = next(s for s in result.data["services"] if s["principal"] == f"{principal}@{REALM}")
    return {result.data["principals"][idx] for idx in service["allowed"]}


class TestKerberosPolicyCompute(TestCase):
    """Kerberos ticket decision compute tests"""

    def setUp(self):
        # Only the users created here take part, so results can be compared exactly
        User.objects.update(is_active=False)
        self.provider = KerberosProvider.objects.create(name=generate_id(), realm=REALM)
        self.service = KerberosService.objects.create(
            provider=self.provider, name="NFS", principal="nfs/nfs.example.com"
        )
        self.alice = create_test_user(username="alice")
        self.bob = create_test_user(username="bob")

    def expression(self, expression: str) -> ExpressionPolicy:
        return ExpressionPolicy.objects.create(name=generate_id(), expression=expression)

    def bind(self, order: int = 0, target: KerberosService | None = None, **kwargs):
        return PolicyBinding.objects.create(target=target or self.service, order=order, **kwargs)

    def test_principal_for_user(self):
        """TEMPORARY mapping: exact username, skipped rather than escaped"""
        for username, expected in [
            ("alice", "alice@EXAMPLE.COM"),
            ("Alice.Smith_1-2", "Alice.Smith_1-2@EXAMPLE.COM"),
            ("host/x", None),
            ("alice@OTHER.COM", None),
            ("a\\b", None),
            ("a b", None),
            ("tab\there", None),
            ("alice\n", None),
            ("café", None),
            ("", None),
            ("a" * 1100, None),
        ]:
            with self.subTest(username=username):
                self.assertEqual(principal_for_user(User(username=username), REALM), expected)

    def test_no_bindings_nobody(self):
        """A service without bindings allows nobody, unlike an application"""
        result = compute_policy(self.provider)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), set())
        # Users are still eligible for initial tickets
        self.assertEqual(len(result.data["eligible"]), 2)

    def test_user_binding(self):
        self.bind(user=self.alice)
        result = compute_policy(self.provider)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), {"alice@EXAMPLE.COM"})

    def test_group_binding_child_group(self):
        """A group binding allows members of the group's descendants too"""
        parent = Group.objects.create(name=generate_id())
        child = Group.objects.create(name=generate_id())
        child.parents.add(parent)
        child.users.add(self.bob)
        self.bind(group=parent)
        result = compute_policy(self.provider)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), {"bob@EXAMPLE.COM"})

    def test_expression_policies(self):
        self.bind(policy=self.expression("return request.user.username == 'alice'"))
        result = compute_policy(self.provider)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), {"alice@EXAMPLE.COM"})

    def test_expression_policy_failing(self):
        self.bind(policy=self.expression("return False"))
        result = compute_policy(self.provider)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), set())

    def test_mode_all_and_any(self):
        group = Group.objects.create(name=generate_id())
        group.users.add(self.alice, self.bob)
        self.bind(order=0, group=group)
        self.bind(order=1, policy=self.expression("return request.user.username == 'bob'"))
        for mode, expected in [
            (PolicyEngineMode.MODE_ANY, {"alice@EXAMPLE.COM", "bob@EXAMPLE.COM"}),
            (PolicyEngineMode.MODE_ALL, {"bob@EXAMPLE.COM"}),
        ]:
            with self.subTest(mode=mode):
                self.service.policy_engine_mode = mode
                self.service.save()
                result = compute_policy(self.provider)
                self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), expected)

    def test_excluded_users(self):
        """Inactive users, internal service accounts and unmappable usernames are left out"""
        create_test_user(username="inactive", is_active=False)
        create_test_user(username="internal", type=UserTypes.INTERNAL_SERVICE_ACCOUNT)
        for username in ["host/rogue", "carol@EXAMPLE.COM", "dave smith", "eve\\x", "frank\n"]:
            create_test_user(username=username)
        create_test_user(username="svc", type=UserTypes.SERVICE_ACCOUNT)
        self.bind(policy=self.expression("return True"))
        result = compute_policy(self.provider)
        expected = {"alice@EXAMPLE.COM", "bob@EXAMPLE.COM", "svc@EXAMPLE.COM"}
        self.assertEqual(set(result.data["principals"]), expected)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), expected)

    def test_raising_policy_denies_only_that_pair(self):
        """A policy that raises for one user denies that user only (default failure_result)"""
        self.bind(
            policy=self.expression(
                "if request.user.username == 'bob':\n    raise ValueError('boom')\nreturn True"
            )
        )
        result = compute_policy(self.provider)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), {"alice@EXAMPLE.COM"})

    def test_raising_policy_failure_result_true_denies(self):
        """failure_result=True has no effect: a policy that raises still denies"""
        policy = self.expression("raise ValueError('boom')")
        binding = self.bind(policy=policy, failure_result=True)
        result = compute_policy(self.provider)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), set())
        # Not even when negated, which would otherwise turn the failure into an allow
        binding.negate = True
        binding.save()
        result = compute_policy(self.provider)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), set())
        # The binding itself is untouched
        binding.refresh_from_db()
        self.assertTrue(binding.failure_result)

    def test_raising_policy_failure_result_true_any_mode(self):
        """A raising binding with failure_result=True doesn't count as a pass in MODE_ANY"""
        self.bind(order=0, policy=self.expression("raise ValueError('boom')"), failure_result=True)
        self.bind(order=1, user=self.bob)
        result = compute_policy(self.provider)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), {"bob@EXAMPLE.COM"})

    def test_failure_result_true_still_applies_elsewhere(self):
        """Forcing deny is local to the Kerberos compute"""
        from authentik.core.models import Application
        from authentik.policies.engine import PolicyEngine

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        PolicyBinding.objects.create(
            target=app,
            policy=self.expression("raise ValueError('boom')"),
            failure_result=True,
            order=0,
        )
        compute_policy(self.provider)
        engine = PolicyEngine(app, self.alice)
        engine.use_cache = False
        self.assertTrue(engine.build().passing)

    def test_policy_cache_not_used(self):
        """Group changes must show up on the next compute, so results aren't cached"""
        self.bind(policy=self.expression("return True"))
        with (
            patch("authentik.policies.process.cache.set") as cache_set,
            patch("authentik.policies.engine.cache.get_many") as cache_get,
        ):
            compute_policy(self.provider)
        cache_set.assert_not_called()
        cache_get.assert_not_called()

    def test_engine_error_empties_service(self):
        """An engine error empties that service's list and is recorded; others still compute"""
        other = KerberosService.objects.create(
            provider=self.provider, name="HTTP", principal="HTTP/www.example.com"
        )
        self.bind(target=other, user=self.alice)
        self.bind(user=self.alice)
        # A binding to the root Policy type makes the engine raise
        self.bind(order=1, policy=Policy.objects.create(name=generate_id()))
        result = compute_policy(self.provider)
        self.assertEqual(allowed_names(result, "nfs/nfs.example.com"), set())
        self.assertEqual(allowed_names(result, "HTTP/www.example.com"), {"alice@EXAMPLE.COM"})
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(result.errors[0]["service"], "nfs/nfs.example.com")
        self.assertIn("root type", result.errors[0]["message"])

    def test_invalid_stored_service_skipped(self):
        """A principal that bypassed validation is left out and recorded, since the outpost
        would reject the whole payload over it"""
        for principal in ["bob", "nfs/bad host", "krbtgt/EXAMPLE.COM"]:
            KerberosService.objects.create(provider=self.provider, name="x", principal=principal)
        self.bind(user=self.alice)
        result = compute_policy(self.provider)
        self.assertEqual(result.data["machines"], ["nfs/nfs.example.com@EXAMPLE.COM"])
        self.assertEqual(
            [s["principal"] for s in result.data["services"]], ["nfs/nfs.example.com@EXAMPLE.COM"]
        )
        self.assertEqual(
            {error["service"] for error in result.errors},
            {"bob", "nfs/bad host", "krbtgt/EXAMPLE.COM"},
        )
        self.assertIn("bob@EXAMPLE.COM", result.data["principals"])

    def test_no_duplicates(self):
        """The outpost rejects the whole payload on duplicate principals or services"""
        for idx in range(5):
            KerberosService.objects.create(
                provider=self.provider, name=str(idx), principal=f"host/h{idx}.example.com"
            )
            KerberosService.objects.create(
                provider=self.provider, name=str(idx), principal=f"HOST/h{idx}.example.com"
            )
        group = Group.objects.create(name=generate_id())
        group.users.add(self.alice, self.bob)
        # Overlapping bindings must not repeat a user in an allow list
        self.bind(order=0, group=group)
        self.bind(order=1, user=self.alice)
        self.bind(order=2, policy=self.expression("return True"))
        result = compute_policy(self.provider)
        principals = result.data["principals"]
        machines = result.data["machines"]
        services = [service["principal"] for service in result.data["services"]]
        self.assertEqual(len(principals), len(set(principals)))
        self.assertEqual(len(machines), len(set(machines)))
        self.assertEqual(len(services), len(set(services)))
        self.assertFalse(set(principals) & set(machines))
        for service in result.data["services"]:
            self.assertEqual(len(service["allowed"]), len(set(service["allowed"])))
        self.assertEqual(len(result.data["eligible"]), len(set(result.data["eligible"])))

    def test_version(self):
        """The version is stable for identical decisions and changes with them"""
        self.bind(user=self.alice)
        first = compute_policy(self.provider)
        second = compute_policy(self.provider)
        self.assertNotEqual(first.computed_at, second.computed_at)
        self.assertEqual(first.version, second.version)
        self.assertRegex(first.version, r"^[0-9a-f]{64}$")
        self.bind(order=1, user=self.bob)
        third = compute_policy(self.provider)
        self.assertNotEqual(first.version, third.version)
        # Key order doesn't matter
        self.assertEqual(canonical_version({"a": 1, "b": 2}), canonical_version({"b": 2, "a": 1}))

    def test_snapshot_payload(self):
        """The stored decisions and the outpost payload are exactly the contract shape"""
        KerberosService.objects.create(
            provider=self.provider, name="Client", principal="host/client.example.com"
        )
        create_test_user(username="carol")
        group = Group.objects.create(name=generate_id())
        group.users.add(self.alice, self.bob)
        self.bind(group=group)
        update_policy(self.provider)
        snapshot = KerberosPolicySnapshot.objects.get(provider=self.provider)
        self.assertEqual(
            snapshot.data,
            {
                "principals": ["alice@EXAMPLE.COM", "bob@EXAMPLE.COM", "carol@EXAMPLE.COM"],
                "eligible": [0, 1, 2],
                "machines": [
                    "host/client.example.com@EXAMPLE.COM",
                    "nfs/nfs.example.com@EXAMPLE.COM",
                ],
                "services": [
                    {"principal": "host/client.example.com@EXAMPLE.COM", "allowed": []},
                    {"principal": "nfs/nfs.example.com@EXAMPLE.COM", "allowed": [0, 1]},
                ],
            },
        )
        self.assertEqual(snapshot.errors, [])
        self.assertEqual(snapshot.version, canonical_version(snapshot.data))

    def test_save_snapshot_keeps_newer(self):
        """A compute that started earlier can't overwrite a newer result"""
        newer = compute_policy(self.provider)
        older = compute_policy(self.provider)
        older.computed_at = newer.computed_at - timedelta(seconds=5)
        older.data = {**older.data, "principals": []}
        snapshot, changed = save_snapshot(self.provider, newer)
        self.assertIsNotNone(snapshot)
        self.assertTrue(changed)
        snapshot, changed = save_snapshot(self.provider, older)
        self.assertIsNone(snapshot)
        self.assertFalse(changed)
        stored = KerberosPolicySnapshot.objects.get(provider=self.provider)
        self.assertEqual(stored.version, newer.version)
        self.assertEqual(stored.computed_at, newer.computed_at)

    def test_update_policy_pushes_on_change(self):
        """Outposts are told when the version changes, or on the periodic compute"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        outpost.providers.add(self.provider)
        send = "authentik.enterprise.providers.kerberos.tasks.outpost_send_update.send_with_options"
        with patch(send) as push:
            self.assertTrue(update_policy(self.provider))
        self.assertEqual([call.kwargs["args"] for call in push.call_args_list], [(outpost.pk,)])
        with patch(send) as push:
            self.assertFalse(update_policy(self.provider))
        push.assert_not_called()
        with patch(send) as push:
            self.assertFalse(update_policy(self.provider, push_unchanged=True))
        self.assertEqual([call.kwargs["args"] for call in push.call_args_list], [(outpost.pk,)])
        self.bind(user=self.bob)
        with patch(send) as push:
            self.assertTrue(update_policy(self.provider))
        self.assertEqual([call.kwargs["args"] for call in push.call_args_list], [(outpost.pk,)])

    def test_unchanged_compute_refreshes_computed_at(self):
        """computed_at moves forward even when decisions don't change"""
        update_policy(self.provider)
        first = KerberosPolicySnapshot.objects.get(provider=self.provider)
        update_policy(self.provider)
        second = KerberosPolicySnapshot.objects.get(provider=self.provider)
        self.assertEqual(first.version, second.version)
        self.assertGreater(second.computed_at, first.computed_at)
