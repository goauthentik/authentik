"""policy engine tests"""

from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.db import connections
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils.timezone import now

from authentik.core.models import Actor, ActorPolicyInheritance, Group, User, UserTypes
from authentik.core.tests.utils import create_test_user
from authentik.lib.generators import generate_id
from authentik.policies.dummy.models import DummyPolicy
from authentik.policies.engine import FilterPolicyEngine, PolicyEngine
from authentik.policies.models import PolicyBinding, PolicyBindingModel, PolicyEngineMode
from authentik.policies.process import cache_key
from authentik.policies.tests.test_process import clear_policy_cache
from authentik.policies.types import CACHE_PREFIX, PolicyRequest


class TestFilterPolicyEngine(TestCase):
    """FilterPolicyEngine tests"""

    def setUp(self):
        clear_policy_cache()
        self.policy_true = DummyPolicy.objects.create(
            name=generate_id(), result=True, wait_min=0, wait_max=1
        )
        self.group_a = Group.objects.create(name=generate_id())
        self.group_b = Group.objects.create(name=generate_id())
        self.user_a = create_test_user()
        self.user_b = create_test_user()
        self.user_c = create_test_user()
        self.user_a.groups.add(self.group_a)
        self.user_b.groups.add(self.group_a)
        self.user_b.groups.add(self.group_b)
        self.users = User.objects.filter(pk__in=[self.user_a.pk, self.user_b.pk, self.user_c.pk])

    def test_multi_engine_empty(self):
        """No bindings at all -> empty_result decides"""
        pbm = PolicyBindingModel.objects.create()
        engine = FilterPolicyEngine(pbm, self.users)
        self.assertEqual(
            set(engine.build().result.values_list("pk", flat=True)),
            {self.user_a.pk, self.user_b.pk, self.user_c.pk},
        )

        engine = FilterPolicyEngine(pbm, self.users)
        engine.empty_result = False
        self.assertEqual(set(engine.build().result.values_list("pk", flat=True)), set())

    def test_multi_engine_static_group_any(self):
        """MODE_ANY static group binding"""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        engine = FilterPolicyEngine(pbm, self.users)
        self.assertEqual(
            set(engine.build().result.values_list("pk", flat=True)),
            {self.user_a.pk, self.user_b.pk},
        )

    def test_multi_engine_static_group_all(self):
        """MODE_ALL with two group bindings: only members of both pass"""
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        PolicyBinding.objects.create(target=pbm, group=self.group_b, order=1)
        engine = FilterPolicyEngine(pbm, self.users)
        self.assertEqual(
            set(engine.build().result.values_list("pk", flat=True)),
            {self.user_b.pk},
        )

    def test_multi_engine_static_user_binding(self):
        """Direct user binding"""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, user=self.user_c, order=0)
        engine = FilterPolicyEngine(pbm, self.users)
        self.assertEqual(
            set(engine.build().result.values_list("pk", flat=True)),
            {self.user_c.pk},
        )

    def test_multi_engine_negate(self):
        """Negated group binding excludes members instead of including them"""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, negate=True, order=0)
        engine = FilterPolicyEngine(pbm, self.users)
        self.assertEqual(
            set(engine.build().result.values_list("pk", flat=True)),
            {self.user_c.pk},
        )

    def test_multi_engine_group_hierarchy(self):
        """A binding on a parent group also matches users only in a descendant group"""
        group_parent = Group.objects.create(name=generate_id())
        self.group_b.parents.add(group_parent)
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=group_parent, order=0)
        engine = FilterPolicyEngine(pbm, self.users)
        # user_b is in group_b, a descendant of group_parent
        self.assertEqual(
            set(engine.build().result.values_list("pk", flat=True)),
            {self.user_b.pk},
        )

    def test_multi_engine_policy_fallback(self):
        """Real Policy bindings can't be translated to SQL and fall back to per-user
        PolicyEngine evaluation; correctness must be preserved on this slow path."""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, policy=self.policy_true, order=0)
        engine = FilterPolicyEngine(pbm, self.users)
        self.assertEqual(
            set(engine.build().result.values_list("pk", flat=True)),
            {self.user_a.pk, self.user_b.pk, self.user_c.pk},
        )

    def test_multi_engine_dry_run(self):
        """Dry-run bindings do not affect filtered users."""
        policy_false = DummyPolicy.objects.create(
            name=generate_id(), result=False, wait_min=0, wait_max=1
        )
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        dry_run = PolicyBinding.objects.create(
            target=pbm, policy=policy_false, order=1, dry_run=True
        )

        result = FilterPolicyEngine(pbm, self.users).build().result

        self.assertEqual(
            set(result.values_list("pk", flat=True)),
            {self.user_a.pk, self.user_b.pk},
        )
        self.assertEqual(len(cache.keys(f"{CACHE_PREFIX}{dry_run.policy_binding_uuid.hex}*")), 3)

        with patch(
            "authentik.policies.dummy.models.DummyPolicy.passes",
            side_effect=AssertionError("cached dry-run policy should not be evaluated"),
        ):
            cached_result = FilterPolicyEngine(pbm, self.users).build().result
        self.assertEqual(
            set(cached_result.values_list("pk", flat=True)),
            {self.user_a.pk, self.user_b.pk},
        )

    def test_dry_run_prefetch_only_fetches_evaluated_pairs(self):
        """Static-failing users need only dry-run cache entries, in one bulk read."""
        target = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(target=target, group=self.group_a, order=0)
        enforced = PolicyBinding.objects.create(target=target, policy=self.policy_true, order=1)
        observed = PolicyBinding.objects.create(
            target=target, policy=self.policy_true, order=2, dry_run=True
        )
        with patch("authentik.policies.engine.cache.get_many", return_value={}) as get_many:
            FilterPolicyEngine(target, self.users).build()
        get_many.assert_called_once()
        expected = {
            cache_key(binding, PolicyRequest(user))
            for user, bindings in (
                (self.user_a, [enforced, observed]),
                (self.user_b, [enforced, observed]),
                (self.user_c, [observed]),
            )
            for binding in bindings
        }
        self.assertEqual(set(get_many.call_args.args[0]), expected)

    def test_multi_engine_mixed_static_and_policy_mode_all_prefilters(self):
        """MODE_ALL with a static binding and a real policy: static binding restricts
        the candidate set before per-user policy evaluation."""
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        PolicyBinding.objects.create(target=pbm, policy=self.policy_true, order=1)
        engine = FilterPolicyEngine(pbm, self.users)
        self.assertEqual(
            set(engine.build().result.values_list("pk", flat=True)),
            {self.user_a.pk, self.user_b.pk},
        )

    def test_multi_engine_static_query_count_independent_of_user_count(self):
        """Query count for the static-only path must not scale with the number of
        bindings or users -- it must be evaluated as a single SQL filter."""
        pbm = PolicyBindingModel.objects.create()
        for x in range(1000):
            PolicyBinding.objects.create(target=pbm, order=x, group=self.group_a)
        engine = FilterPolicyEngine(pbm, self.users)
        with CaptureQueriesContext(connections["default"]) as ctx:
            result = set(engine.build().result.values_list("pk", flat=True))
        self.assertLess(ctx.final_queries, 1000)
        self.assertEqual(result, {self.user_a.pk, self.user_b.pk})

    def test_dynamic_path_query_count_independent_of_user_count(self):
        """The slow (per-user Policy) path must not re-fetch bindings or re-run the
        static-binding aggregate per user -- query count must not scale with the
        number of candidate users.

        Cache backend here is DB-backed (django_postgres_cache), so a cache *write*
        for a never-before-seen user is itself a DB INSERT -- that's an unavoidable,
        real cost unrelated to what this test checks. Both runs are pre-warmed first
        so the measured query count reflects only bindings/static-aggregate fetching
        and cache *reads*, not first-time policy evaluation writes.
        """
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        PolicyBinding.objects.create(target=pbm, policy=self.policy_true, order=1)

        FilterPolicyEngine(pbm, self.users).build()  # warm cache for the small set
        with CaptureQueriesContext(connections["default"]) as ctx_small:
            list(FilterPolicyEngine(pbm, self.users).build().result)
        baseline_queries = len(ctx_small.captured_queries)

        new_pks = []
        for _ in range(50):
            uid = generate_id()
            user = User.objects.create(username=uid, name=uid, email=f"{uid}@goauthentik.io")
            user.groups.add(self.group_a)
            new_pks.append(user.pk)
        larger_users = User.objects.filter(
            pk__in=[self.user_a.pk, self.user_b.pk, self.user_c.pk] + new_pks
        )

        FilterPolicyEngine(pbm, larger_users).build()  # warm cache for the larger set
        with CaptureQueriesContext(connections["default"]) as ctx_large:
            list(FilterPolicyEngine(pbm, larger_users).build().result)

        self.assertLessEqual(
            len(ctx_large.captured_queries),
            baseline_queries + 2,
            (
                f"Query count grew from {baseline_queries} to "
                f"{len(ctx_large.captured_queries)} after adding 50 users -- bindings "
                "or the static aggregate are being re-evaluated per user."
            ),
        )

    def test_multi_engine_no_policy_engine_instantiated_for_static_path(self):
        """Purely static bindings must never instantiate a per-user PolicyEngine."""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        with patch("authentik.policies.engine.PolicyEngine") as mock_engine:
            engine = FilterPolicyEngine(pbm, self.users)
            list(engine.build().result)
        self.assertEqual(mock_engine.call_count, 0)

    def test_negate_matches_single_user_engine(self):
        """Cross-validate FilterPolicyEngine's negated static-binding handling against
        the per-user PolicyEngine (the source of truth for negate semantics), across
        group hierarchy, user bindings, and MODE_ALL/MODE_ANY combinations.

        This asserts *agreement* with PolicyEngine rather than hand-computed expected
        sets, so it can't be wrong in the same way as the implementation being tested.
        """
        group_parent = Group.objects.create(name=generate_id())
        group_child = Group.objects.create(name=generate_id())
        group_child.parents.add(group_parent)
        group_other = Group.objects.create(name=generate_id())

        user_top = create_test_user()  # member of group_parent directly
        user_leaf = create_test_user()  # member of group_child only (descendant of parent)
        user_other = create_test_user()  # member of group_other only
        user_none = create_test_user()  # no groups
        user_multi = create_test_user()  # member of group_child and group_other

        user_top.groups.add(group_parent)
        user_leaf.groups.add(group_child)
        user_other.groups.add(group_other)
        user_multi.groups.add(group_child)
        user_multi.groups.add(group_other)

        all_users = [user_top, user_leaf, user_other, user_none, user_multi]
        users_qs = User.objects.filter(pk__in=[u.pk for u in all_users])

        scenarios = [
            (
                "negate group (with hierarchy)",
                PolicyEngineMode.MODE_ANY,
                [{"group": group_parent, "negate": True}],
            ),
            (
                "negate user",
                PolicyEngineMode.MODE_ANY,
                [{"user": user_leaf, "negate": True}],
            ),
            (
                "MODE_ALL negate + positive",
                PolicyEngineMode.MODE_ALL,
                [{"group": group_parent, "negate": True}, {"group": group_other}],
            ),
            (
                "MODE_ANY negate + positive",
                PolicyEngineMode.MODE_ANY,
                [{"group": group_parent, "negate": True}, {"group": group_other}],
            ),
            (
                "multiple negated bindings, MODE_ALL",
                PolicyEngineMode.MODE_ALL,
                [
                    {"group": group_parent, "negate": True},
                    {"user": user_other, "negate": True},
                ],
            ),
            (
                "multiple negated bindings, MODE_ANY",
                PolicyEngineMode.MODE_ANY,
                [
                    {"group": group_parent, "negate": True},
                    {"user": user_other, "negate": True},
                ],
            ),
        ]

        for message, mode, binding_specs in scenarios:
            with self.subTest(message):
                pbm = PolicyBindingModel.objects.create(policy_engine_mode=mode)
                for idx, spec in enumerate(binding_specs):
                    PolicyBinding.objects.create(target=pbm, order=idx, **spec)

                engine = FilterPolicyEngine(pbm, users_qs)
                batch_passing = set(engine.build().result.values_list("pk", flat=True))

                for user in all_users:
                    single = PolicyEngine(pbm, user)
                    single.use_cache = False
                    expected = single.build().passing
                    self.assertEqual(
                        user.pk in batch_passing,
                        expected,
                        f"{message}: mismatch for user {user.pk}",
                    )

    def test_static_bindings_match_single_user_engine(self):
        """Cross-validate static group/user bindings against the per-user PolicyEngine,
        including group hierarchy and users matching several bindings, and make sure
        users matching several bindings (or several descendant groups) aren't duplicated."""
        group_parent = Group.objects.create(name=generate_id())
        group_child = Group.objects.create(name=generate_id())
        group_grandchild = Group.objects.create(name=generate_id())
        group_child.parents.add(group_parent)
        group_grandchild.parents.add(group_child)
        group_other = Group.objects.create(name=generate_id())

        user_top = create_test_user()  # parent only
        user_leaf = create_test_user()  # grandchild only
        user_all = create_test_user()  # parent, child, grandchild and other
        user_other = create_test_user()  # other only
        user_none = create_test_user()  # no groups

        user_top.groups.add(group_parent)
        user_leaf.groups.add(group_grandchild)
        user_all.groups.add(group_parent, group_child, group_grandchild, group_other)
        user_other.groups.add(group_other)

        all_users = [user_top, user_leaf, user_all, user_other, user_none]
        users_qs = User.objects.filter(pk__in=[u.pk for u in all_users])

        scenarios = [
            ("group with descendants", PolicyEngineMode.MODE_ANY, [{"group": group_parent}]),
            ("child group", PolicyEngineMode.MODE_ANY, [{"group": group_child}]),
            (
                "two groups, MODE_ANY",
                PolicyEngineMode.MODE_ANY,
                [{"group": group_parent}, {"group": group_other}],
            ),
            (
                "two groups, MODE_ALL",
                PolicyEngineMode.MODE_ALL,
                [{"group": group_parent}, {"group": group_other}],
            ),
            (
                "user and group, MODE_ANY",
                PolicyEngineMode.MODE_ANY,
                [{"user": user_none}, {"group": group_child}],
            ),
            (
                "user and group, MODE_ALL",
                PolicyEngineMode.MODE_ALL,
                [{"user": user_all}, {"group": group_grandchild}],
            ),
        ]

        for message, mode, binding_specs in scenarios:
            with self.subTest(message):
                pbm = PolicyBindingModel.objects.create(policy_engine_mode=mode)
                for idx, spec in enumerate(binding_specs):
                    PolicyBinding.objects.create(target=pbm, order=idx, **spec)

                result = FilterPolicyEngine(pbm, users_qs).build().result
                batch = list(result.values_list("pk", flat=True))
                self.assertEqual(len(batch), len(set(batch)), f"{message}: duplicate rows")
                self.assertEqual(result.count(), len(set(batch)), f"{message}: count mismatch")

                for user in all_users:
                    single = PolicyEngine(pbm, user)
                    single.use_cache = False
                    self.assertEqual(
                        user.pk in batch,
                        single.build().passing,
                        f"{message}: mismatch for user {user.pk}",
                    )

    def test_static_group_binding_uses_exists(self):
        """Static group bindings are translated to EXISTS instead of a join, so the result
        needs no DISTINCT (which would sort every user column of the whole set)"""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        PolicyBinding.objects.create(target=pbm, group=self.group_b, order=1)
        result = FilterPolicyEngine(pbm, self.users).build().result
        self.assertFalse(result.query.distinct)
        self.assertIn("EXISTS", str(result.query))
        # user_b is in both bound groups
        self.assertEqual(
            sorted(result.values_list("pk", flat=True)),
            sorted([self.user_a.pk, self.user_b.pk]),
        )

    def test_static_bindings_respect_base_filters(self):
        """Filters applied to the user queryset (e.g. pk ranges used by outgoing sync pages)
        restrict the result"""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        users = self.users.filter(pk__gte=self.user_b.pk, pk__lte=self.user_c.pk)
        result = FilterPolicyEngine(pbm, users).build().result
        self.assertEqual(set(result.values_list("pk", flat=True)), {self.user_b.pk})

    def test_bulk_cache_prefetch_single_round_trip(self):
        """The slow (per-user Policy) path must fetch cache entries via a single
        cache.get_many() call instead of one cache.get() per (binding, user) pair."""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, policy=self.policy_true, order=0)

        with (
            patch(
                "authentik.policies.engine.cache.get_many", wraps=cache.get_many
            ) as mock_get_many,
            patch("authentik.policies.engine.cache.get", wraps=cache.get) as mock_get,
        ):
            engine = FilterPolicyEngine(pbm, self.users)
            result = set(engine.build().result.values_list("pk", flat=True))

        self.assertEqual(result, {self.user_a.pk, self.user_b.pk, self.user_c.pk})
        mock_get_many.assert_called_once()
        mock_get.assert_not_called()

    def test_multi_engine_expired_static_binding_ignored(self):
        """An expired static binding is excluded from evaluation entirely -- it must
        not affect users who would otherwise pass via a still-active binding."""
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        PolicyBinding.objects.create(
            target=pbm,
            group=self.group_b,
            order=1,
            expiring=True,
            expires=now() - timedelta(minutes=10),
        )
        engine = FilterPolicyEngine(pbm, self.users)
        self.assertEqual(
            set(engine.build().result.values_list("pk", flat=True)),
            {self.user_a.pk, self.user_b.pk},
        )

    def test_multi_engine_expired_policy_binding_ignored(self):
        """An expired real-Policy binding is excluded from evaluation entirely, even
        though (were it not expired) it would force MODE_ALL to fail for everyone."""
        policy_false = DummyPolicy.objects.create(
            name=generate_id(), result=False, wait_min=0, wait_max=1
        )
        pbm = PolicyBindingModel.objects.create(policy_engine_mode=PolicyEngineMode.MODE_ALL)
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        PolicyBinding.objects.create(
            target=pbm,
            policy=policy_false,
            order=1,
            expiring=True,
            expires=now() - timedelta(minutes=10),
        )
        engine = FilterPolicyEngine(pbm, self.users)
        self.assertEqual(
            set(engine.build().result.values_list("pk", flat=True)),
            {self.user_a.pk, self.user_b.pk},
        )

    def test_cache_reused_across_builds(self):
        """A second FilterPolicyEngine.build() must reuse the PolicyResults cached by
        the first build (bulk-prefetched via one cache.get_many()) instead of
        re-evaluating the (slow, per-user) DummyPolicy again."""
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, policy=self.policy_true, order=0)

        # First build populates the cache (real DummyPolicy evaluation happens).
        first = set(FilterPolicyEngine(pbm, self.users).build().result.values_list("pk", flat=True))
        self.assertEqual(first, {self.user_a.pk, self.user_b.pk, self.user_c.pk})

        with (
            patch(
                "authentik.policies.engine.cache.get_many", wraps=cache.get_many
            ) as mock_get_many,
            patch(
                "authentik.policies.dummy.models.DummyPolicy.passes",
                side_effect=AssertionError("policy should be served from cache, not re-evaluated"),
            ),
        ):
            engine = FilterPolicyEngine(pbm, self.users)
            second = set(engine.build().result.values_list("pk", flat=True))

        self.assertEqual(second, {self.user_a.pk, self.user_b.pk, self.user_c.pk})
        mock_get_many.assert_called_once()

    def _mirror_actor(self, parent: User | None) -> Actor:
        uid = generate_id()
        return Actor.objects.create(
            username=uid,
            name=uid,
            email=f"{uid}@goauthentik.io",
            parent=parent,
            policy_behavior=ActorPolicyInheritance.MIRROR,
            type=UserTypes.SERVICE_ACCOUNT,
        )

    def test_mirror_actor_evaluated_as_parent(self):
        """A MIRROR actor passes iff the identity it mirrors passes, folded into the same
        evaluation -- no per-actor PolicyEngine is spawned on the static path."""
        actor_a = self._mirror_actor(self.user_a)  # user_a is in group_a
        actor_c = self._mirror_actor(self.user_c)  # user_c is in no group
        users = User.objects.filter(pk__in=[actor_a.pk, actor_c.pk, self.user_a.pk, self.user_c.pk])
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)

        with patch("authentik.policies.engine.PolicyEngine") as mock_engine:
            result = set(FilterPolicyEngine(pbm, users).build().result.values_list("pk", flat=True))

        # actor_a mirrors user_a (in group_a) -> passes; actor_c mirrors user_c -> denied.
        self.assertEqual(result, {self.user_a.pk, actor_a.pk})
        self.assertEqual(mock_engine.call_count, 0)

    def test_mirror_actor_without_parent_in_set(self):
        """The mirrored parent need not itself be in the queryset."""
        actor_a = self._mirror_actor(self.user_a)
        users = User.objects.filter(pk__in=[actor_a.pk, self.user_c.pk])
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)

        engine = FilterPolicyEngine(pbm, users)
        result = set(engine.build().result.values_list("pk", flat=True))
        # Only the actor passes (via user_a's membership); user_a itself is not in the result set.
        self.assertEqual(result, {actor_a.pk})

    def test_mirror_actor_query_count_independent_of_service_accounts(self):
        """Finding MIRROR actors must not issue a query per service account in the set."""
        service_accounts = [create_test_user(type=UserTypes.SERVICE_ACCOUNT).pk for _ in range(25)]
        actor_a = self._mirror_actor(self.user_a)
        users = User.objects.filter(pk__in=[*service_accounts, actor_a.pk])
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)

        engine = FilterPolicyEngine(pbm, users)
        with CaptureQueriesContext(connections["default"]) as ctx:
            result = set(engine.build().result.values_list("pk", flat=True))
        self.assertEqual(result, {actor_a.pk})
        self.assertLess(len(ctx.captured_queries), 15)

    def test_mirror_actor_chain(self):
        """An actor mirroring another MIRROR actor is evaluated as the end of the chain."""
        actor_a = self._mirror_actor(self.user_a)  # user_a is in group_a
        actor_of_actor = self._mirror_actor(actor_a)
        actor_c = self._mirror_actor(self.user_c)  # user_c is in no group
        users = User.objects.filter(pk__in=[actor_of_actor.pk, actor_c.pk])
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)

        result = set(FilterPolicyEngine(pbm, users).build().result.values_list("pk", flat=True))
        self.assertEqual(result, {actor_of_actor.pk})

    def test_mirror_actor_without_parent_evaluated_as_itself(self):
        """A MIRROR actor with no parent has nothing to mirror and is evaluated as itself."""
        actor = self._mirror_actor(None)
        users = User.objects.filter(pk__in=[actor.pk])
        pbm = PolicyBindingModel.objects.create()

        result = set(FilterPolicyEngine(pbm, users).build().result.values_list("pk", flat=True))
        self.assertEqual(result, {actor.pk})

        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)
        result = set(FilterPolicyEngine(pbm, users).build().result.values_list("pk", flat=True))
        self.assertEqual(result, set())

    def test_mirror_actor_expired(self):
        """An expired MIRROR actor is hidden from the default Actor manager, so it does not
        mirror its parent and is evaluated as itself."""
        actor_a = self._mirror_actor(self.user_a)  # user_a is in group_a
        actor_a.expiring = True
        actor_a.expires = now() - timedelta(minutes=10)
        actor_a.save()
        users = User.objects.filter(pk__in=[actor_a.pk])
        pbm = PolicyBindingModel.objects.create()
        PolicyBinding.objects.create(target=pbm, group=self.group_a, order=0)

        result = set(FilterPolicyEngine(pbm, users).build().result.values_list("pk", flat=True))
        self.assertEqual(result, set())
