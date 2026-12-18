"""Test OAuth2 End Session (RP-Initiated Logout) implementation"""

from unittest.mock import Mock, patch

from django.test import RequestFactory
from django.urls import reverse
from requests import Response

from authentik.core.models import Application, AuthenticatedSession, Session
from authentik.core.tests.utils import (
    create_test_admin_user,
    create_test_brand,
    create_test_cert,
    create_test_flow,
)
from authentik.crypto.models import CertificateKeyPair
from authentik.flows.models import FlowDesignation, FlowStageBinding, in_memory_stage
from authentik.flows.planner import FlowPlan
from authentik.flows.stage import SessionEndStage
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_id
from authentik.providers.iframe_logout import IframeLogoutStageView
from authentik.providers.oauth2.models import (
    OAuth2LogoutMethod,
    OAuth2Provider,
    OAuth2SessionLogin,
    RedirectURI,
    RedirectURIMatchingMode,
    RedirectURIType,
)
from authentik.providers.oauth2.tests.test_api import TEST_DSA_CERT, TEST_DSA_KEY
from authentik.providers.oauth2.tests.utils import OAuthTestCase
from authentik.providers.oauth2.views.end_session import EndSessionView
from authentik.stages.dummy.models import DummyStage
from authentik.stages.dummy.stage import DummyStageView
from authentik.stages.user_login.models import UserLoginStage
from authentik.stages.user_logout.models import UserLogoutStage
from authentik.stages.user_logout.stage import flow_pre_user_logout


