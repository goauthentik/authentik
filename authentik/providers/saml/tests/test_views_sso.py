"""Test SAML SSO views"""

from base64 import b64encode

from django.test import TestCase
from django.urls import reverse

from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Application, Group
from authentik.core.tests.utils import (
    RequestFactory,
    create_test_admin_user,
    create_test_cert,
    create_test_flow,
)
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.policies.models import PolicyBinding, PolicyEngineMode
from authentik.providers.saml.models import SAMLPropertyMapping, SAMLProvider, SAMLSession
from authentik.sources.saml.models import SAMLBindingTypes, SAMLSource
from authentik.sources.saml.processors.request import RequestProcessor


class TestSAMLSSOViews(TestCase):
    """Test SAML SSO views"""

    @apply_blueprint("system/providers-saml.yaml")
    def setUp(self):
        self.request_factory = RequestFactory()
        self.cert = create_test_cert()
        self.flow = create_test_flow()
        self.provider: SAMLProvider = SAMLProvider.objects.create(
            name=generate_id(),
            authorization_flow=self.flow,
            acs_url="http://testserver/source/saml/provider/acs/",
            signing_kp=self.cert,
            verification_kp=self.cert,
        )
        self.provider.property_mappings.set(SAMLPropertyMapping.objects.all())
        self.app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
            provider=self.provider,
        )
        self.source = SAMLSource.objects.create(
            slug="provider",
            issuer_override="authentik",
            pre_authentication_flow=create_test_flow(),
            signing_kp=self.cert,
            verification_kp=self.cert,
            signed_assertion=True,
            binding_type=SAMLBindingTypes.POST,
        )
        self.user = create_test_admin_user()
        self.client.force_login(self.user)
        # Deny the authorization flow to the user with a negated group binding
        group = Group.objects.create(name=generate_id())
        group.users.add(self.user)
        self.flow.policy_engine_mode = PolicyEngineMode.MODE_ALL
        self.flow.save()
        PolicyBinding.objects.create(target=self.flow, group=group, negate=True, order=0)

    def test_redirect_binding_flow_denied(self):
        """A denied authorization flow shows the access denied page, not a 404"""
        params = RequestProcessor(
            self.source, self.request_factory.get("/"), "test_state"
        ).build_auth_n_detached()
        response = self.client.get(
            reverse(
                "authentik_providers_saml:sso-redirect",
                kwargs={"application_slug": self.app.slug},
            ),
            params,
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "policies/denied.html")
        self.assertFalse(response.context["policy_result"].passing)
        self.assertNotIn(SESSION_KEY_PLAN, self.client.session)
        self.assertFalse(SAMLSession.objects.filter(provider=self.provider).exists())

    def test_post_binding_flow_denied(self):
        """A denied authorization flow shows the access denied page, not a 404"""
        request = RequestProcessor(
            self.source, self.request_factory.get("/"), "test_state"
        ).build_auth_n()
        response = self.client.post(
            reverse(
                "authentik_providers_saml:sso-post",
                kwargs={"application_slug": self.app.slug},
            ),
            {
                "SAMLRequest": b64encode(request.encode()).decode(),
                "RelayState": "test_state",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "policies/denied.html")
        self.assertFalse(response.context["policy_result"].passing)
        self.assertNotIn(SESSION_KEY_PLAN, self.client.session)
        self.assertFalse(SAMLSession.objects.filter(provider=self.provider).exists())

    def test_idp_initiated_flow_denied(self):
        """A denied authorization flow shows the access denied page, not a 404"""
        response = self.client.get(
            reverse(
                "authentik_providers_saml:sso-init",
                kwargs={"application_slug": self.app.slug},
            ),
        )
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "policies/denied.html")
        self.assertFalse(response.context["policy_result"].passing)
        self.assertNotIn(SESSION_KEY_PLAN, self.client.session)
        self.assertFalse(SAMLSession.objects.filter(provider=self.provider).exists())

    def test_redirect_binding_flow_allowed(self):
        """The negated group binding doesn't deny users outside the group"""
        self.user.groups.clear()
        params = RequestProcessor(
            self.source, self.request_factory.get("/"), "test_state"
        ).build_auth_n_detached()
        response = self.client.get(
            reverse(
                "authentik_providers_saml:sso-redirect",
                kwargs={"application_slug": self.app.slug},
            ),
            params,
        )
        self.assertEqual(response.status_code, 302)
        self.assertNotIn("policies/denied.html", [t.name for t in response.templates])
