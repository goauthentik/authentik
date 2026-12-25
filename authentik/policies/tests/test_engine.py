"""policy engine tests"""

from datetime import timedelta
from signal import SIGALRM, alarm, signal
from unittest.mock import patch

from django.core.cache import cache
from django.db import connections
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils.timezone import now

from authentik.core.models import Group
from authentik.core.tests.utils import create_test_user
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id
from authentik.policies.dummy.models import DummyPolicy
from authentik.policies.engine import PolicyEngine
from authentik.policies.exceptions import PolicyEngineException
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import Policy, PolicyBinding, PolicyBindingModel, PolicyEngineMode
from authentik.policies.tests.test_process import clear_policy_cache
from authentik.policies.types import CACHE_PREFIX


class TestPolicyEngine(TestCase):
    """PolicyEngine tests"""

    def setUp(self):
        clear_policy_cache()
        self.user = create_test_user()
        self.policy_false = DummyPolicy.objects.create(
            name=generate_id(), result=False, wait_min=0, wait_max=1
        )
        self.policy_true = DummyPolicy.objects.create(
            name=generate_id(), result=True, wait_min=0, wait_max=1
        )
        self.policy_wrong_type = Policy.objects.create(name=generate_id())
        self.policy_raises = ExpressionPolicy.objects.create(
            name=generate_id(), expression="{{ 0/0 }}"
        )
        self.group_member = Group.objects.create(name=generate_id())
        self.user.groups.add(self.group_member)
        self.group_non_member = Group.objects.create(name=generate_id())

    def test_engine_empty(self):
        """Ensure empty policy list passes"""
        pbm = PolicyBindingModel.objects.create()
        engine = PolicyEngine(pbm, self.user)
        result = engine.build().result
        self.assertEqual(result.passing, True)
        self.assertEqual(result.messages, ())

    def test_engine_simple(self):
        """Ensure simplest use-case"""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, policy=self.policy_true, order=0)
        engine = PolicyEngine(pbm, self.user)
        result = engine.build().result
        self.assertEqual(result.passing, True)
        self.assertEqual(result.messages, ("dummy",))

    def test_engine_policies_single_query(self):
        """Ensure bound policies are loaded with one query, not one per binding"""
        pbm = PolicyBindingModel.objects.create()
        for order in range(3):
            policy = DummyPolicy.objects.create(
                name=generate_id(), result=True, wait_min=0, wait_max=1
            )
            PolicyBinding.objects.create(target=pbm, policy=policy, order=order)
        with CaptureQueriesContext(connections["default"]) as ctx:
            self.assertTrue(PolicyEngine(pbm, self.user).build().passing)
        policy_queries = [
            query
            for query in ctx.captured_queries
            if query["sql"].startswith('SELECT "authentik_policies_policy".')
        ]
        self.assertLessEqual(len(policy_queries), 1)

    def test_engine_mode_all_dyn(self):
        """Ensure all policies passes with AND mode (false and true -> false)"""
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(target=pbm, policy=self.policy_false, order=0)
        PolicyBinding.objects.create(target=pbm, policy=self.policy_true, order=1)
        engine = PolicyEngine(pbm, self.user)
        result = engine.build().result
        self.assertEqual(result.passing, False)
        self.assertEqual(
            result.messages,
            (
                "dummy",
                "dummy",
            ),
        )

    def test_engine_mode_any_dyn(self):
        """Ensure all policies passes with OR mode (false and true -> true)"""
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ANY)
        PolicyBinding.objects.create(target=pbm, policy=self.policy_false, order=0)
        PolicyBinding.objects.create(target=pbm, policy=self.policy_true, order=1)
        engine = PolicyEngine(pbm, self.user)
        result = engine.build().result
        self.assertEqual(result.passing, True)
        self.assertEqual(
            result.messages,
            (
                "dummy",
                "dummy",
            ),
        )

    def test_engine_dry_run_dynamic(self):
        """Dry-run policies execute but do not affect the result or messages."""
        policy_true = ExpressionPolicy.objects.create(
            name=generate_id(), expression='ak_message("effective")\nreturn True'
        )
        policy_false = ExpressionPolicy.objects.create(
            name=generate_id(), expression='ak_message("dry run")\nreturn False'
        )
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(target=pbm, policy=policy_true, order=0)
        dry_run = PolicyBinding.objects.create(
            target=pbm, policy=policy_false, order=1, dry_run=True
        )

        result = PolicyEngine(pbm, self.user).build().result

        self.assertTrue(result.passing)
        self.assertEqual(result.messages, ("effective",))
        self.assertEqual(len(result.source_results), 2)
        dry_run_result = next(
            item for item in result.source_results if item.source_binding.pk == dry_run.pk
        )
        self.assertFalse(dry_run_result.passing)

        with patch(
            "authentik.policies.expression.models.ExpressionPolicy.passes",
            side_effect=AssertionError("cached policies should not be evaluated"),
        ):
            cached_result = PolicyEngine(pbm, self.user).build().result
        self.assertTrue(cached_result.passing)
        self.assertEqual(cached_result.messages, ("effective",))
        self.assertEqual(len(cached_result.source_results), 2)
        self.assertFalse(
            next(
                item
                for item in cached_result.source_results
                if item.source_binding.pk == dry_run.pk
            ).passing
        )
        events = list(
            Event.objects.filter(
                action=EventAction.POLICY_EXECUTION,
                context__binding__pk=dry_run.policy_binding_uuid.hex,
            ).order_by("created")
        )
        self.assertEqual(len(events), 2)
        self.assertTrue(all(event.context["dry_run"] for event in events))
        self.assertEqual([event.context["cached"] for event in events], [False, True])

    def test_engine_dry_run_only_uses_empty_result(self):
        """An engine with only dry-run policies behaves like an empty engine."""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, policy=self.policy_false, order=0, dry_run=True)

        engine = PolicyEngine(pbm, self.user)
        result = engine.build().result

        self.assertTrue(result.passing)
        self.assertEqual(result.messages, ())
        self.assertEqual(len(result.source_results), 1)
        self.assertFalse(result.source_results[0].passing)

    def test_engine_dry_run_static(self):
        """Dry-run static bindings do not affect the effective result."""
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(target=pbm, group=self.group_member, order=0)
        PolicyBinding.objects.create(target=pbm, group=self.group_non_member, order=1, dry_run=True)

        self.assertTrue(PolicyEngine(pbm, self.user).build().passing)

    def test_engine_mode_all_static(self):
        """Ensure all policies passes with OR mode (false and true -> true)"""
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(target=pbm, group=self.group_member, order=0)
        PolicyBinding.objects.create(target=pbm, group=self.group_non_member, order=1)
        engine = PolicyEngine(pbm, self.user)
        result = engine.build().result
        self.assertEqual(result.passing, False)
        self.assertEqual(result.messages, ())

    def test_engine_mode_any_static(self):
        """Ensure all policies passes with OR mode (false and true -> true)"""
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ANY)
        PolicyBinding.objects.create(target=pbm, group=self.group_member, order=0)
        PolicyBinding.objects.create(target=pbm, group=self.group_non_member, order=1)
        engine = PolicyEngine(pbm, self.user)
        result = engine.build().result
        self.assertEqual(result.passing, True)
        self.assertEqual(result.messages, ())

    def test_engine_negate(self):
        """Test negate flag"""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, policy=self.policy_true, negate=True, order=0)
        engine = PolicyEngine(pbm, self.user)
        result = engine.build().result
        self.assertEqual(result.passing, False)
        self.assertEqual(result.messages, ("dummy",))

    def test_engine_policy_error(self):
        """Test policy raising an error flag"""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, policy=self.policy_raises, order=0)
        engine = PolicyEngine(pbm, self.user)
        result = engine.build().result
        self.assertEqual(result.passing, False)
        self.assertEqual(result.messages, ("division by zero",))

    def test_engine_policy_error_failure(self):
        """Test policy raising an error flag"""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(
            target=pbm, policy=self.policy_raises, order=0, failure_result=True
        )
        engine = PolicyEngine(pbm, self.user)
        result = engine.build().result
        self.assertEqual(result.passing, True)
        self.assertEqual(result.messages, ("division by zero",))

    def test_engine_large_result(self):
        """Test a result bigger than a pipe's buffer, which blocked inline policy runs"""
        policy = ExpressionPolicy.objects.create(
            name=generate_id(), expression='return "a" * 100_000'
        )
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, policy=policy, order=0)

        def timeout(*_):
            raise TimeoutError("policy engine blocked")

        previous = signal(SIGALRM, timeout)
        alarm(10)
        try:
            result = PolicyEngine(pbm, self.user).build().result
        finally:
            alarm(0)
            signal(SIGALRM, previous)
        self.assertTrue(result.passing)

    def test_engine_policy_type(self):
        """Test invalid policy type"""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, policy=self.policy_wrong_type, order=0)
        with self.assertRaises(PolicyEngineException):
            engine = PolicyEngine(pbm, self.user)
            engine.build()

    def test_engine_cache(self):
        """Ensure empty policy list passes"""
        pbm = PolicyBindingModel.objects.create()
        binding = PolicyBinding.objects.create(target=pbm, policy=self.policy_false, order=0)
        engine = PolicyEngine(pbm, self.user)
        self.assertEqual(len(cache.keys(f"{CACHE_PREFIX}{binding.policy_binding_uuid.hex}*")), 0)
        self.assertEqual(engine.build().passing, False)
        self.assertEqual(len(cache.keys(f"{CACHE_PREFIX}{binding.policy_binding_uuid.hex}*")), 1)
        self.assertEqual(engine.build().passing, False)
        self.assertEqual(len(cache.keys(f"{CACHE_PREFIX}{binding.policy_binding_uuid.hex}*")), 1)

    def test_engine_cache_disabled(self):
        """Ensure an engine that bypasses the cache doesn't write to it either"""
        pbm = PolicyBindingModel.objects.create()
        binding = PolicyBinding.objects.create(target=pbm, policy=self.policy_false, order=0)
        engine = PolicyEngine(pbm, self.user)
        engine.use_cache = False
        self.assertEqual(engine.build().passing, False)
        self.assertEqual(len(cache.keys(f"{CACHE_PREFIX}{binding.policy_binding_uuid.hex}*")), 0)

    def test_engine_cache_expired(self):
        """Ensure a cached passing result is not used once its binding has expired"""
        pbm = PolicyBindingModel.objects.create()
        binding = PolicyBinding.objects.create(target=pbm, policy=self.policy_true, order=0)
        engine = PolicyEngine(pbm, self.user)
        engine.empty_result = False
        self.assertEqual(engine.build().passing, True)
        self.assertEqual(len(cache.keys(f"{CACHE_PREFIX}{binding.policy_binding_uuid.hex}*")), 1)

        binding.expiring = True
        binding.expires = now() - timedelta(minutes=10)
        binding.save()
        self.assertEqual(len(cache.keys(f"{CACHE_PREFIX}{binding.policy_binding_uuid.hex}*")), 0)

        engine = PolicyEngine(pbm, self.user)
        engine.empty_result = False
        self.assertEqual(engine.build().passing, False)

    def test_engine_cache_binding_deleted(self):
        """Ensure deleting a binding removes its cached policy results"""
        pbm = PolicyBindingModel.objects.create()
        binding = PolicyBinding.objects.create(target=pbm, policy=self.policy_true, order=0)
        engine = PolicyEngine(pbm, self.user)
        self.assertEqual(engine.build().passing, True)
        cache_prefix = f"{CACHE_PREFIX}{binding.policy_binding_uuid.hex}*"
        self.assertEqual(len(cache.keys(cache_prefix)), 1)

        binding.delete()

        self.assertEqual(len(cache.keys(cache_prefix)), 0)

    def test_engine_static_bindings(self):
        """Test static bindings"""
        group_a = Group.objects.create(name=generate_id())
        group_b = Group.objects.create(name=generate_id())
        group_b.users.add(self.user)
        user = create_test_user()

        for case in [
            {
                "message": "Group, not member",
                "binding_args": {"group": group_a},
                "passing": False,
            },
            {
                "message": "Group, member",
                "binding_args": {"group": group_b},
                "passing": True,
            },
            {
                "message": "User, other",
                "binding_args": {"user": user},
                "passing": False,
            },
            {
                "message": "User, same",
                "binding_args": {"user": self.user},
                "passing": True,
            },
        ]:
            with self.subTest(case["message"]):
                pbm = PolicyBindingModel.objects.create()
                for x in range(1000):
                    PolicyBinding.objects.create(target=pbm, order=x, **case["binding_args"])
                engine = PolicyEngine(pbm, self.user)
                engine.use_cache = False
                with CaptureQueriesContext(connections["default"]) as ctx:
                    engine.build()
                self.assertLess(ctx.final_queries, 1000)
                self.assertEqual(engine.result.passing, case["passing"])

    def test_engine_group_complex(self):
        """Test more complex group setups"""
        group_a = Group.objects.create(name=generate_id())
        group_b = Group.objects.create(name=generate_id())
        group_b.parents.add(group_a)
        user = create_test_user()
        group_b.users.add(user)
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, order=0, group=group_a)
        engine = PolicyEngine(pbm, user)
        engine.use_cache = False
        with CaptureQueriesContext(connections["default"]) as ctx:
            engine.build()
        self.assertLess(ctx.final_queries, 1000)
        self.assertTrue(engine.result.passing)

    def test_engine_expired(self):
        """Ensure that expired binding does not pass"""
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(
            target=pbm,
            user=self.user,
            order=0,
            expiring=True,
            expires=now() - timedelta(minutes=10),
        )
        engine = PolicyEngine(pbm, self.user)
        engine.empty_result = False
        result = engine.build().result
        self.assertEqual(result.passing, False)
        self.assertEqual(result.messages, ())