class TestEndSessionView(OAuthTestCase):
    """Test EndSessionView validation"""

    def setUp(self) -> None:
        super().setUp()
        self.user = create_test_admin_user()
        self.invalidation_flow = create_test_flow(FlowDesignation.INVALIDATION)
        self.app = Application.objects.create(name=generate_id(), slug="test-app")
        self.provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            invalidation_flow=self.invalidation_flow,
            redirect_uris=[
                RedirectURI(
                    RedirectURIMatchingMode.STRICT,
                    "http://testserver/callback",
                    RedirectURIType.AUTHORIZATION,
                ),
                RedirectURI(
                    RedirectURIMatchingMode.STRICT,
                    "http://testserver/logout",
                    RedirectURIType.LOGOUT,
                ),
                RedirectURI(
                    RedirectURIMatchingMode.REGEX,
                    r"https://.*\.example\.com/logout",
                    RedirectURIType.LOGOUT,
                ),
            ],
        )
        self.app.provider = self.provider
        self.app.save()
        # Ensure brand has an invalidation flow
        self.brand = create_test_brand()
        self.brand.flow_invalidation = self.invalidation_flow
        self.brand.save()

    def _id_token_hint(self, host: str) -> str:
        """Issue a valid id_token_hint for the test provider under the given host."""
        return self.provider.encode(
            {
                "iss": f"http://{host}/application/o/{self.app.slug}/",
                "aud": self.provider.client_id,
                "sub": str(self.user.pk),
            }
        )

    def test_post_logout_redirect_uri_strict_match(self):
        """A validated logout redirect still works after opening an unrelated flow."""
        self.client.force_login(self.user)
        settings_flow = create_test_flow(FlowDesignation.STAGE_CONFIGURATION)
        FlowStageBinding.objects.create(
            target=settings_flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
        )
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": settings_flow.slug}),
        )
        self.assertEqual(response.json()["component"], "ak-stage-dummy")
        response = self.client.get(
            reverse(
                "authentik_providers_oauth2:end-session",
                kwargs={"application_slug": self.app.slug},
            ),
            {
                "post_logout_redirect_uri": "http://testserver/logout",
                "id_token_hint": self._id_token_hint(self.brand.domain),
            },
            HTTP_HOST=self.brand.domain,
        )
        # Should redirect to the invalidation flow
        self.assertEqual(response.status_code, 302)
        self.assertIn(self.invalidation_flow.slug, response.url)

    def test_post_logout_redirect_uri_strict_no_match(self):
        """Test strict URI not matching returns an error and does not start logout flow.

        Required by OIDC RP-Initiated Logout 1.0: on an unregistered
        post_logout_redirect_uri, the OP MUST NOT redirect and MUST NOT proceed with
        logout that targets the RP.
        """
        self.client.force_login(self.user)
        invalid_uri = "http://testserver/other"
        response = self.client.get(
            reverse(
                "authentik_providers_oauth2:end-session",
                kwargs={"application_slug": self.app.slug},
            ),
            {
                "post_logout_redirect_uri": invalid_uri,
                "id_token_hint": self._id_token_hint(self.brand.domain),
            },
            HTTP_HOST=self.brand.domain,
        )
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(invalid_uri, response.content.decode())

    def test_post_logout_redirect_uri_regex_match(self):
        """Test regex URI matching redirects to flow"""
        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "authentik_providers_oauth2:end-session",
                kwargs={"application_slug": self.app.slug},
            ),
            {
                "post_logout_redirect_uri": "https://app.example.com/logout",
                "id_token_hint": self._id_token_hint(self.brand.domain),
            },
            HTTP_HOST=self.brand.domain,
        )
        # Should redirect to the invalidation flow
        self.assertEqual(response.status_code, 302)
        self.assertIn(self.invalidation_flow.slug, response.url)

    def test_post_logout_redirect_uri_regex_no_match(self):
        """Test regex URI not matching returns an error and does not start logout flow."""
        self.client.force_login(self.user)
        invalid_uri = "https://malicious.com/logout"
        response = self.client.get(
            reverse(
                "authentik_providers_oauth2:end-session",
                kwargs={"application_slug": self.app.slug},
            ),
            {
                "post_logout_redirect_uri": invalid_uri,
                "id_token_hint": self._id_token_hint(self.brand.domain),
            },
            HTTP_HOST=self.brand.domain,
        )
        self.assertEqual(response.status_code, 400)
        self.assertNotIn(invalid_uri, response.content.decode())

    def test_state_parameter_appended_to_uri(self):
        """Test state parameter is appended to validated redirect URI"""
        factory = RequestFactory()
        request = factory.get(
            "/end-session/",
            {
                "post_logout_redirect_uri": "http://testserver/logout",
                "state": "test-state-123",
                "id_token_hint": self._id_token_hint("testserver"),
            },
        )
        request.user = self.user
        request.brand = self.brand

        view = EndSessionView()
        view.request = request
        view.kwargs = {"application_slug": self.app.slug}
        view.resolve_provider_application()
        view.validate()

        self.assertIn("state=test-state-123", view.post_logout_redirect_uri)

    def test_post_method(self):
        """Test POST requests work same as GET"""
        self.client.force_login(self.user)
        response = self.client.post(
            reverse(
                "authentik_providers_oauth2:end-session",
                kwargs={"application_slug": self.app.slug},
            ),
            {
                "post_logout_redirect_uri": "http://testserver/logout",
                "state": "xyz789",
                "id_token_hint": self._id_token_hint(self.brand.domain),
            },
            HTTP_HOST=self.brand.domain,
        )
        self.assertEqual(response.status_code, 302)

    def test_unauthenticated_logout_runs_invalidation_flow(self):
        """An unauthenticated logout request must run the provider's invalidation flow,
        instead of redirecting the user into the authentication flow to log in first."""
        authentication_flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        FlowStageBinding.objects.create(
            target=authentication_flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=0,
        )
        self.provider.authentication_flow = authentication_flow
        self.provider.save()

        # No force_login: the request is unauthenticated.
        response = self.client.get(
            reverse(
                "authentik_providers_oauth2:end-session",
                kwargs={"application_slug": self.app.slug},
            ),
            HTTP_HOST=self.brand.domain,
        )

        self.assertEqual(response.status_code, 302)
        self.assertIn(f"/if/flow/{self.invalidation_flow.slug}/", response.url)
        self.assertNotIn(authentication_flow.slug, response.url)

    def _brand_authentication_flow(self) -> None:
        """Give the brand a usable authentication flow."""
        authentication_flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        FlowStageBinding.objects.create(
            target=authentication_flow,
            stage=UserLoginStage.objects.create(name=generate_id()),
            order=0,
        )
        self.brand.flow_authentication = authentication_flow
        self.brand.save()

    def test_iframe_callback_preserves_plan(self):
        """Only the iframe callback should preserve an active iframe logout plan."""
        plan = FlowPlan(flow_pk=self.invalidation_flow.pk.hex)
        plan.append_stage(in_memory_stage(IframeLogoutStageView))
        session = self.client.session
        session[SESSION_KEY_PLAN] = plan
        session.save()
        endpoint = reverse(
            "authentik_providers_oauth2:end-session",
            kwargs={"application_slug": self.app.slug},
        )

        response = self.client.get(endpoint, headers={"Sec-Fetch-Dest": "iframe"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.content, b"")
        self.assertEqual(self.client.session[SESSION_KEY_PLAN], plan)

        response = self.client.get(endpoint, headers={"Sec-Fetch-Dest": "document"})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            self.client.session[SESSION_KEY_PLAN].bindings[0].stage.view, SessionEndStage
        )

    def test_consecutive_logouts(self):
        """A terminal plan from another app using the same flow must be replaced."""
        self.client.force_login(self.user)
        other_provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=self.provider.authorization_flow,
            invalidation_flow=self.invalidation_flow,
        )
        other_app = Application.objects.create(
            name=generate_id(), slug=generate_id(), provider=other_provider
        )
        executor = reverse(
            "authentik_api:flow-executor", kwargs={"flow_slug": self.invalidation_flow.slug}
        )
        for app in (self.app, other_app):
            response = self.client.get(
                reverse(
                    "authentik_providers_oauth2:end-session",
                    kwargs={"application_slug": app.slug},
                ),
            )
            self.assertEqual(response.status_code, 302)
            response = self.client.get(executor)
            self.assertEqual(response.json()["component"], "ak-stage-session-end")
            self.assertEqual(response.json()["application_name"], app.name)

    def test_frontchannel_iframe_callback_preserves_injected_stages(self):
        """Stages injected into the logout plan survive the iframe's end-session hit.

        Regression test: the hidden logout iframe navigates to end-session after
        UserLogoutStage has already logged the user out, so the request is anonymous.
        Planning another flow there replaces SESSION_KEY_PLAN. Stages injected by
        `flow_pre_user_logout` receivers exist only in memory, so they are lost.
        """
        self._brand_authentication_flow()
        logout_flow = create_test_flow(FlowDesignation.INVALIDATION)
        FlowStageBinding.objects.create(
            target=logout_flow,
            stage=UserLogoutStage.objects.create(name=generate_id()),
            order=0,
        )
        self.brand.flow_invalidation = logout_flow
        self.brand.save()

        self.provider.logout_method = OAuth2LogoutMethod.FRONTCHANNEL
        self.provider.logout_uri = "https://rp.example.com/logout"
        self.provider.invalidation_flow = logout_flow
        self.provider.save()

        # Mirror a provider signal injecting a front-channel logout stage after the iframe
        # stage, the way the SAML native logout and SAML source SLO stages do.
        def inject_stage(sender, executor, **_):
            executor.plan.append_stage(
                in_memory_stage(DummyStageView, name="injected", throw_error=False)
            )

        flow_pre_user_logout.connect(inject_stage, weak=False)
        self.addCleanup(flow_pre_user_logout.disconnect, inject_stage)

        self.client.force_login(self.user)
        session = Session.objects.filter(session_key=self.client.session.session_key).first()
        auth_session = AuthenticatedSession.objects.filter(session=session).first()
        # The RP is found via its login and not its tokens, which might have expired by now
        OAuth2SessionLogin.objects.create(
            provider=self.provider,
            session=auth_session,
            iss="http://testserver",
            sub=str(self.user.uid),
        )

        executor = reverse("authentik_api:flow-executor", kwargs={"flow_slug": logout_flow.slug})
        response = self.client.get(executor, follow=True)
        self.assertEqual(response.json()["component"], "ak-provider-iframe-logout")

        # The hidden logout iframe navigates back into authentik. The user is anonymous now.
        self.client.get(
            reverse(
                "authentik_providers_oauth2:end-session",
                kwargs={"application_slug": self.app.slug},
            ),
        )
        self.assertEqual(
            self.client.session[SESSION_KEY_PLAN].flow_pk,
            logout_flow.pk.hex,
            "end-session replaced the in-flight invalidation plan",
        )

        # The stage injected after the iframe logout stage must still run.
        self.client.post(
            executor,
            data={"component": "ak-provider-iframe-logout"},
            content_type="application/json",
        )
        response = self.client.get(executor)
        self.assertEqual(response.json()["component"], "ak-stage-dummy")

    @patch("authentik.providers.oauth2.tasks.get_http_session")
    def test_backchannel_logout_without_access_token(self, mock_get_session):
        """RP-initiated logout sends a single back-channel logout, without needing a token"""
        mock_session = Mock()
        mock_get_session.return_value = mock_session
        mock_response = Mock(spec=Response)
        mock_response.status_code = 200
        mock_response.raise_for_status.return_value = None
        mock_session.post.return_value = mock_response

        self._brand_authentication_flow()
        logout_flow = create_test_flow(FlowDesignation.INVALIDATION)
        FlowStageBinding.objects.create(
            target=logout_flow,
            stage=UserLogoutStage.objects.create(name=generate_id()),
            order=0,
        )
        self.provider.logout_method = OAuth2LogoutMethod.BACKCHANNEL
        self.provider.logout_uri = "https://rp.example.com/backchannel_logout"
        self.provider.invalidation_flow = logout_flow
        self.provider.save()

        self.client.force_login(self.user)
        session = Session.objects.filter(session_key=self.client.session.session_key).first()
        auth_session = AuthenticatedSession.objects.filter(session=session).first()
        OAuth2SessionLogin.objects.create(
            provider=self.provider,
            session=auth_session,
            iss="http://testserver",
            sub=str(self.user.uid),
        )

        self.client.get(
            reverse(
                "authentik_providers_oauth2:end-session",
                kwargs={"application_slug": self.app.slug},
            ),
        )
        mock_session.post.assert_called_once()
        self.assertEqual(mock_session.post.call_args[0][0], self.provider.logout_uri)
        self.assertFalse(OAuth2SessionLogin.objects.filter(provider=self.provider).exists())

        # UserLogoutStage deletes the session, which must not notify the RP a second time
        executor = reverse("authentik_api:flow-executor", kwargs={"flow_slug": logout_flow.slug})
        self.client.get(executor, follow=True)
        self.assertFalse(AuthenticatedSession.objects.filter(pk=auth_session.pk).exists())
        mock_session.post.assert_called_once()

    def test_id_token_hint_does_not_load_private_key(self):
        """Test id_token_hint verification does not load the provider's signing private key"""
        self.provider.signing_key = create_test_cert()
        self.provider.save()
        hint = self._id_token_hint(self.brand.domain)

        self.client.force_login(self.user)
        with patch("authentik.crypto.models._load_private_key", side_effect=AssertionError):
            response = self.client.get(
                reverse(
                    "authentik_providers_oauth2:end-session",
                    kwargs={"application_slug": self.app.slug},
                ),
                {
                    "post_logout_redirect_uri": "http://testserver/logout",
                    "id_token_hint": hint,
                },
                HTTP_HOST=self.brand.domain,
            )
        self.assertEqual(response.status_code, 302)

    def test_id_token_hint_secondary_signing_key(self):
        """Test id_token_hint signed by the previous key verifies via secondary_signing_key"""
        old_key = create_test_cert()
        new_key = create_test_cert()
        self.provider.signing_key = old_key
        self.provider.save()
        hint = self._id_token_hint(self.brand.domain)

        self.provider.signing_key = new_key
        self.provider.secondary_signing_key = old_key
        self.provider.save()

        self.client.force_login(self.user)
        with patch("authentik.crypto.models._load_private_key", side_effect=AssertionError):
            response = self.client.get(
                reverse(
                    "authentik_providers_oauth2:end-session",
                    kwargs={"application_slug": self.app.slug},
                ),
                {
                    "post_logout_redirect_uri": "http://testserver/logout",
                    "id_token_hint": hint,
                },
                HTTP_HOST=self.brand.domain,
            )
        self.assertEqual(response.status_code, 302)

    def test_id_token_hint_bad_keys(self):
        """Test an unsupported secondary key doesn't break primary logout, and a bad primary
        key returns 400 rather than 500"""
        primary_key = create_test_cert()
        dsa_key = CertificateKeyPair.objects.create(
            name=generate_id(),
            certificate_data=TEST_DSA_CERT,
            key_data=TEST_DSA_KEY,
        )
        self.provider.signing_key = primary_key
        self.provider.secondary_signing_key = dsa_key
        self.provider.save()
        hint = self._id_token_hint(self.brand.domain)

        self.client.force_login(self.user)
        response = self.client.get(
            reverse(
                "authentik_providers_oauth2:end-session",
                kwargs={"application_slug": self.app.slug},
            ),
            {
                "post_logout_redirect_uri": "http://testserver/logout",
                "id_token_hint": hint,
            },
            HTTP_HOST=self.brand.domain,
        )
        self.assertEqual(response.status_code, 302)

        # Unsupported primary key should fail cleanly with 400, not 500
        self.provider.signing_key = dsa_key
        self.provider.secondary_signing_key = None
        self.provider.save()
        response = self.client.get(
            reverse(
                "authentik_providers_oauth2:end-session",
                kwargs={"application_slug": self.app.slug},
            ),
            {
                "post_logout_redirect_uri": "http://testserver/logout",
                "id_token_hint": hint,
            },
            HTTP_HOST=self.brand.domain,
        )
        self.assertEqual(response.status_code, 400)


