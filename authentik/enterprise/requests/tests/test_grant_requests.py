from datetime import timedelta

from django.urls import reverse
from django.utils.timezone import now
from rest_framework.test import APITestCase

from authentik.brands.models import Brand
from authentik.core.models import Application, Group
from authentik.core.tests.utils import create_test_user
from authentik.enterprise.requests.models import (
    GrantRequest,
    GrantRequestApproval,
    GrantRequestTarget,
    RequestRule,
    RequestRuleBinding,
    RequestStatus,
)
from authentik.events.models import Event, EventAction
from authentik.flows.models import Flow, FlowDesignation
from authentik.lib.generators import generate_id
from authentik.lib.utils.time import timedelta_from_string
from authentik.policies.models import PolicyBinding


class GrantRequestsTests(APITestCase):

    def _grant_perms(self, user):
        user.assign_perms_to_managed_role("authentik_requests.view_grantrequest")
        user.assign_perms_to_managed_role("authentik_requests.fulfill_grantrequest")
        user.assign_perms_to_managed_role("authentik_requests.revoke_grantrequest")

    def test_fulfill_access_user(self):
        reviewer = create_test_user()
        self._grant_perms(reviewer)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule, user=reviewer, order=0)

        requester = create_test_user()
        req = GrantRequest.objects.create(
            created_by=requester,
        )
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer)

        res = self.client.patch(
            reverse(
                "authentik_api:grantrequest-fulfill",
                kwargs={
                    "pk": req.pk,
                },
            ),
            data={
                "status": "approved",
                "data": {},
            },
        )
        self.assertEqual(res.status_code, 204, res.content)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.APPROVED)
        self.assertTrue(PolicyBinding.objects.filter(user=requester, target=app).exists())

    def test_fulfill_approval_fires_event(self):
        """Approving a request emits an ACCESS_REQUEST_APPROVED event"""
        reviewer = create_test_user()
        self._grant_perms(reviewer)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule, user=reviewer, order=0)

        req = GrantRequest.objects.create(created_by=create_test_user())
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer)
        res = self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {"note": "approved for the migration"}},
        )
        self.assertEqual(res.status_code, 204, res.content)
        event = Event.objects.get(
            action=EventAction.ACCESS_REQUEST_APPROVED,
            context__model__pk=req.pk.hex,
        )
        self.assertEqual(
            [
                (approval["reviewer"]["pk"], approval["status"], approval["data"])
                for approval in event.context["approvals"]
            ],
            [(reviewer.pk, RequestStatus.APPROVED, {"note": "approved for the migration"})],
        )
        self.assertEqual(event.context["targets"][0]["model_name"], "application")
        self.assertEqual(event.context["targets"][0]["name"], app.name)

    def test_fulfill_access_group(self):
        reviewer = create_test_user()
        self._grant_perms(reviewer)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule, target=app)
        group = Group.objects.create(name=generate_id())
        group.users.add(reviewer)
        PolicyBinding.objects.create(target=rule, group=group, order=0)

        requester = create_test_user()
        req = GrantRequest.objects.create(
            created_by=requester,
        )
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer)

        res = self.client.patch(
            reverse(
                "authentik_api:grantrequest-fulfill",
                kwargs={
                    "pk": req.pk,
                },
            ),
            data={
                "status": "approved",
                "data": {},
            },
        )
        self.assertEqual(res.status_code, 204, res.content)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.APPROVED)
        self.assertTrue(PolicyBinding.objects.filter(user=requester, target=app).exists())

    def test_fulfill_access_none(self):
        reviewer = create_test_user()
        self._grant_perms(reviewer)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule, target=app)
        # reviewer has no PolicyBinding relation to the rule at all

        req = GrantRequest.objects.create(
            created_by=create_test_user(),
        )
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer)

        res = self.client.patch(
            reverse(
                "authentik_api:grantrequest-fulfill",
                kwargs={
                    "pk": req.pk,
                },
            ),
            data={
                "status": "approved",
                "data": {},
            },
        )
        self.assertEqual(res.status_code, 400)

    def test_fulfill_rejects_self_approval(self):
        """A requester who is also an eligible reviewer for the rule cannot fulfill
        (approve or deny) their own request"""
        requester = create_test_user()
        self._grant_perms(requester)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule, user=requester, order=0)

        req = GrantRequest.objects.create(created_by=requester)
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(requester)

        res = self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {}},
        )
        self.assertEqual(res.status_code, 400)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.CREATED)
        self.assertFalse(PolicyBinding.objects.filter(user=requester, target=app).exists())

    def test_fulfill_min_reviewers_requires_multiple_approvals(self):
        """A rule with min_reviewers=2 must not grant access after only one approval"""
        reviewer_a = create_test_user()
        self._grant_perms(reviewer_a)
        reviewer_b = create_test_user()
        self._grant_perms(reviewer_b)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(
            name=generate_id(),
            min_reviewers=2,
        )
        RequestRuleBinding.objects.create(rule=rule, target=app)
        group = Group.objects.create(name=generate_id())
        group.users.add(reviewer_a, reviewer_b)
        PolicyBinding.objects.create(target=rule, group=group, order=0)

        requester = create_test_user()
        req = GrantRequest.objects.create(created_by=requester)
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer_a)
        res = self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {}},
        )
        self.assertEqual(res.status_code, 204, res.content)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.CREATED)
        self.assertFalse(PolicyBinding.objects.filter(user=requester, target=app).exists())

        self.client.force_login(reviewer_b)
        res = self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {}},
        )
        self.assertEqual(res.status_code, 204, res.content)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.APPROVED)
        self.assertTrue(PolicyBinding.objects.filter(user=requester, target=app).exists())

    def test_fulfill_denial_overrides_pending_approvals(self):
        """A single denial finalizes the request even if min_reviewers hasn't been reached"""
        reviewer_a = create_test_user()
        self._grant_perms(reviewer_a)
        reviewer_b = create_test_user()
        self._grant_perms(reviewer_b)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(
            name=generate_id(),
            min_reviewers=2,
        )
        RequestRuleBinding.objects.create(rule=rule, target=app)
        group = Group.objects.create(name=generate_id())
        group.users.add(reviewer_a, reviewer_b)
        PolicyBinding.objects.create(target=rule, group=group, order=0)

        requester = create_test_user()
        req = GrantRequest.objects.create(created_by=requester)
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer_a)
        self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {"note": "fine by me"}},
        )

        self.client.force_login(reviewer_b)
        res = self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "denied", "data": {"note": "no ticket attached"}},
        )
        self.assertEqual(res.status_code, 204, res.content)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.DENIED)
        self.assertFalse(PolicyBinding.objects.filter(user=requester, target=app).exists())
        event = Event.objects.get(
            action=EventAction.ACCESS_REQUEST_DENIED,
            context__model__pk=req.pk.hex,
        )
        self.assertEqual(event.user["pk"], reviewer_b.pk)
        self.assertEqual(
            [
                (approval["reviewer"]["pk"], approval["status"], approval["data"])
                for approval in event.context["approvals"]
            ],
            [
                (reviewer_a.pk, RequestStatus.APPROVED, {"note": "fine by me"}),
                (reviewer_b.pk, RequestStatus.DENIED, {"note": "no ticket attached"}),
            ],
        )

    def test_fulfill_repeated_approval_is_idempotent(self):
        """Approving twice as the same reviewer must not create duplicate approval rows"""
        reviewer = create_test_user()
        self._grant_perms(reviewer)
        other_group_member = create_test_user()

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(
            name=generate_id(),
            min_reviewers=2,
        )
        RequestRuleBinding.objects.create(rule=rule, target=app)
        group = Group.objects.create(name=generate_id())
        group.users.add(reviewer, other_group_member)
        PolicyBinding.objects.create(target=rule, group=group, order=0)

        req = GrantRequest.objects.create(created_by=create_test_user())
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer)
        for _ in range(2):
            res = self.client.patch(
                reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
                data={"status": "approved", "data": {}},
            )
            self.assertEqual(res.status_code, 204, res.content)

        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.CREATED)
        self.assertEqual(GrantRequestApproval.objects.filter(request=req).count(), 1)

    def test_fulfill_grant_expiry_uses_requested_expiry(self):
        """The granted PolicyBinding's expiry comes from requested_expiry (resolved at
        request-creation time), not from the request's own (pending) expires"""
        reviewer = create_test_user()
        self._grant_perms(reviewer)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule, user=reviewer, order=0)

        requester = create_test_user()
        req = GrantRequest.objects.create(
            created_by=requester,
            expiring=True,
            expires=now() + timedelta(hours=6),
            requested_expiry="minutes=10",
        )
        GrantRequestTarget.objects.create(request=req, target=app)

        before = now()
        self.client.force_login(reviewer)
        res = self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {}},
        )
        self.assertEqual(res.status_code, 204, res.content)

        binding = PolicyBinding.objects.get(user=requester, target=app)
        self.assertTrue(binding.expiring)
        self.assertGreater(binding.expires, before + timedelta(minutes=9))
        self.assertLess(binding.expires, before + timedelta(minutes=11))

    def test_approved_request_not_reaped_after_pending_window(self):
        """On approval `expires` must switch from the pending-window timer to the grant's
        lifetime, so an approved-and-active request isn't deleted by clean_expired_models
        (which would orphan the granted PolicyBinding and drop the audit/revoke trail)."""
        reviewer = create_test_user()
        self._grant_perms(reviewer)

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule, user=reviewer, order=0)

        requester = create_test_user()
        # Pending window already lapsed, but the grant should last a long time.
        req = GrantRequest.objects.create(
            created_by=requester,
            expiring=True,
            expires=now() - timedelta(minutes=1),
            requested_expiry="hours=100",
        )
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer)
        res = self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {}},
        )
        self.assertEqual(res.status_code, 204, res.content)

        req = GrantRequest.objects.including_expired().get(pk=req.pk)
        self.assertEqual(req.status, RequestStatus.APPROVED)
        self.assertGreater(req.expires, now())
        self.assertTrue(req.is_active)
        # Mirror what clean_expired_models would delete; the approved request must not be in it.
        reapable = (
            GrantRequest.objects.including_expired()
            .exclude(expiring=False)
            .exclude(expiring=True, expires__gt=now())
        )
        self.assertNotIn(req, list(reapable))

    def _pending_request(self, **binding_kwargs):
        """A pending request against an app, with a reviewer who can act on it."""
        reviewer = create_test_user()
        self._grant_perms(reviewer)
        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule = RequestRule.objects.create(name=generate_id())
        rule_binding = RequestRuleBinding.objects.create(rule=rule, target=app, **binding_kwargs)
        PolicyBinding.objects.create(target=rule, user=reviewer, order=0)
        requester = create_test_user()
        return reviewer, requester, app, rule_binding

    def _approve(self, reviewer, req):
        self.client.force_login(reviewer)
        res = self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {}},
        )
        self.assertEqual(res.status_code, 204, res.content)

    def test_fulfill_non_expiring_grant(self):
        """A request resolved as non-expiring, against a binding that still allows it,
        grants access that does not expire and is never reaped"""
        reviewer, requester, app, _ = self._pending_request(granted_non_expiring=True)
        req = GrantRequest.objects.create(
            created_by=requester,
            expiring=True,
            expires=now() + timedelta(hours=1),
            requested_non_expiring=True,
        )
        GrantRequestTarget.objects.create(request=req, target=app)

        self._approve(reviewer, req)

        binding = PolicyBinding.objects.get(user=requester, target=app)
        self.assertFalse(binding.expiring)
        self.assertIsNone(binding.expires)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.APPROVED)
        self.assertFalse(req.expiring)
        self.assertIsNone(req.expires)
        self.assertTrue(req.is_active)
        reapable = (
            GrantRequest.objects.including_expired()
            .exclude(expiring=False)
            .exclude(expiring=True, expires__gt=now())
        )
        self.assertNotIn(req, list(reapable))
        event = Event.objects.get(
            action=EventAction.ACCESS_REQUEST_APPROVED,
            context__model__pk=req.pk.hex,
        )
        self.assertTrue(event.context["grant_non_expiring"])
        self.assertIsNone(event.context["grant_expires"])

    def test_fulfill_non_expiring_rechecks_binding(self):
        """A binding switched back to a maximum while the request was pending wins over
        what was resolved when the request was created"""
        reviewer, requester, app, rule_binding = self._pending_request(granted_non_expiring=True)
        req = GrantRequest.objects.create(
            created_by=requester,
            requested_expiry="hours=5",
            requested_non_expiring=True,
        )
        GrantRequestTarget.objects.create(request=req, target=app)
        rule_binding.granted_non_expiring = False
        rule_binding.expiry_granted_max = "minutes=10"
        rule_binding.save()

        before = now()
        self._approve(reviewer, req)

        binding = PolicyBinding.objects.get(user=requester, target=app)
        self.assertTrue(binding.expiring)
        self.assertGreater(binding.expires, before + timedelta(minutes=9))
        self.assertLess(binding.expires, before + timedelta(minutes=11))
        req.refresh_from_db()
        self.assertTrue(req.expiring)
        event = Event.objects.get(
            action=EventAction.ACCESS_REQUEST_APPROVED,
            context__model__pk=req.pk.hex,
        )
        self.assertFalse(event.context["grant_non_expiring"])

    def test_fulfill_non_expiring_needs_every_binding(self):
        """One binding on the targets with a maximum is enough to make the grant expire"""
        reviewer, requester, app, _ = self._pending_request(granted_non_expiring=True)
        # Every rule on the target has to be satisfied before the request is approved, so
        # the reviewer needs to be able to approve for the second rule as well.
        other_rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(
            rule=other_rule,
            target=app,
            expiry_granted_max="minutes=30",
        )
        PolicyBinding.objects.create(target=other_rule, user=reviewer, order=0)
        req = GrantRequest.objects.create(created_by=requester, requested_non_expiring=True)
        GrantRequestTarget.objects.create(request=req, target=app)

        before = now()
        self._approve(reviewer, req)

        binding = PolicyBinding.objects.get(user=requester, target=app)
        self.assertTrue(binding.expiring)
        self.assertGreater(binding.expires, before + timedelta(minutes=29))
        self.assertLess(binding.expires, before + timedelta(minutes=31))

    def test_fulfill_clamps_to_current_binding_max(self):
        """A maximum lowered while the request was pending shortens the grant"""
        reviewer, requester, app, rule_binding = self._pending_request(expiry_granted_max="hours=5")
        req = GrantRequest.objects.create(created_by=requester, requested_expiry="hours=5")
        GrantRequestTarget.objects.create(request=req, target=app)
        rule_binding.expiry_granted_max = "minutes=10"
        rule_binding.save()

        before = now()
        self._approve(reviewer, req)

        binding = PolicyBinding.objects.get(user=requester, target=app)
        self.assertGreater(binding.expires, before + timedelta(minutes=9))
        self.assertLess(binding.expires, before + timedelta(minutes=11))

    def test_revoke_non_expiring_grant(self):
        """A grant that does not expire can still be revoked"""
        reviewer, requester, app, _ = self._pending_request(granted_non_expiring=True)
        req = GrantRequest.objects.create(created_by=requester, requested_non_expiring=True)
        GrantRequestTarget.objects.create(request=req, target=app)
        self._approve(reviewer, req)

        res = self.client.delete(
            reverse("authentik_api:grantrequest-revoke", kwargs={"pk": req.pk}),
        )
        self.assertEqual(res.status_code, 204, res.content)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.REVOKED)
        self.assertFalse(req.is_active)
        binding = PolicyBinding.objects.including_expired().get(user=requester, target=app)
        self.assertTrue(binding.is_expired)

    def test_fulfill_reviewer_of_single_rule_can_act(self):
        """A request spanning two rules: a reviewer eligible for only one of them can
        still record their approval (matching what pending_review lists), and the request
        is finalized only once every rule is independently satisfied."""
        reviewer_a = create_test_user()
        self._grant_perms(reviewer_a)
        reviewer_b = create_test_user()
        self._grant_perms(reviewer_b)

        app_a = Application.objects.create(name=generate_id(), slug=generate_id())
        app_b = Application.objects.create(name=generate_id(), slug=generate_id())
        rule_a = RequestRule.objects.create(name=generate_id())
        rule_b = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule_a, target=app_a)
        RequestRuleBinding.objects.create(rule=rule_b, target=app_b)
        PolicyBinding.objects.create(target=rule_a, user=reviewer_a, order=0)
        PolicyBinding.objects.create(target=rule_b, user=reviewer_b, order=0)

        requester = create_test_user()
        req = GrantRequest.objects.create(created_by=requester)
        GrantRequestTarget.objects.create(request=req, target=app_a)
        GrantRequestTarget.objects.create(request=req, target=app_b)

        # reviewer_a is eligible for rule_a only -> may act, but doesn't yet satisfy rule_b
        self.client.force_login(reviewer_a)
        res = self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {}},
        )
        self.assertEqual(res.status_code, 204, res.content)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.CREATED)

        # reviewer_b satisfies rule_b -> every rule now satisfied -> approved
        self.client.force_login(reviewer_b)
        res = self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {}},
        )
        self.assertEqual(res.status_code, 204, res.content)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.APPROVED)
        self.assertTrue(PolicyBinding.objects.filter(user=requester, target=app_a).exists())
        self.assertTrue(PolicyBinding.objects.filter(user=requester, target=app_b).exists())

    def test_revoke_active_grant(self):
        """A reviewer can revoke an approved (active) grant, expiring its PolicyBinding"""
        reviewer = create_test_user()
        self._grant_perms(reviewer)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule, user=reviewer, order=0)

        requester = create_test_user()
        req = GrantRequest.objects.create(created_by=requester)
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer)
        self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {}},
        )
        req.refresh_from_db()
        self.assertTrue(req.is_active)

        res = self.client.delete(
            reverse("authentik_api:grantrequest-revoke", kwargs={"pk": req.pk}),
        )
        self.assertEqual(res.status_code, 204, res.content)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.REVOKED)
        self.assertEqual(req.revoked_by, reviewer)
        self.assertFalse(req.is_active)

        binding = PolicyBinding.objects.including_expired().get(user=requester, target=app)
        self.assertTrue(binding.is_expired)
        event = Event.objects.get(
            action=EventAction.ACCESS_REQUEST_REVOKED,
            context__model__pk=req.pk.hex,
        )
        self.assertEqual(event.context["targets"][0]["model_name"], "application")
        self.assertEqual(event.context["targets"][0]["name"], app.name)

    def test_revoke_requires_reviewer_permission(self):
        """A user who isn't an eligible reviewer for the rule cannot revoke"""
        reviewer = create_test_user()
        self._grant_perms(reviewer)
        outsider = create_test_user()
        self._grant_perms(outsider)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule, user=reviewer, order=0)

        requester = create_test_user()
        req = GrantRequest.objects.create(created_by=requester)
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer)
        self.client.patch(
            reverse("authentik_api:grantrequest-fulfill", kwargs={"pk": req.pk}),
            data={"status": "approved", "data": {}},
        )

        self.client.force_login(outsider)
        res = self.client.delete(
            reverse("authentik_api:grantrequest-revoke", kwargs={"pk": req.pk}),
        )
        self.assertEqual(res.status_code, 400)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.APPROVED)

    def test_revoke_before_approval_is_noop(self):
        """Revoking a request that was never approved does nothing"""
        reviewer = create_test_user()
        self._grant_perms(reviewer)

        app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        rule = RequestRule.objects.create(name=generate_id())
        RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule, user=reviewer, order=0)

        req = GrantRequest.objects.create(created_by=create_test_user())
        GrantRequestTarget.objects.create(request=req, target=app)

        self.client.force_login(reviewer)
        res = self.client.delete(
            reverse("authentik_api:grantrequest-revoke", kwargs={"pk": req.pk}),
        )
        self.assertEqual(res.status_code, 204, res.content)
        req.refresh_from_db()
        self.assertEqual(req.status, RequestStatus.CREATED)


