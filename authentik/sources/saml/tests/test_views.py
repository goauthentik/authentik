"""SAML Source tests"""

from base64 import b64encode
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlparse

from django.test import RequestFactory
from django.urls import reverse
from freezegun import freeze_time

from authentik.core.tests.utils import create_test_flow, create_test_user
from authentik.flows.challenge import PLAN_CONTEXT_URL
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, PLAN_CONTEXT_REDIRECT, FlowPlan
from authentik.flows.stage import PLAN_CONTEXT_PENDING_USER_IDENTIFIER
from authentik.flows.tests import FlowTestCase
from authentik.lib.generators import generate_id
from authentik.lib.tests.utils import load_fixture
from authentik.providers.saml.utils.encoding import decode_base64_and_inflate
from authentik.sources.saml.models import SAMLBindingTypes, SAMLLoginHintMode, SAMLSource


@patch(
    "authentik.sources.saml.processors.response.reverse",
    MagicMock(return_value="https://127.0.0.1:9443/source/saml/google/acs/"),
)
class TestViews(FlowTestCase):
    """Test SAML Views"""

    def setUp(self):
        self.factory = RequestFactory()
        self.source = SAMLSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            issuer_override="https://accounts.google.com/o/saml2?idpid=",
            allow_idp_initiated=True,
            pre_authentication_flow=create_test_flow(),
        )

    @freeze_time("2022-10-14T14:15:00")
    def test_enroll(self):
        """Enroll"""
        flow = create_test_flow()
        self.source.enrollment_flow = flow
        self.source.save()

        response = self.client.post(
            reverse(
                "authentik_sources_saml:acs",
                kwargs={
                    "source_slug": self.source.slug,
                },
            ),
            data={
                "SAMLResponse": b64encode(
                    load_fixture("fixtures/response_success.xml").encode()
                ).decode()
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response, reverse("authentik_core:if-flow", kwargs={"flow_slug": flow.slug})
        )
        plan: FlowPlan = self.get_flow_plan()
        self.assertIsNotNone(plan)

    @freeze_time("2022-10-14T15:00:00")
    def test_expired_assertion(self):
        """An expired assertion should return a 400, not an unhandled error"""
        response = self.client.post(
            reverse(
                "authentik_sources_saml:acs",
                kwargs={
                    "source_slug": self.source.slug,
                },
            ),
            data={
                "SAMLResponse": b64encode(
                    load_fixture("fixtures/response_success.xml").encode()
                ).decode()
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"The SAML assertion is not valid yet or has expired.", response.content)

    def test_error_status_generic_message(self):
        """An unsuccessful IdP status shows the user a generic message, not the IdP's details"""
        response = self.client.post(
            reverse(
                "authentik_sources_saml:acs",
                kwargs={
                    "source_slug": self.source.slug,
                },
            ),
            data={
                "SAMLResponse": b64encode(
                    load_fixture("fixtures/response_error_with_detail.xml").encode()
                ).decode()
            },
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn(
            b"The identity provider did not complete the authentication request.",
            response.content,
        )
        self.assertNotIn(b"User account is disabled", response.content)
        self.assertNotIn(b"Authentication failed", response.content)

    @freeze_time("2022-10-14T14:15:00")
    def test_enroll_redirect(self):
        """Enroll when attempting to access a provider"""
        initial_redirect = f"http://{generate_id()}"

        old_plan = FlowPlan(generate_id())
        old_plan.context[PLAN_CONTEXT_REDIRECT] = initial_redirect
        self.set_flow_plan(old_plan)

        flow = create_test_flow()
        self.source.enrollment_flow = flow
        self.source.save()

        response = self.client.post(
            reverse(
                "authentik_sources_saml:acs",
                kwargs={
                    "source_slug": self.source.slug,
                },
            ),
            data={
                "SAMLResponse": b64encode(
                    load_fixture("fixtures/response_success.xml").encode()
                ).decode()
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertRedirects(
            response, reverse("authentik_core:if-flow", kwargs={"flow_slug": flow.slug})
        )
        plan: FlowPlan = self.get_flow_plan()
        self.assertIsNotNone(plan)
        self.assertEqual(plan.context.get(PLAN_CONTEXT_REDIRECT), initial_redirect)


class TestInitiateLoginHint(FlowTestCase):
    """Test the login hint sent by the SAML Initiate view"""

    def setUp(self):
        self.source = SAMLSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            sso_url="https://idp.example.com/sso?tenant=abc",
            binding_type=SAMLBindingTypes.REDIRECT,
            login_hint_mode=SAMLLoginHintMode.QUERY_PARAMETER,
            pre_authentication_flow=create_test_flow(),
        )
        self.url = reverse("authentik_sources_saml:login", kwargs={"source_slug": self.source.slug})

    def set_plan(self, **context):
        plan = FlowPlan(flow_pk=generate_id())
        plan.context.update(context)
        self.set_flow_plan(plan)

    def redirect_query(self) -> dict[str, list[str]]:
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 302)
        return parse_qs(urlparse(response["Location"]).query)

    def test_query_parameter_identifier(self):
        """Test that the pending identifier is preferred over the pending user"""
        self.set_plan(
            **{
                PLAN_CONTEXT_PENDING_USER_IDENTIFIER: "user@example.com",
                PLAN_CONTEXT_PENDING_USER: create_test_user(),
            }
        )
        query = self.redirect_query()
        self.assertEqual(query["login_hint"], ["user@example.com"])
        self.assertEqual(query["tenant"], ["abc"])
        self.assertIn("SAMLRequest", query)

    def test_query_parameter_pending_user(self):
        """Test that the pending user's email is used when no identifier is set"""
        user = create_test_user()
        self.set_plan(**{PLAN_CONTEXT_PENDING_USER: user})
        self.assertEqual(self.redirect_query()["login_hint"], [user.email])

    def test_no_plan(self):
        """Test that no login hint is sent outside a flow"""
        self.assertNotIn("login_hint", self.redirect_query())

    def test_none(self):
        """Test that no login hint is sent when the mode is none"""
        self.source.login_hint_mode = SAMLLoginHintMode.NONE
        self.source.save()
        self.set_plan(**{PLAN_CONTEXT_PENDING_USER_IDENTIFIER: "user@example.com"})
        self.assertNotIn("login_hint", self.redirect_query())

    def test_subject(self):
        """Test that subject mode puts the hint in the AuthnRequest, not the URL"""
        self.source.login_hint_mode = SAMLLoginHintMode.SUBJECT
        self.source.save()
        self.set_plan(**{PLAN_CONTEXT_PENDING_USER_IDENTIFIER: "user@example.com"})
        query = self.redirect_query()
        self.assertNotIn("login_hint", query)
        self.assertIn(
            "user@example.com",
            decode_base64_and_inflate(query["SAMLRequest"][0]),
        )

    def test_post_binding(self):
        """Test that POST binding sends the login hint on the form action URL"""
        self.source.binding_type = SAMLBindingTypes.POST_AUTO
        self.source.save()
        self.set_plan(**{PLAN_CONTEXT_PENDING_USER_IDENTIFIER: "user@example.com"})
        self.client.get(self.url)
        plan = self.get_flow_plan()
        query = parse_qs(urlparse(plan.context[PLAN_CONTEXT_URL]).query)
        self.assertEqual(query["login_hint"], ["user@example.com"])
        self.assertEqual(query["tenant"], ["abc"])

    def test_post_binding_none_keeps_url(self):
        """Test that POST binding keeps the SSO URL unchanged without a login hint"""
        self.source.binding_type = SAMLBindingTypes.POST_AUTO
        self.source.login_hint_mode = SAMLLoginHintMode.NONE
        self.source.save()
        self.client.get(self.url)
        plan = self.get_flow_plan()
        self.assertEqual(plan.context[PLAN_CONTEXT_URL], self.source.sso_url)