class TestEndSessionAPI(OAuthTestCase):
    """Test End Session API functionality"""

    def setUp(self) -> None:
        super().setUp()
        self.user = create_test_admin_user()
        self.client.force_login(self.user)

    def test_post_logout_redirect_uris_create(self):
        """Test creating provider with post_logout redirect_uris"""
        response = self.client.post(
            reverse("authentik_api:oauth2provider-list"),
            data={
                "name": generate_id(),
                "authorization_flow": create_test_flow().pk,
                "invalidation_flow": create_test_flow().pk,
                "redirect_uris": [
                    {
                        "matching_mode": "strict",
                        "url": "http://testserver/callback",
                        "redirect_uri_type": "authorization",
                    },
                    {
                        "matching_mode": "strict",
                        "url": "http://testserver/logout",
                        "redirect_uri_type": "logout",
                    },
                    {
                        "matching_mode": "regex",
                        "url": "https://.*\\.example\\.com/logout",
                        "redirect_uri_type": "logout",
                    },
                ],
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        provider_data = response.json()
        post_logout_uris = [
            u for u in provider_data["redirect_uris"] if u["redirect_uri_type"] == "logout"
        ]
        self.assertEqual(len(post_logout_uris), 2)

    def test_post_logout_redirect_uris_invalid_regex(self):
        """Test that invalid regex patterns are rejected"""
        response = self.client.post(
            reverse("authentik_api:oauth2provider-list"),
            data={
                "name": generate_id(),
                "authorization_flow": create_test_flow().pk,
                "invalidation_flow": create_test_flow().pk,
                "redirect_uris": [
                    {
                        "matching_mode": "strict",
                        "url": "http://testserver/callback",
                        "redirect_uri_type": "authorization",
                    },
                    {
                        "matching_mode": "regex",
                        "url": "**invalid**",
                        "redirect_uri_type": "logout",
                    },
                ],
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("redirect_uris", response.json())

    def test_post_logout_redirect_uris_update(self):
        """Test updating redirect_uris with logout type"""
        # First create a provider
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[
                RedirectURI(
                    RedirectURIMatchingMode.STRICT,
                    "http://testserver/callback",
                    RedirectURIType.AUTHORIZATION,
                ),
            ],
        )

        # Update with post_logout redirect URIs
        response = self.client.patch(
            reverse("authentik_api:oauth2provider-detail", kwargs={"pk": provider.pk}),
            data={
                "redirect_uris": [
                    {
                        "matching_mode": "strict",
                        "url": "http://testserver/callback",
                        "redirect_uri_type": "authorization",
                    },
                    {
                        "matching_mode": "strict",
                        "url": "http://testserver/logout",
                        "redirect_uri_type": "logout",
                    },
                ],
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

        # Verify the update
        provider.refresh_from_db()
        self.assertEqual(len(provider.post_logout_redirect_uris), 1)
        self.assertEqual(provider.post_logout_redirect_uris[0].url, "http://testserver/logout")
