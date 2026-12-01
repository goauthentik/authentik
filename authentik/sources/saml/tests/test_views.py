"""SAML Source tests"""

from base64 import b64encode
from unittest.mock import MagicMock, patch

from defusedxml.lxml import fromstring
from django.test import RequestFactory, TestCase
from django.urls import reverse
from freezegun import freeze_time
from lxml.etree import tostring  # nosec

from authentik.common.saml.constants import NS_SAML_ASSERTION
from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.flows.planner import PLAN_CONTEXT_REDIRECT, FlowPlan
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.lib.tests.utils import load_fixture
from authentik.sources.saml.models import SAMLSource


@patch(
    "authentik.sources.saml.processors.response.reverse",
    MagicMock(return_value="https://127.0.0.1:9443/source/saml/google/acs/"),
)
class TestViews(TestCase):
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
        plan: FlowPlan = self.client.session.get(SESSION_KEY_PLAN)
        self.assertIsNotNone(plan)

    @freeze_time("2022-10-14T14:15:00")
    def test_no_assertion(self):
        """A response without an assertion returns a 400, not an unhandled error"""
        root = fromstring(load_fixture("fixtures/response_success.xml").encode())
        root.remove(root.find(f"{{{NS_SAML_ASSERTION}}}Assertion"))
        response = self.client.post(
            reverse(
                "authentik_sources_saml:acs",
                kwargs={
                    "source_slug": self.source.slug,
                },
            ),
            data={"SAMLResponse": b64encode(tostring(root)).decode()},
        )
        self.assertEqual(response.status_code, 400)

    def test_slo_without_url(self):
        """SLO without an IdP SLO URL logs out and redirects to authentik"""
        self.client.force_login(create_test_admin_user())
        response = self.client.get(
            reverse("authentik_sources_saml:slo", kwargs={"source_slug": self.source.slug})
        )
        self.assertRedirects(
            response, reverse("authentik_core:root-redirect"), fetch_redirect_response=False
        )
        self.assertNotIn("_auth_user_id", self.client.session)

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

        session = self.client.session
        old_plan = FlowPlan(generate_id())
        old_plan.context[PLAN_CONTEXT_REDIRECT] = initial_redirect
        session[SESSION_KEY_PLAN] = old_plan
        session.save()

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
        plan: FlowPlan = self.client.session.get(SESSION_KEY_PLAN)
        self.assertIsNotNone(plan)
        self.assertEqual(plan.context.get(PLAN_CONTEXT_REDIRECT), initial_redirect)
