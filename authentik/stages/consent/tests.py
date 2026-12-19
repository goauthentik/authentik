"""consent tests"""

from datetime import timedelta
from unittest.mock import patch

from django.http import HttpResponse
from django.urls import reverse
from freezegun import freeze_time

from authentik.core.models import Application
from authentik.core.tasks import clean_expired_models
from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.flows.challenge import PermissionDict
from authentik.flows.markers import StageMarker
from authentik.flows.models import FlowDesignation, FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_APPLICATION, PLAN_CONTEXT_PENDING_USER, FlowPlan
from authentik.flows.tests import APIFlowTestCase
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.stages.consent.models import ConsentMode, ConsentStage, UserConsent
from authentik.stages.consent.stage import (
    PLAN_CONTEXT_CONSENT_HEADER,
    PLAN_CONTEXT_CONSENT_PERMISSIONS,
    PLAN_CONTEXT_CONSENT_TOKEN,
    ConfirmationStageView,
    ConsentStageView,
)


class TestConsentStage(APIFlowTestCase):
    """Consent tests"""

    def setUp(self):
        super().setUp()
        self.user = create_test_admin_user()
        self.application = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )

    def test_mismatched_token(self):
        """Test incorrect token"""
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = ConsentStage.objects.create(name=generate_id(), mode=ConsentMode.ALWAYS_REQUIRE)
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=2)

        plan = FlowPlan(flow_pk=flow.pk.hex, bindings=[binding], markers=[StageMarker()])
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(response.status_code, 200)

        session = self.client.session
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {
                "token": generate_id(),
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageResponse(
            response,
            flow,
            component="ak-stage-consent",
            response_errors={
                "token": [{"string": "Invalid consent token, re-showing prompt", "code": "invalid"}]
            },
        )
        self.assertFalse(UserConsent.objects.filter(user=self.user).exists())

    def test_token_used_once(self):
        """Test that a used token can't confirm the next consent prompt"""
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        first = ConsentStage.objects.create(name=generate_id(), mode=ConsentMode.ALWAYS_REQUIRE)
        second = ConsentStage.objects.create(name=generate_id(), mode=ConsentMode.ALWAYS_REQUIRE)
        bindings = [
            FlowStageBinding.objects.create(target=flow, stage=first, order=1),
            FlowStageBinding.objects.create(target=flow, stage=second, order=2),
        ]

        plan = FlowPlan(flow_pk=flow.pk.hex, bindings=bindings, markers=[StageMarker()] * 2)
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        challenge = self.assertStageResponse(self.client.get(url), component="ak-stage-consent")
        self.client.post(url, {"token": challenge["token"]})

        response = self.client.post(url, {"token": challenge["token"]})
        self.assertStageResponse(response, flow, component="ak-stage-consent")
        self.assertNotEqual(
            self.client.session[SESSION_KEY_PLAN].context[PLAN_CONTEXT_CONSENT_TOKEN],
            challenge["token"],
        )

    def test_always_required(self):
        """Test always required consent"""
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = ConsentStage.objects.create(name=generate_id(), mode=ConsentMode.ALWAYS_REQUIRE)
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=2)

        plan = FlowPlan(flow_pk=flow.pk.hex, bindings=[binding], markers=[StageMarker()])
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {
                "token": self.get_flow_plan().context[PLAN_CONTEXT_CONSENT_TOKEN],
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertFalse(UserConsent.objects.filter(user=self.user).exists())

    def test_permanent(self):
        """Test permanent consent from user"""
        self.client.force_login(self.user)
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = ConsentStage.objects.create(name=generate_id(), mode=ConsentMode.PERMANENT)
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=2)

        plan = FlowPlan(
            flow_pk=flow.pk.hex,
            bindings=[binding],
            markers=[StageMarker()],
            context={
                PLAN_CONTEXT_APPLICATION: self.application,
            },
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(response.status_code, 200)

        session = self.client.session
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {
                "token": self.get_flow_plan().context[PLAN_CONTEXT_CONSENT_TOKEN],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertTrue(
            UserConsent.objects.filter(user=self.user, application=self.application).exists()
        )

    def test_permanent_pending_user(self):
        """Test permanent consent before login is saved for the pending user"""
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = ConsentStage.objects.create(name=generate_id(), mode=ConsentMode.PERMANENT)
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=2)

        plan = FlowPlan(
            flow_pk=flow.pk.hex,
            bindings=[binding],
            markers=[StageMarker()],
            context={
                PLAN_CONTEXT_APPLICATION: self.application,
                PLAN_CONTEXT_PENDING_USER: self.user,
            },
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {
                "token": self.get_flow_plan().context[PLAN_CONTEXT_CONSENT_TOKEN],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertTrue(
            UserConsent.objects.filter(user=self.user, application=self.application).exists()
        )

    def test_expire(self):
        """Test expiring consent from user"""
        self.client.force_login(self.user)
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = ConsentStage.objects.create(
            name=generate_id(), mode=ConsentMode.EXPIRING, consent_expire_in="seconds=1"
        )
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=2)

        plan = FlowPlan(
            flow_pk=flow.pk.hex,
            bindings=[binding],
            markers=[StageMarker()],
            context={PLAN_CONTEXT_APPLICATION: self.application},
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {},
        )
        self.assertEqual(response.status_code, 200)
        raw_res = self.assertStageResponse(
            response,
            flow,
            self.user,
            permissions=[],
            additional_permissions=[],
        )
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {
                "token": raw_res["token"],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertTrue(
            UserConsent.objects.filter(user=self.user, application=self.application).exists()
        )
        with freeze_time() as frozen_time:
            frozen_time.tick(timedelta(seconds=3))
            clean_expired_models.send()
            self.assertFalse(
                UserConsent.objects.filter(user=self.user, application=self.application).exists()
            )

    def test_expire_reconsent(self):
        """Test consenting again after consent expired but before it was cleaned up"""
        self.client.force_login(self.user)
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = ConsentStage.objects.create(
            name=generate_id(), mode=ConsentMode.EXPIRING, consent_expire_in="seconds=1"
        )
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=2)
        permissions = [PermissionDict(id="foo", name="foo-desc")]

        def consent():
            plan = FlowPlan(
                flow_pk=flow.pk.hex,
                bindings=[binding],
                markers=[StageMarker()],
                context={
                    PLAN_CONTEXT_APPLICATION: self.application,
                    PLAN_CONTEXT_CONSENT_PERMISSIONS: permissions,
                },
            )
            session = self.client.session
            session[SESSION_KEY_PLAN] = plan
            session.save()
            response = self.client.get(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            )
            raw_res = self.assertStageResponse(
                response,
                flow,
                self.user,
                permissions=[{"id": "foo", "name": "foo-desc"}],
                additional_permissions=[],
            )
            response = self.client.post(
                reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                {"token": raw_res["token"]},
            )
            self.assertEqual(response.status_code, 200)
            self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

        consent()
        with freeze_time() as frozen_time:
            frozen_time.tick(timedelta(seconds=3))
            # The expired consent is hidden from the default manager, but still exists
            # as `clean_expired_models` hasn't run yet
            self.assertFalse(
                UserConsent.objects.filter(user=self.user, application=self.application).exists()
            )
            consent()
            self.assertEqual(
                UserConsent.objects.including_expired()
                .filter(user=self.user, application=self.application)
                .count(),
                1,
            )
            self.assertTrue(
                UserConsent.objects.filter(
                    user=self.user, application=self.application, permissions="foo"
                ).exists()
            )

    def test_permanent_more_perms(self):
        """Test permanent consent from user"""
        self.client.force_login(self.user)
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = ConsentStage.objects.create(name=generate_id(), mode=ConsentMode.PERMANENT)
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=2)

        plan = FlowPlan(
            flow_pk=flow.pk.hex,
            bindings=[binding],
            markers=[StageMarker()],
            context={
                PLAN_CONTEXT_APPLICATION: self.application,
                PLAN_CONTEXT_CONSENT_PERMISSIONS: [PermissionDict(id="foo", name="foo-desc")],
                PLAN_CONTEXT_CONSENT_HEADER: "test header",
            },
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        # First, consent with a single permission
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {},
        )
        self.assertEqual(response.status_code, 200)
        raw_res = self.assertStageResponse(
            response,
            flow,
            self.user,
            permissions=[
                {"id": "foo", "name": "foo-desc"},
            ],
            additional_permissions=[],
        )
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {
                "token": raw_res["token"],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertTrue(
            UserConsent.objects.filter(
                user=self.user, application=self.application, permissions="foo"
            ).exists()
        )

        # Request again with more perms
        plan = FlowPlan(
            flow_pk=flow.pk.hex,
            bindings=[binding],
            markers=[StageMarker()],
            context={
                PLAN_CONTEXT_APPLICATION: self.application,
                PLAN_CONTEXT_CONSENT_PERMISSIONS: [
                    PermissionDict(id="foo", name="foo-desc"),
                    PermissionDict(id="bar", name="bar-desc"),
                ],
            },
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {},
        )
        self.assertEqual(response.status_code, 200)
        raw_res = self.assertStageResponse(
            response,
            flow,
            self.user,
            permissions=[
                {"id": "foo", "name": "foo-desc"},
            ],
            additional_permissions=[
                {"id": "bar", "name": "bar-desc"},
            ],
        )
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {
                "token": raw_res["token"],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertTrue(
            UserConsent.objects.filter(
                user=self.user, application=self.application, permissions="foo bar"
            ).exists()
        )

    def test_permanent_same(self):
        """Test permanent consent from user"""
        self.client.force_login(self.user)
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        stage = ConsentStage.objects.create(name=generate_id(), mode=ConsentMode.PERMANENT)
        binding = FlowStageBinding.objects.create(target=flow, stage=stage, order=2)

        plan = FlowPlan(
            flow_pk=flow.pk.hex,
            bindings=[binding],
            markers=[StageMarker()],
            context={
                PLAN_CONTEXT_APPLICATION: self.application,
            },
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        # First, consent with a single permission
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {},
        )
        self.assertEqual(response.status_code, 200)
        raw_res = self.assertStageResponse(
            response,
            flow,
            self.user,
            permissions=[],
            additional_permissions=[],
        )
        response = self.client.post(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {
                "token": raw_res["token"],
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))
        self.assertTrue(
            UserConsent.objects.filter(
                user=self.user, application=self.application, permissions=""
            ).exists()
        )

        # Request again with the same perms
        plan = FlowPlan(
            flow_pk=flow.pk.hex,
            bindings=[binding],
            markers=[StageMarker()],
            context={
                PLAN_CONTEXT_APPLICATION: self.application,
                PLAN_CONTEXT_CONSENT_PERMISSIONS: [],
            },
        )
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
            {},
        )
        self.assertEqual(response.status_code, 200)
        self.assertStageResponse(response, component="xak-flow-redirect")


class ConfirmView(ConfirmationStageView):
    """Confirmation stage that finishes the stage once confirmed"""

    skip_confirmation_key = "test_skip_confirmation"
    confirmation_text = "Confirm for %(username)s"

    def confirmed(self) -> HttpResponse:
        return self.executor.stage_ok()


class TestConfirmationStage(APIFlowTestCase):
    """Test ConfirmationStageView through the flow executor. The flow only moves past the
    stage when `confirmed()` ran."""

    def setUp(self):
        super().setUp()
        self.user = create_test_admin_user()
        self.flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        self.stage = ConsentStage.objects.create(name=generate_id())
        self.binding = FlowStageBinding.objects.create(target=self.flow, stage=self.stage, order=2)
        self.url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        # Run self.stage with ConfirmView, and any other consent stage as usual
        view = property(
            lambda stage: ConfirmView if stage.pk == self.stage.pk else ConsentStageView
        )
        patcher = patch.object(ConsentStage, "view", view)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client.force_login(self.user)

    def set_plan(self, bindings: list[FlowStageBinding], **context):
        plan = FlowPlan(
            flow_pk=self.flow.pk.hex, bindings=bindings, markers=[StageMarker()] * len(bindings)
        )
        plan.context.update(context)
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()

    def test_prompt(self):
        """Test that loading the stage shows the prompt instead of acting"""
        self.set_plan([self.binding])
        self.assertStageResponse(
            self.client.get(self.url),
            self.flow,
            component="ak-stage-consent",
            header_text=f"Confirm for {self.user.username}",
        )
        # A HEAD request doesn't confirm, so the stage still asks
        self.client.head(self.url)
        self.assertStageResponse(self.client.get(self.url), component="ak-stage-consent")

    def test_confirm(self):
        """Test that confirming with the prompt's token runs the stage"""
        self.set_plan([self.binding])
        challenge = self.assertStageResponse(self.client.get(self.url))
        response = self.client.post(self.url, {"token": challenge["token"]})
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_no_token(self):
        """Test that a POST without the token shows the prompt again"""
        self.set_plan([self.binding])
        response = self.client.post(self.url)
        self.assertStageResponse(response, self.flow, component="ak-stage-consent")

    def test_skip(self):
        """Test that the stage's skip key runs the stage without a prompt"""
        self.set_plan([self.binding], test_skip_confirmation=True)
        response = self.client.get(self.url)
        self.assertStageRedirects(response, reverse("authentik_core:root-redirect"))

    def test_earlier_consent_token(self):
        """Test that the token from an earlier Consent stage can't confirm this stage"""
        consent = ConsentStage.objects.create(name=generate_id(), mode=ConsentMode.ALWAYS_REQUIRE)
        consent_binding = FlowStageBinding.objects.create(target=self.flow, stage=consent, order=1)
        self.set_plan([consent_binding, self.binding])
        challenge = self.assertStageResponse(self.client.get(self.url))
        self.client.post(self.url, {"token": challenge["token"]})

        response = self.client.post(self.url, {"token": challenge["token"]})
        self.assertStageResponse(response, self.flow, component="ak-stage-consent")
