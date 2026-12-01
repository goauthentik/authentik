"""SAML SSO view tests"""

from django.test import TestCase
from django.urls import reverse

from authentik.core.models import Application
from authentik.core.tests.utils import create_test_admin_user
from authentik.lib.generators import generate_id
from authentik.providers.saml.models import SAMLProvider


class TestSAMLSSOViews(TestCase):
    """SAML SSO view tests"""

    def test_no_authorization_flow(self):
        """A provider without an authorization flow returns a clean error"""
        provider = SAMLProvider.objects.create(
            name=generate_id(),
            acs_url="https://sp.example/acs",
            authorization_flow=None,
        )
        app = Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        self.client.force_login(create_test_admin_user())
        response = self.client.get(
            reverse("authentik_providers_saml:sso-init", kwargs={"application_slug": app.slug})
        )
        self.assertEqual(response.status_code, 400)