class GrantRequestCreateFlowSelectionTests(APITestCase):
    """`create()` should prefer a request flow shared by every rule that granted
    access to the requested pbms, falling back to the brand's default otherwise."""

    def _set_brand_flow(self, flow: Flow | None):
        brand, _ = Brand.objects.get_or_create(default=True, defaults={"domain": generate_id()})
        brand.flow_request = flow
        brand.save()
        return brand

    def _make_flow(self) -> Flow:
        return Flow.objects.create(
            name=generate_id(),
            slug=generate_id(),
            designation=FlowDesignation.STAGE_CONFIGURATION,
        )

    def test_create_uses_shared_rule_flow_over_brand(self):
        """When the (single) granting rule has its own request_flow, prefer it."""
        requester = create_test_user()
        self.client.force_login(requester)

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule_flow = self._make_flow()
        rule = RequestRule.objects.create(name=generate_id(), request_flow=rule_flow)
        rule_binding = RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule_binding, user=requester, order=0)

        brand_flow = self._make_flow()
        self._set_brand_flow(brand_flow)

        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app.pk)]},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIn(rule_flow.slug, res.json()["link"])
        self.assertNotIn(brand_flow.slug, res.json()["link"])

    def test_create_falls_back_to_brand_when_rule_has_no_flow(self):
        """When the granting rule has no request_flow set, fall back to the brand's."""
        requester = create_test_user()
        self.client.force_login(requester)

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule = RequestRule.objects.create(name=generate_id())
        rule_binding = RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule_binding, user=requester, order=0)

        brand_flow = self._make_flow()
        self._set_brand_flow(brand_flow)

        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app.pk)]},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIn(brand_flow.slug, res.json()["link"])

    def test_create_falls_back_to_brand_when_rules_disagree(self):
        """Two pbms granted by two rules with different request_flows must not agree
        on a shared flow, so the brand's is used instead."""
        requester = create_test_user()
        self.client.force_login(requester)

        app_a = Application.objects.create(name=generate_id(), slug=generate_id())
        rule_a_flow = self._make_flow()
        rule_a = RequestRule.objects.create(name=generate_id(), request_flow=rule_a_flow)
        rule_a_binding = RequestRuleBinding.objects.create(rule=rule_a, target=app_a)
        PolicyBinding.objects.create(target=rule_a_binding, user=requester, order=0)

        app_b = Application.objects.create(name=generate_id(), slug=generate_id())
        rule_b_flow = self._make_flow()
        rule_b = RequestRule.objects.create(name=generate_id(), request_flow=rule_b_flow)
        rule_b_binding = RequestRuleBinding.objects.create(rule=rule_b, target=app_b)
        PolicyBinding.objects.create(target=rule_b_binding, user=requester, order=0)

        brand_flow = self._make_flow()
        self._set_brand_flow(brand_flow)

        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app_a.pk), str(app_b.pk)]},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIn(brand_flow.slug, res.json()["link"])

    def test_create_uses_shared_flow_across_multiple_pbms(self):
        """Two pbms granted by rules that DO share the same request_flow should use it."""
        requester = create_test_user()
        self.client.force_login(requester)

        shared_flow = self._make_flow()

        app_a = Application.objects.create(name=generate_id(), slug=generate_id())
        rule_a = RequestRule.objects.create(name=generate_id(), request_flow=shared_flow)
        rule_a_binding = RequestRuleBinding.objects.create(rule=rule_a, target=app_a)
        PolicyBinding.objects.create(target=rule_a_binding, user=requester, order=0)

        app_b = Application.objects.create(name=generate_id(), slug=generate_id())
        rule_b = RequestRule.objects.create(name=generate_id(), request_flow=shared_flow)
        rule_b_binding = RequestRuleBinding.objects.create(rule=rule_b, target=app_b)
        PolicyBinding.objects.create(target=rule_b_binding, user=requester, order=0)

        brand_flow = self._make_flow()
        self._set_brand_flow(brand_flow)

        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app_a.pk), str(app_b.pk)]},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self.assertIn(shared_flow.slug, res.json()["link"])

    def test_create_404_when_no_flow_available(self):
        """No rule flow and no brand flow -> 404, not a crash."""
        requester = create_test_user()
        self.client.force_login(requester)

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule = RequestRule.objects.create(name=generate_id())
        rule_binding = RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule_binding, user=requester, order=0)

        self._set_brand_flow(None)

        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app.pk)]},
        )
        self.assertEqual(res.status_code, 404)


class GrantRequestCreateExpiryResolutionTests(APITestCase):
    """`create()` should resolve the pending/max expiry from the granting
    RequestRuleBinding(s), taking the strictest value when several apply."""

    def _set_brand_flow(self, flow: Flow | None):
        brand, _ = Brand.objects.get_or_create(default=True, defaults={"domain": generate_id()})
        brand.flow_request = flow
        brand.save()
        return brand

    def _make_flow(self) -> Flow:
        return Flow.objects.create(
            name=generate_id(),
            slug=generate_id(),
            designation=FlowDesignation.STAGE_CONFIGURATION,
        )

    def _run_flow(self, flow: Flow):
        """Follow through to the flow executor, exactly as the frontend does when it
        opens the `link` returned by `create()`, so the in-memory final stage runs."""
        return self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        )

    def test_create_resolves_pending_and_max_expiry_from_binding(self):
        """The created GrantRequest's pending expiry, and its resolved grant expiry
        (absent any override), come from the granting RequestRuleBinding rather than
        a fixed value."""
        requester = create_test_user()
        self.client.force_login(requester)

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule = RequestRule.objects.create(name=generate_id())
        rule_binding = RequestRuleBinding.objects.create(
            rule=rule,
            target=app,
            expiry_pending="minutes=15",
            expiry_granted_max="minutes=20",
        )
        PolicyBinding.objects.create(target=rule_binding, user=requester, order=0)
        flow = self._make_flow()
        self._set_brand_flow(flow)

        before = now()
        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app.pk)]},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self._run_flow(flow)

        req = GrantRequest.objects.get(targets=app)
        self.assertEqual(
            timedelta_from_string(req.requested_expiry), timedelta_from_string("minutes=20")
        )
        self.assertGreater(req.expires, before + timedelta(minutes=14))
        self.assertLess(req.expires, before + timedelta(minutes=16))

    def test_create_takes_strictest_expiry_across_multiple_bindings(self):
        """When two rules grant access to the two requested pbms with different
        expiry configs, the stricter (shorter) value wins for both pending and max."""
        requester = create_test_user()
        self.client.force_login(requester)

        app_a = Application.objects.create(name=generate_id(), slug=generate_id())
        rule_a = RequestRule.objects.create(name=generate_id())
        binding_a = RequestRuleBinding.objects.create(
            rule=rule_a, target=app_a, expiry_pending="hours=2", expiry_granted_max="hours=2"
        )
        PolicyBinding.objects.create(target=binding_a, user=requester, order=0)

        app_b = Application.objects.create(name=generate_id(), slug=generate_id())
        rule_b = RequestRule.objects.create(name=generate_id())
        binding_b = RequestRuleBinding.objects.create(
            rule=rule_b,
            target=app_b,
            expiry_pending="minutes=10",
            expiry_granted_max="minutes=5",
        )
        PolicyBinding.objects.create(target=binding_b, user=requester, order=0)

        flow = self._make_flow()
        self._set_brand_flow(flow)

        before = now()
        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app_a.pk), str(app_b.pk)]},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self._run_flow(flow)

        req = GrantRequest.objects.filter(targets=app_a).filter(targets=app_b).get()
        self.assertEqual(
            timedelta_from_string(req.requested_expiry), timedelta_from_string("minutes=5")
        )
        self.assertGreater(req.expires, before + timedelta(minutes=9))
        self.assertLess(req.expires, before + timedelta(minutes=11))

    def test_create_accepts_expiry_override_within_max(self):
        """A requester-supplied `expiry` override shorter than the binding's max is
        honored, resolved once the flow's final stage runs."""
        requester = create_test_user()
        self.client.force_login(requester)

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule = RequestRule.objects.create(name=generate_id())
        rule_binding = RequestRuleBinding.objects.create(
            rule=rule, target=app, expiry_granted_max="hours=1"
        )
        PolicyBinding.objects.create(target=rule_binding, user=requester, order=0)
        flow = self._make_flow()
        self._set_brand_flow(flow)

        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app.pk)], "expiry": "minutes=5"},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self._run_flow(flow)

        req = GrantRequest.objects.get(targets=app)
        self.assertEqual(
            timedelta_from_string(req.requested_expiry), timedelta_from_string("minutes=5")
        )

    def test_create_clamps_expiry_override_to_max(self):
        """A requester-supplied `expiry` override longer than the binding's max is
        clamped down, enforced by GrantRequestFinalStageView once the flow completes."""
        requester = create_test_user()
        self.client.force_login(requester)

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule = RequestRule.objects.create(name=generate_id())
        rule_binding = RequestRuleBinding.objects.create(
            rule=rule, target=app, expiry_granted_max="minutes=10"
        )
        PolicyBinding.objects.create(target=rule_binding, user=requester, order=0)
        flow = self._make_flow()
        self._set_brand_flow(flow)

        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app.pk)], "expiry": "hours=5"},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self._run_flow(flow)

        req = GrantRequest.objects.get(targets=app)
        self.assertEqual(
            timedelta_from_string(req.requested_expiry), timedelta_from_string("minutes=10")
        )

    def test_create_rejects_malformed_expiry_override(self):
        """An unparsable `expiry` override is rejected at request-creation time"""
        requester = create_test_user()
        self.client.force_login(requester)

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule = RequestRule.objects.create(name=generate_id())
        rule_binding = RequestRuleBinding.objects.create(rule=rule, target=app)
        PolicyBinding.objects.create(target=rule_binding, user=requester, order=0)
        self._set_brand_flow(self._make_flow())

        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app.pk)], "expiry": "not-a-duration"},
        )
        self.assertEqual(res.status_code, 400)

    def test_create_non_expiring_when_binding_allows(self):
        """A binding with granted_non_expiring resolves the request as non-expiring, keeping
        its maximum only as the fallback duration"""
        requester = create_test_user()
        self.client.force_login(requester)

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule = RequestRule.objects.create(name=generate_id())
        rule_binding = RequestRuleBinding.objects.create(
            rule=rule,
            target=app,
            expiry_pending="minutes=15",
            expiry_granted_max="minutes=20",
            granted_non_expiring=True,
        )
        PolicyBinding.objects.create(target=rule_binding, user=requester, order=0)
        flow = self._make_flow()
        self._set_brand_flow(flow)

        before = now()
        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app.pk)]},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self._run_flow(flow)

        req = GrantRequest.objects.get(targets=app)
        self.assertTrue(req.requested_non_expiring)
        self.assertEqual(
            timedelta_from_string(req.requested_expiry), timedelta_from_string("minutes=20")
        )
        # The pending window is unaffected and still lapses.
        self.assertTrue(req.expiring)
        self.assertGreater(req.expires, before + timedelta(minutes=14))
        self.assertLess(req.expires, before + timedelta(minutes=16))

    def test_create_non_expiring_requires_every_binding(self):
        """Across several granting bindings the request is only non-expiring if all of them
        allow it; otherwise the shortest maximum among the others applies"""
        requester = create_test_user()
        self.client.force_login(requester)

        app_a = Application.objects.create(name=generate_id(), slug=generate_id())
        binding_a = RequestRuleBinding.objects.create(
            rule=RequestRule.objects.create(name=generate_id()),
            target=app_a,
            expiry_granted_max="minutes=1",
            granted_non_expiring=True,
        )
        PolicyBinding.objects.create(target=binding_a, user=requester, order=0)

        app_b = Application.objects.create(name=generate_id(), slug=generate_id())
        binding_b = RequestRuleBinding.objects.create(
            rule=RequestRule.objects.create(name=generate_id()),
            target=app_b,
            expiry_granted_max="minutes=45",
        )
        PolicyBinding.objects.create(target=binding_b, user=requester, order=0)

        flow = self._make_flow()
        self._set_brand_flow(flow)

        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app_a.pk), str(app_b.pk)]},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self._run_flow(flow)

        req = GrantRequest.objects.filter(targets=app_a).filter(targets=app_b).get()
        self.assertFalse(req.requested_non_expiring)
        self.assertEqual(
            timedelta_from_string(req.requested_expiry), timedelta_from_string("minutes=45")
        )

    def test_create_non_expiring_binding_accepts_finite_override(self):
        """A requester may still ask for a finite duration against a non-expiring binding,
        which is taken as-is since that binding sets no maximum"""
        requester = create_test_user()
        self.client.force_login(requester)

        app = Application.objects.create(name=generate_id(), slug=generate_id())
        rule = RequestRule.objects.create(name=generate_id())
        rule_binding = RequestRuleBinding.objects.create(
            rule=rule, target=app, expiry_granted_max="hours=1", granted_non_expiring=True
        )
        PolicyBinding.objects.create(target=rule_binding, user=requester, order=0)
        flow = self._make_flow()
        self._set_brand_flow(flow)

        res = self.client.post(
            reverse("authentik_api:grantrequest-list"),
            data={"pbms": [str(app.pk)], "expiry": "days=30"},
        )
        self.assertEqual(res.status_code, 200, res.content)
        self._run_flow(flow)

        req = GrantRequest.objects.get(targets=app)
        self.assertFalse(req.requested_non_expiring)
        self.assertEqual(
            timedelta_from_string(req.requested_expiry), timedelta_from_string("days=30")
        )
