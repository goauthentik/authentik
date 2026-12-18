"""Test authorize view"""

from datetime import timedelta
from http import HTTPStatus
from unittest.mock import MagicMock, patch
from urllib.parse import parse_qs, urlencode, urlparse

from django.test import Client, RequestFactory
from django.urls import reverse
from django.utils import translation
from django.utils.timezone import now
from freezegun import freeze_time

from authentik.blueprints.tests import apply_blueprint
from authentik.common.oauth.constants import (
    SCOPE_BOUND_KEY,
    SCOPE_OFFLINE_ACCESS,
    SCOPE_OPENID,
    TOKEN_TYPE,
)
from authentik.core.models import Application
from authentik.core.tests.utils import create_test_admin_user, create_test_brand, create_test_flow
from authentik.events.models import Event, EventAction
from authentik.flows.models import Flow, FlowAuthenticationRequirement, FlowStageBinding
from authentik.flows.stage import PLAN_CONTEXT_PENDING_USER_IDENTIFIER
from authentik.flows.views.executor import SESSION_KEY_PLAN, SESSION_KEY_POST
from authentik.lib.generators import generate_id
from authentik.lib.utils.time import timedelta_from_string
from authentik.providers.oauth2.errors import AuthorizeError, ClientIdError, RedirectUriError
from authentik.providers.oauth2.models import (
    AccessToken,
    AuthorizationCode,
    GrantType,
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    ResponseMode,
    ResponseTypes,
    ScopeMapping,
)
from authentik.providers.oauth2.tests.utils import OAuthTestCase
from authentik.providers.oauth2.views.authorize import OAuthAuthorizationParams
from authentik.stages.dummy.models import DummyStage
from authentik.stages.password.stage import PLAN_CONTEXT_METHOD

# Every way a client can force a login. The last one is the workaround clients used
# while prompt=login on its own was broken (#18507).
FORCED_LOGIN_PARAMS = [
    {"prompt": "login"},
    {"max_age": "0"},
    {"prompt": "login", "max_age": "0"},
    {"prompt": "login", "max_age": "30"},
]


class TestAuthorize(OAuthTestCase):
    """Test authorize view"""

    def setUp(self) -> None:
        super().setUp()
        self.factory = RequestFactory()

    def test_disallowed_grant_type(self):
        """Test with disallowed grant type"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            grant_types=[],
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/Foo")],
        )
        with self.assertRaises(AuthorizeError) as cm:
            request = self.factory.get(
                "/",
                data={
                    "response_type": "code",
                    "client_id": "test",
                    "redirect_uri": "http://local.invalid/Foo",
                },
            )
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.error, "invalid_request")

    def test_error_custom_scheme(self):
        """Test error is returned to a redirect URI with a private-use scheme"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            grant_types=[],
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "app.invalid:/callback")],
        )
        request = self.factory.get(
            "/",
            data={
                "response_type": "code",
                "client_id": "test",
                "redirect_uri": "app.invalid:/callback",
            },
        )
        with self.assertRaises(AuthorizeError) as cm:
            OAuthAuthorizationParams.from_request(request)
        response = cm.exception.get_response(request)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("app.invalid:/callback?error=invalid_request&"))

    def test_error_response_routing_and_encoding(self):
        """Errors honor response modes and preserve callback parameters and opaque state."""
        redirect_uri = (
            "https://app.example/cb?tenant=one&tag=a&tag=b&empty=&flag&x=a%20b&sig=AbC%2f%3d"
        )
        state = "value &=# +%&iss=https://other.example/"
        description = "Rejected: A & B = C # + % /"
        callback_params = {
            "tenant": ["one"],
            "tag": ["a", "b"],
            "empty": [""],
            "flag": [""],
            "x": ["a b"],
            "sig": ["AbC/="],
        }
        error_params = {
            "error": ["invalid_request"],
            "error_description": [description],
            "state": [state],
        }
        for grant_type, response_mode, expected_mode in [
            (GrantType.AUTHORIZATION_CODE, None, ResponseMode.QUERY),
            (GrantType.AUTHORIZATION_CODE, ResponseMode.QUERY, ResponseMode.QUERY),
            (GrantType.AUTHORIZATION_CODE, ResponseMode.FRAGMENT, ResponseMode.FRAGMENT),
            (GrantType.IMPLICIT, None, ResponseMode.FRAGMENT),
            (GrantType.HYBRID, None, ResponseMode.FRAGMENT),
        ]:
            with self.subTest(grant_type=grant_type, response_mode=response_mode):
                error = AuthorizeError(
                    redirect_uri,
                    "invalid_request",
                    grant_type,
                    state,
                    response_mode=response_mode,
                    description=description,
                )
                response = error.get_response(self.factory.get("/"))
                self.assertEqual(response.status_code, 302)
                uri = urlparse(response.url)
                self.assertEqual(
                    (uri.scheme, uri.netloc, uri.path), ("https", "app.example", "/cb")
                )
                if expected_mode == ResponseMode.FRAGMENT:
                    self.assertEqual(uri.query, urlparse(redirect_uri).query)
                    self.assertEqual(parse_qs(uri.fragment), error_params)
                else:
                    self.assertEqual(uri.fragment, "")
                    self.assertTrue(uri.query.startswith(f"{urlparse(redirect_uri).query}&"))
                    self.assertEqual(
                        parse_qs(uri.query, keep_blank_values=True),
                        callback_params | error_params,
                    )
                response_params = (
                    uri.fragment if expected_mode == ResponseMode.FRAGMENT else uri.query
                )
                self.assertIn("error_description=Rejected%3A%20A%20%26%20B", response_params)
                self.assertIn("state=value%20%26%3D%23%20%2B%25%26iss%3D", response_params)

    def test_error_without_state(self):
        """An absent state is omitted from query and fragment errors, an empty one is echoed."""
        for state in [None, ""]:
            for response_mode in [ResponseMode.QUERY, ResponseMode.FRAGMENT]:
                with self.subTest(state=state, response_mode=response_mode):
                    error = AuthorizeError(
                        "https://app.example/cb",
                        "invalid_request",
                        GrantType.AUTHORIZATION_CODE,
                        state,
                        response_mode=response_mode,
                    )
                    uri = urlparse(error.get_response(self.factory.get("/")).url)
                    params = parse_qs(
                        uri.query if response_mode == ResponseMode.QUERY else uri.fragment,
                        keep_blank_values=True,
                    )
                    self.assertEqual(params["error"], ["invalid_request"])
                    if state is None:
                        self.assertNotIn("state", params)
                    else:
                        self.assertEqual(params["state"], [""])

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_key_binding_errors_form_post(self):
        """All key-binding validation errors use the requested form_post response mode."""
        redirect_uri = "https://app.example/cb?tenant=one"
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, redirect_uri)],
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(scope_name__in=[SCOPE_OPENID, SCOPE_BOUND_KEY])
        )
        state = "value &=# +%&iss=https://other.example/"
        for scope, dpop_jkt, description in [
            (
                f"{SCOPE_OPENID} {SCOPE_BOUND_KEY}",
                "",
                "dpop_jkt is required when bound_key scope is requested",
            ),
            (
                SCOPE_OPENID,
                "n4bQgYhMfWWaL-qgxVrQFaO_TxsrC4Is0V1sFbDwCgg",
                "dpop_jkt is set when bound_key scope is not requested",
            ),
            (
                f"{SCOPE_OPENID} {SCOPE_BOUND_KEY}",
                "too-short",
                "dpop_jkt must be a base64url-encoded SHA-256 JWK thumbprint",
            ),
        ]:
            with self.subTest(scope=scope, dpop_jkt=dpop_jkt):
                response = self.client.get(
                    reverse("authentik_providers_oauth2:authorize"),
                    data={
                        "client_id": provider.client_id,
                        "redirect_uri": redirect_uri,
                        "response_type": "code",
                        "response_mode": ResponseMode.FORM_POST,
                        "state": state,
                        "scope": scope,
                        "dpop_jkt": dpop_jkt,
                    },
                )
                self.assertEqual(response.status_code, 200)
                self.assertTemplateUsed(response, "if/oauth_form_post.html")
                self.assertEqual(response.context_data["redirect_uri"], redirect_uri)
                self.assertEqual(
                    response.context_data["attrs"],
                    {"error": "invalid_request", "error_description": description, "state": state},
                )

    def test_invalid_grant_type(self):
        """Test with invalid grant type"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/Foo")],
        )
        with self.assertRaises(AuthorizeError) as cm:
            request = self.factory.get(
                "/",
                data={
                    "response_type": "invalid",
                    "client_id": "test",
                    "redirect_uri": "http://local.invalid/Foo",
                },
            )
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.error, "unsupported_response_type")

    def test_invalid_client_id(self):
        """Test invalid client ID"""
        with self.assertRaises(ClientIdError):
            request = self.factory.get("/", data={"response_type": "code", "client_id": "invalid"})
            OAuthAuthorizationParams.from_request(request)

    def test_request(self):
        """test request param"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/Foo")],
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        with self.assertRaises(AuthorizeError) as cm:
            request = self.factory.get(
                "/",
                data={
                    "response_type": "code",
                    "client_id": "test",
                    "redirect_uri": "http://local.invalid/Foo",
                    "request": "foo",
                },
            )
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.error, "request_not_supported")

    def test_invalid_redirect_uri_missing(self):
        """test missing redirect URI"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
        )
        with self.assertRaises(RedirectUriError) as cm:
            request = self.factory.get("/", data={"response_type": "code", "client_id": "test"})
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.cause, "redirect_uri_missing")

    def test_invalid_redirect_uri(self):
        """test invalid redirect URI"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
        )
        with self.assertRaises(RedirectUriError) as cm:
            request = self.factory.get(
                "/",
                data={
                    "response_type": "code",
                    "client_id": "test",
                    "redirect_uri": "http://localhost",
                },
            )
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.cause, "redirect_uri_no_match")

    def test_blocked_redirect_uri(self):
        """test missing/invalid redirect URI"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "data:localhost")],
        )
        with self.assertRaises(RedirectUriError) as cm:
            request = self.factory.get(
                "/",
                data={
                    "response_type": "code",
                    "client_id": "test",
                    "redirect_uri": "data:localhost",
                },
            )
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.cause, "redirect_uri_forbidden_scheme")

    def test_invalid_redirect_uri_regex(self):
        """test missing/invalid redirect URI"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.REGEX, "http://local.invalid?")],
        )
        with self.assertRaises(RedirectUriError) as cm:
            request = self.factory.get(
                "/",
                data={
                    "response_type": "code",
                    "client_id": "test",
                    "redirect_uri": "http://localhost",
                },
            )
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.cause, "redirect_uri_no_match")

    def test_redirect_uri_invalid_regex(self):
        """test missing/invalid redirect URI (invalid regex)"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.REGEX, "+")],
        )
        with self.assertRaises(RedirectUriError) as cm:
            request = self.factory.get(
                "/",
                data={
                    "response_type": "code",
                    "client_id": "test",
                    "redirect_uri": "http://localhost",
                },
            )
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.cause, "redirect_uri_no_match")

    def test_redirect_uri_regex(self):
        """test valid redirect URI (regex)"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.REGEX, ".+")],
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        request = self.factory.get(
            "/",
            data={
                "response_type": "code",
                "client_id": "test",
                "redirect_uri": "http://foo.bar.baz",
            },
        )
        OAuthAuthorizationParams.from_request(request)

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_response_type(self):
        """test response_type"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.AUTHORIZATION_CODE],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/Foo")],
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-email",
                    "goauthentik.io/providers/oauth2/scope-profile",
                ]
            )
        )
        request = self.factory.get(
            "/",
            data={
                "response_type": "code",
                "client_id": "test",
                "redirect_uri": "http://local.invalid/Foo",
            },
        )
        self.assertEqual(
            OAuthAuthorizationParams.from_request(request).grant_type,
            GrantType.AUTHORIZATION_CODE,
        )
        self.assertEqual(
            OAuthAuthorizationParams.from_request(request).redirect_uri,
            "http://local.invalid/Foo",
        )
        provider.grant_types = [GrantType.IMPLICIT]
        provider.save()
        request = self.factory.get(
            "/",
            data={
                "response_type": "id_token",
                "client_id": "test",
                "redirect_uri": "http://local.invalid/Foo",
                "scope": "openid",
                "state": "foo",
                "nonce": generate_id(),
            },
        )
        self.assertEqual(
            OAuthAuthorizationParams.from_request(request).grant_type,
            GrantType.IMPLICIT,
        )
        # Implicit without openid scope
        with self.assertRaises(AuthorizeError) as cm:
            request = self.factory.get(
                "/",
                data={
                    "response_type": "id_token",
                    "client_id": "test",
                    "redirect_uri": "http://local.invalid/Foo",
                    "state": "foo",
                },
            )
            self.assertEqual(
                OAuthAuthorizationParams.from_request(request).grant_type,
                GrantType.IMPLICIT,
            )
        provider.grant_types = [GrantType.HYBRID]
        provider.save()
        request = self.factory.get(
            "/",
            data={
                "response_type": "code token",
                "client_id": "test",
                "redirect_uri": "http://local.invalid/Foo",
                "scope": "openid",
                "state": "foo",
            },
        )
        self.assertEqual(
            OAuthAuthorizationParams.from_request(request).grant_type, GrantType.HYBRID
        )
        with self.assertRaises(AuthorizeError) as cm:
            request = self.factory.get(
                "/",
                data={
                    "response_type": "invalid",
                    "client_id": "test",
                    "redirect_uri": "http://local.invalid/Foo",
                },
            )
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.error, "unsupported_response_type")

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_response_type_order(self):
        """test that the order of response_type values does not matter"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.IMPLICIT, GrantType.HYBRID],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/Foo")],
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                ]
            )
        )
        for requested, expected_type, expected_grant in [
            ("token id_token", ResponseTypes.ID_TOKEN_TOKEN, GrantType.IMPLICIT),
            ("token code", ResponseTypes.CODE_TOKEN, GrantType.HYBRID),
            ("id_token code", ResponseTypes.CODE_ID_TOKEN, GrantType.HYBRID),
            ("token id_token code", ResponseTypes.CODE_ID_TOKEN_TOKEN, GrantType.HYBRID),
            ("id_token code token", ResponseTypes.CODE_ID_TOKEN_TOKEN, GrantType.HYBRID),
        ]:
            request = self.factory.get(
                "/",
                data={
                    "response_type": requested,
                    "client_id": "test",
                    "redirect_uri": "http://local.invalid/Foo",
                    "scope": "openid",
                    "state": "foo",
                    "nonce": generate_id(),
                },
            )
            params = OAuthAuthorizationParams.from_request(request)
            self.assertEqual(params.grant_type, expected_grant)
            self.assertEqual(params.response_type, expected_type)
        with self.assertRaises(AuthorizeError) as cm:
            request = self.factory.get(
                "/",
                data={
                    "response_type": "token token",
                    "client_id": "test",
                    "redirect_uri": "http://local.invalid/Foo",
                    "scope": "openid",
                    "nonce": generate_id(),
                },
            )
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.error, "unsupported_response_type")

    def test_full_code(self):
        """Test full authorization"""
        flow = create_test_flow()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "foo://localhost")],
            access_code_validity="seconds=100",
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        Application.objects.create(name="app", slug="app", provider=provider)
        state = generate_id()
        user = create_test_admin_user()
        self.client.force_login(user)
        # Step 1, initiate params and get redirect to flow
        response = self.client.get(
            reverse("authentik_providers_oauth2:authorize"),
            data={
                "response_type": "code",
                "client_id": "test",
                "state": state,
                "redirect_uri": "foo://localhost",
            },
        )
        code: AuthorizationCode = AuthorizationCode.objects.filter(user=user).first()
        self.assertEqual(
            response.url,
            f"foo://localhost?code={code.code}&state={state}",
        )
        self.assertAlmostEqual(
            code.expires.timestamp() - now().timestamp(),
            timedelta_from_string(provider.access_code_validity).total_seconds(),
            delta=5,
        )

    def _create_reauth_provider(self) -> str:
        """Create a provider with a custom authentication flow, return the flow's slug"""
        auth_flow = create_test_flow()
        FlowStageBinding.objects.create(
            target=auth_flow, stage=DummyStage.objects.create(name=generate_id()), order=10
        )
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            authentication_flow=auth_flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "foo://localhost")],
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        return auth_flow.slug

    def test_authorize_post_redirects_to_get(self):
        """A form POST is answered with a 303 to the equivalent GET, without a CSRF check"""
        url = reverse("authentik_providers_oauth2:authorize")
        data = {
            "client_id": "test",
            "redirect_uri": "foo://localhost",
            "response_type": "code",
            "state": "post-state",
        }
        response = Client(enforce_csrf_checks=True).post(
            url,
            urlencode(data),
            content_type="application/x-www-form-urlencoded",
            HTTP_ORIGIN="https://client.example",
        )
        self.assertEqual(response.status_code, HTTPStatus.SEE_OTHER)
        location = urlparse(response.url)
        self.assertEqual(location.path, url)
        self.assertEqual(parse_qs(location.query), {key: [value] for key, value in data.items()})

    def test_authorize_post_body_overrides_query(self):
        """Body parameters take precedence over query parameters, which are kept"""
        url = reverse("authentik_providers_oauth2:authorize")
        response = Client(enforce_csrf_checks=True).post(
            f"{url}?state=query-state&ui_locales=de",
            urlencode(
                {
                    "client_id": "test",
                    "redirect_uri": "foo://localhost",
                    "response_type": "code",
                    "state": "body-state",
                }
            ),
            content_type="application/x-www-form-urlencoded",
            HTTP_ORIGIN="https://client.example",
        )
        self.assertEqual(response.status_code, HTTPStatus.SEE_OTHER)
        query = parse_qs(urlparse(response.url).query)
        self.assertEqual(query["state"], ["body-state"])
        self.assertEqual(query["ui_locales"], ["de"])

    def test_authorize_post_login_roundtrip(self):
        """A POST from an unauthenticated user keeps its parameters across login"""
        authentication_flow = create_test_flow()
        FlowStageBinding.objects.create(
            target=authentication_flow,
            stage=DummyStage.objects.create(name=generate_id()),
            order=10,
        )
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            authentication_flow=authentication_flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "foo://localhost")],
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        client = Client(enforce_csrf_checks=True)
        response = client.post(
            reverse("authentik_providers_oauth2:authorize"),
            urlencode(
                {
                    "client_id": "test",
                    "redirect_uri": "foo://localhost",
                    "response_type": "code",
                    "state": "post-state",
                }
            ),
            content_type="application/x-www-form-urlencoded",
            HTTP_ORIGIN="https://client.example",
        )
        response = client.get(response.url)
        self.assertIn(authentication_flow.slug, response.url)
        next_url = parse_qs(urlparse(response.url).query)["next"][0]
        self.assertEqual(parse_qs(urlparse(next_url).query)["state"], ["post-state"])
        self.assertNotIn(SESSION_KEY_POST, client.session)
        user = create_test_admin_user()
        client.force_login(user)
        response = client.get(next_url)
        code = AuthorizationCode.objects.get(user=user)
        self.assertEqual(response.url, f"foo://localhost?code={code.code}&state=post-state")

    def _max_age_request(self, max_age: str):
        return self._reauth_request(max_age=max_age)

    def _reauth_request(self, **params):
        return self.client.get(
            reverse("authentik_providers_oauth2:authorize"),
            data={
                "response_type": "code",
                "client_id": "test",
                "redirect_uri": "foo://localhost",
                **params,
            },
        )

    def test_reauth_logged_out(self):
        """A forced-login request starting logged out only needs one login."""
        auth_flow_slug = self._create_reauth_provider()
        user = create_test_admin_user()
        # A second redirect would reach the authentication flow as an authenticated user,
        # which a flow that requires an unauthenticated user answers with a 404.
        for requirement in [
            FlowAuthenticationRequirement.NONE,
            FlowAuthenticationRequirement.REQUIRE_UNAUTHENTICATED,
        ]:
            Flow.objects.filter(slug=auth_flow_slug).update(authentication=requirement)
            for params in FORCED_LOGIN_PARAMS:
                with self.subTest(requirement=requirement, params=params):
                    self.client.logout()
                    response = self._reauth_request(**params)
                    self.assertIn(auth_flow_slug, response.url)
                    self.client.force_login(user)
                    response = self._reauth_request(**params)
                    self.assertRegex(response.url, r"^foo://localhost\?code=")

    def test_reauth_repeated_requests(self):
        """Every forced-login transaction requires a new login and fresh auth_time."""
        auth_flow_slug = self._create_reauth_provider()
        user = create_test_admin_user()
        for params in FORCED_LOGIN_PARAMS:
            with self.subTest(params=params), freeze_time(now()) as clock:
                self.client.logout()
                self.client.force_login(user)
                previous_auth_time = now()
                for _ in range(2):
                    clock.tick(timedelta(minutes=1))
                    # Retrying the request cannot substitute for authenticating.
                    for _ in range(2):
                        self.assertIn(auth_flow_slug, self._reauth_request(**params).url)
                    self.client.force_login(user)
                    response = self._reauth_request(**params)
                    self.assertRegex(response.url, r"^foo://localhost\?code=")
                    code = AuthorizationCode.objects.get(
                        code=parse_qs(urlparse(response.url).query)["code"][0]
                    )
                    self.assertEqual(code.auth_time, now())
                    self.assertGreater(code.auth_time, previous_auth_time)
                    previous_auth_time = code.auth_time

    def test_reauth_switch_user(self):
        """Signing in as a different user completes the forced login."""
        auth_flow_slug = self._create_reauth_provider()
        for params in FORCED_LOGIN_PARAMS:
            with self.subTest(params=params):
                first, second = create_test_admin_user(), create_test_admin_user()
                self.client.logout()
                self.client.force_login(first)
                self.assertIn(auth_flow_slug, self._reauth_request(**params).url)
                # The pending login must survive the session rotation on login.
                self.client.force_login(second)
                response = self._reauth_request(**params)
                self.assertRegex(response.url, r"^foo://localhost\?code=")
                code = AuthorizationCode.objects.get(
                    code=parse_qs(urlparse(response.url).query)["code"][0]
                )
                self.assertEqual(code.user, second)

    def test_reauth_different_request(self):
        """A pending login for one transaction cannot satisfy a different transaction."""
        auth_flow_slug = self._create_reauth_provider()
        user = create_test_admin_user()
        self.client.force_login(user)
        self.assertIn(auth_flow_slug, self._reauth_request(prompt="login", state="first").url)
        self.client.force_login(user)
        # Before the first callback returns, a different transaction starts.
        self.assertIn(auth_flow_slug, self._reauth_request(prompt="login", state="second").url)
        self.client.force_login(user)
        self.assertRegex(
            self._reauth_request(prompt="login", state="second").url, r"^foo://localhost\?code="
        )

    def test_reauth_silent_request_mid_login(self):
        """A silent authorization does not consume a pending forced login."""
        auth_flow_slug = self._create_reauth_provider()
        user = create_test_admin_user()
        self.client.force_login(user)
        self.assertIn(auth_flow_slug, self._reauth_request(prompt="login", state="first").url)
        # Another tab silently authorizes while the first request waits for a login.
        silent = self._reauth_request(prompt="none", state="other")
        self.assertRegex(silent.url, r"^foo://localhost\?code=")
        self.client.force_login(user)
        self.assertRegex(
            self._reauth_request(prompt="login", state="first").url, r"^foo://localhost\?code="
        )

    def test_reauth_second_request_mid_login(self):
        """Starting another authorization mid-login keeps the first request's login."""
        auth_flow_slug = self._create_reauth_provider()
        user = create_test_admin_user()
        self.client.logout()
        self.assertIn(auth_flow_slug, self._reauth_request(prompt="login", state="first").url)
        # Before the first callback returns, another request starts in a different tab.
        self.assertIn(auth_flow_slug, self._reauth_request(state="second").url)
        self.client.force_login(user)
        # The single login completes the forced request...
        self.assertRegex(
            self._reauth_request(prompt="login", state="first").url, r"^foo://localhost\?code="
        )
        # ...and the other request proceeds with the session it started in.
        self.assertRegex(self._reauth_request(state="second").url, r"^foo://localhost\?code=")

    @apply_blueprint("default/flow-default-authentication-flow.yaml")
    def test_reauth_default_flow(self):
        """Complete the real login stages once per authorization, including session rotation."""
        self._create_reauth_provider()
        OAuth2Provider.objects.filter(client_id="test").update(authentication_flow=None)
        user = create_test_admin_user()
        executor = reverse(
            "authentik_api:flow-executor", kwargs={"flow_slug": "default-authentication-flow"}
        )
        for state in ["first", "second"]:
            with self.subTest(state=state):
                # The request from the original report, encoded the way browsers send it.
                response = self.client.get(
                    reverse("authentik_providers_oauth2:authorize")
                    + "?client_id=test&scope=openid%20email&response_type=code"
                    + f"&redirect_uri=foo%3A%2F%2Flocalhost&state={state}&prompt=login"
                    + f"&code_challenge={generate_id(43)}&code_challenge_method=S256"
                )
                self.assertIn("/default-authentication-flow/", response.url)
                query = urlparse(response.url).query
                next_url = parse_qs(query)["next"][0]
                exec_url = executor + "?" + urlencode({"query": query})
                response = self.client.get(exec_url)
                self.assertEqual(response.json()["component"], "ak-stage-identification")
                response = self.client.post(
                    exec_url,
                    {"component": "ak-stage-identification", "uid_field": user.username},
                    content_type="application/json",
                    follow=True,
                )
                self.assertEqual(response.json()["component"], "ak-stage-password")
                response = self.client.post(
                    exec_url,
                    {"component": "ak-stage-password", "password": user.username},
                    content_type="application/json",
                )
                # Automatic stages can redirect to the executor more than once;
                # Django's follow=True mistakes those stage transitions for a loop.
                for _ in range(4):
                    if response.status_code != HTTPStatus.FOUND:
                        break
                    self.assertTrue(response.url.startswith(executor))
                    response = self.client.get(response.url)
                self.assertEqual(response.json()["component"], "xak-flow-redirect")
                self.assertEqual(response.json()["to"], next_url)
                response = self.client.get(next_url)
                self.assertRegex(response.url, r"^foo://localhost\?code=")

    def test_max_age_zero(self):
        """max_age=0 forces re-authentication like prompt=login, without looping"""
        auth_flow_slug = self._create_reauth_provider()
        user = create_test_admin_user()
        self.client.force_login(user)
        # An existing session isn't enough, including on retry without a new login
        for _ in range(2):
            self.assertIn(auth_flow_slug, self._max_age_request("0").url)
        # A new login satisfies the request
        self.client.force_login(user)
        self.assertRegex(self._max_age_request("0").url, r"^foo://localhost\?code=")

    def test_max_age_positive(self):
        """Positive max_age only requires re-authentication once exceeded"""
        auth_flow_slug = self._create_reauth_provider()
        self.client.force_login(create_test_admin_user())
        self.assertRegex(self._max_age_request("3600").url, r"^foo://localhost\?code=")
        old_login = Event(action=EventAction.LOGIN, created=now() - timedelta(hours=2))
        with patch(
            "authentik.providers.oauth2.views.authorize.get_login_event",
            MagicMock(return_value=old_login),
        ):
            self.assertIn(auth_flow_slug, self._max_age_request("3600").url)

    def test_max_age_invalid(self):
        """Negative or non-numeric max_age is rejected"""
        self._create_reauth_provider()
        for max_age in ["-1", "abc"]:
            with self.subTest(max_age=max_age):
                request = self.factory.get(
                    "/",
                    data={
                        "response_type": "code",
                        "client_id": "test",
                        "redirect_uri": "foo://localhost",
                        "max_age": max_age,
                    },
                )
                with self.assertRaises(AuthorizeError) as cm:
                    OAuthAuthorizationParams.from_request(request)
                self.assertEqual(cm.exception.error, "invalid_request")
                self.assertEqual(cm.exception.cause, "max_age_invalid")
                self.assertRegex(
                    self._max_age_request(max_age).url, r"^foo://localhost\?error=invalid_request"
                )

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_full_implicit(self):
        """Test full authorization"""
        flow = create_test_flow()
        provider: OAuth2Provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            signing_key=self.keypair,
            grant_types=[GrantType.IMPLICIT],
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-email",
                    "goauthentik.io/providers/oauth2/scope-profile",
                ]
            )
        )
        provider.property_mappings.add(
            ScopeMapping.objects.create(
                name=generate_id(), scope_name="test", expression="""return {"sub": "foo"}"""
            )
        )
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        state = generate_id()
        user = create_test_admin_user()
        self.client.force_login(user)
        with patch(
            "authentik.providers.oauth2.id_token.get_login_event",
            MagicMock(
                return_value=Event(
                    action=EventAction.LOGIN,
                    context={PLAN_CONTEXT_METHOD: "password"},
                    created=now(),
                )
            ),
        ):
            # Step 1, initiate params and get redirect to flow
            response = self.client.get(
                reverse("authentik_providers_oauth2:authorize"),
                data={
                    "response_type": "id_token",
                    "client_id": "test",
                    "state": state,
                    "scope": "openid test",
                    "redirect_uri": "http://localhost",
                    "nonce": generate_id(),
                },
            )
            token = AccessToken.objects.filter(user=user).first()
            expires = timedelta_from_string(provider.access_token_validity).total_seconds()
            self.assertEqual(
                response.url,
                (
                    f"http://localhost#id_token={provider.encode(token.id_token.to_dict())}"
                    f"&token_type={TOKEN_TYPE}"
                    f"&expires_in={int(expires)}&state={state}"
                ),
            )
            jwt = self.validate_jwt(token, provider)
            self.assertEqual(jwt["amr"], ["pwd"])
            self.assertEqual(jwt["sub"], "foo")
            self.assertAlmostEqual(
                jwt["exp"] - now().timestamp(),
                expires,
                delta=5,
            )

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_full_implicit_enc(self):
        """Test full authorization with encryption"""
        flow = create_test_flow()
        provider: OAuth2Provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            signing_key=self.keypair,
            encryption_key=self.keypair,
            grant_types=[GrantType.IMPLICIT],
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-email",
                    "goauthentik.io/providers/oauth2/scope-profile",
                ]
            )
        )
        provider.property_mappings.add(
            ScopeMapping.objects.create(
                name=generate_id(), scope_name="test", expression="""return {"sub": "foo"}"""
            )
        )
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        state = generate_id()
        user = create_test_admin_user()
        self.client.force_login(user)
        with patch(
            "authentik.providers.oauth2.id_token.get_login_event",
            MagicMock(
                return_value=Event(
                    action=EventAction.LOGIN,
                    context={PLAN_CONTEXT_METHOD: "password"},
                    created=now(),
                )
            ),
        ):
            # Step 1, initiate params and get redirect to flow
            response = self.client.get(
                reverse("authentik_providers_oauth2:authorize"),
                data={
                    "response_type": "id_token",
                    "client_id": "test",
                    "state": state,
                    "scope": "openid test",
                    "redirect_uri": "http://localhost",
                    "nonce": generate_id(),
                },
            )
            self.assertEqual(response.status_code, 302)
            token = AccessToken.objects.filter(user=user).first()
            expires = timedelta_from_string(provider.access_token_validity).total_seconds()
            jwt = self.validate_jwe(token, provider)
            self.assertEqual(jwt["amr"], ["pwd"])
            self.assertEqual(jwt["sub"], "foo")
            self.assertAlmostEqual(
                jwt["exp"] - now().timestamp(),
                expires,
                delta=5,
            )

    def test_full_fragment_code(self):
        """Test full authorization"""
        flow = create_test_flow()
        provider: OAuth2Provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            signing_key=self.keypair,
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        Application.objects.create(name="app", slug="app", provider=provider)
        state = generate_id()
        user = create_test_admin_user()
        self.client.force_login(user)
        with patch(
            "authentik.providers.oauth2.id_token.get_login_event",
            MagicMock(
                return_value=Event(
                    action=EventAction.LOGIN,
                    context={PLAN_CONTEXT_METHOD: "password"},
                    created=now(),
                )
            ),
        ):
            # Step 1, initiate params and get redirect to flow
            response = self.client.get(
                reverse("authentik_providers_oauth2:authorize"),
                data={
                    "response_type": "code",
                    "response_mode": "fragment",
                    "client_id": "test",
                    "state": state,
                    "scope": "openid",
                    "redirect_uri": "http://localhost",
                    "nonce": generate_id(),
                },
            )
            code: AuthorizationCode = AuthorizationCode.objects.filter(user=user).first()
            self.assertEqual(
                response.url,
                f"http://localhost#code={code.code}&state={state}",
            )
            self.assertAlmostEqual(
                code.expires.timestamp() - now().timestamp(),
                timedelta_from_string(provider.access_code_validity).total_seconds(),
                delta=5,
            )

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_full_form_post_id_token(self):
        """Test full authorization (form_post response)"""
        flow = create_test_flow()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            signing_key=self.keypair,
            grant_types=[GrantType.IMPLICIT],
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-email",
                    "goauthentik.io/providers/oauth2/scope-profile",
                ]
            )
        )
        app = Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        state = generate_id()
        user = create_test_admin_user()
        self.client.force_login(user)
        # Step 1, initiate params and get redirect to flow
        self.client.get(
            reverse("authentik_providers_oauth2:authorize"),
            data={
                "response_type": "id_token",
                "response_mode": "form_post",
                "client_id": provider.client_id,
                "state": state,
                "scope": "openid",
                "redirect_uri": "http://localhost",
                "nonce": generate_id(),
            },
        )
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        token = AccessToken.objects.filter(user=user).first()
        self.assertIsNotNone(token)
        self.assertJSONEqual(
            response.content.decode(),
            {
                "component": "ak-stage-autosubmit",
                "url": "http://localhost",
                "title": f"Redirecting to {app.name}...",
                "attrs": {
                    "id_token": provider.encode(token.id_token.to_dict()),
                    "token_type": TOKEN_TYPE,
                    "expires_in": "3600",
                    "state": state,
                },
            },
        )
        self.validate_jwt(token, provider)

    def test_full_form_post_code(self):
        """Test full authorization (form_post response, code type)"""
        flow = create_test_flow()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            signing_key=self.keypair,
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        app = Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        state = generate_id()
        user = create_test_admin_user()
        self.client.force_login(user)
        # Step 1, initiate params and get redirect to flow
        self.client.get(
            reverse("authentik_providers_oauth2:authorize"),
            data={
                "response_type": "code",
                "response_mode": "form_post",
                "client_id": provider.client_id,
                "state": state,
                "scope": "openid",
                "redirect_uri": "http://localhost",
            },
        )
        response = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
        )
        code: AuthorizationCode = AuthorizationCode.objects.filter(user=user).first()
        self.assertJSONEqual(
            response.content.decode(),
            {
                "component": "ak-stage-autosubmit",
                "url": "http://localhost",
                "title": f"Redirecting to {app.name}...",
                "attrs": {
                    "code": code.code,
                    "state": state,
                },
            },
        )

    def test_code_without_state(self):
        """An absent state is omitted from code responses in every response mode, an empty
        state is echoed back as-is."""
        flow = create_test_flow()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            signing_key=self.keypair,
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        for state in [None, ""]:
            for response_mode in [
                ResponseMode.QUERY,
                ResponseMode.FRAGMENT,
                ResponseMode.FORM_POST,
            ]:
                with self.subTest(state=state, response_mode=response_mode):
                    user = create_test_admin_user()
                    self.client.force_login(user)
                    data = {
                        "response_type": "code",
                        "response_mode": response_mode,
                        "client_id": provider.client_id,
                        "scope": "openid",
                        "redirect_uri": "http://localhost",
                    }
                    if state is not None:
                        data["state"] = state
                    response = self.client.get(
                        reverse("authentik_providers_oauth2:authorize"), data=data
                    )
                    if response_mode == ResponseMode.FORM_POST:
                        response = self.client.get(
                            reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug}),
                        )
                        params = {k: [v] for k, v in response.json()["attrs"].items()}
                    else:
                        uri = urlparse(response.url)
                        params = parse_qs(
                            uri.query if response_mode == ResponseMode.QUERY else uri.fragment,
                            keep_blank_values=True,
                        )
                    code = AuthorizationCode.objects.get(user=user)
                    self.assertEqual(params["code"], [code.code])
                    if state is None:
                        self.assertNotIn("state", params)
                    else:
                        self.assertEqual(params["state"], [""])

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_implicit_without_state(self):
        """An absent state is omitted from implicit responses, an empty state is echoed back."""
        flow = create_test_flow()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            signing_key=self.keypair,
            grant_types=[GrantType.IMPLICIT],
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(managed="goauthentik.io/providers/oauth2/scope-openid")
        )
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        self.client.force_login(create_test_admin_user())
        for state in [None, ""]:
            with self.subTest(state=state):
                data = {
                    "response_type": "id_token",
                    "client_id": provider.client_id,
                    "scope": "openid",
                    "redirect_uri": "http://localhost",
                    "nonce": generate_id(),
                }
                if state is not None:
                    data["state"] = state
                response = self.client.get(
                    reverse("authentik_providers_oauth2:authorize"), data=data
                )
                params = parse_qs(urlparse(response.url).fragment, keep_blank_values=True)
                self.assertIn("id_token", params)
                if state is None:
                    self.assertNotIn("state", params)
                else:
                    self.assertEqual(params["state"], [""])

    def test_error_empty_state_ui_locales(self):
        """An empty state survives the ui_locales rewrite of error redirects."""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        response = self.client.get(
            reverse("authentik_providers_oauth2:authorize"),
            data={
                "response_type": "code",
                "client_id": provider.client_id,
                "redirect_uri": "http://localhost",
                "prompt": "none",
                "state": "",
                "ui_locales": "fr",
            },
        )
        params = parse_qs(urlparse(response.url).query, keep_blank_values=True)
        self.assertEqual(params["error"], ["login_required"])
        self.assertEqual(params["locale"], ["fr"])
        self.assertEqual(params["state"], [""])

    def test_openid_missing_invalid(self):
        """test request requiring an OpenID scope to be set"""
        OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            grant_types=[GrantType.IMPLICIT],
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
        )
        request = self.factory.get(
            "/",
            data={
                "response_type": "id_token",
                "client_id": "test",
                "redirect_uri": "http://localhost",
                "scope": "",
            },
        )
        with self.assertRaises(AuthorizeError) as cm:
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.cause, "scope_openid_missing")

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_offline_access_invalid(self):
        """test request for offline_access with invalid response type"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://localhost")],
            grant_types=[GrantType.IMPLICIT],
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-offline_access",
                ]
            )
        )
        request = self.factory.get(
            "/",
            data={
                "response_type": "id_token",
                "client_id": "test",
                "redirect_uri": "http://localhost",
                "scope": f"{SCOPE_OPENID} {SCOPE_OFFLINE_ACCESS}",
                "nonce": generate_id(),
            },
        )
        parsed = OAuthAuthorizationParams.from_request(request)
        self.assertNotIn(SCOPE_OFFLINE_ACCESS, parsed.scope)

    @apply_blueprint("default/flow-default-authentication-flow.yaml")
    def test_ui_locales(self):
        """Test OIDC ui_locales authorization"""
        flow = create_test_flow()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "foo://localhost")],
            access_code_validity="seconds=100",
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        Application.objects.create(name="app", slug="app", provider=provider)
        state = generate_id()
        self.client.logout()
        response = self.client.get(
            reverse("authentik_providers_oauth2:authorize"),
            data={
                "response_type": "code",
                "client_id": "test",
                "state": state,
                "redirect_uri": "foo://localhost",
                "ui_locales": "invalid fr",
            },
        )
        parsed = parse_qs(urlparse(response.url).query)
        self.assertEqual(parsed["locale"], ["fr"])
        self.assertEqual(translation.get_language(), "en")

    @apply_blueprint("default/flow-default-authentication-flow.yaml")
    def test_ui_locales_invalid(self):
        """Test OIDC ui_locales authorization"""
        flow = create_test_flow()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "foo://localhost")],
            access_code_validity="seconds=100",
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        Application.objects.create(name="app", slug="app", provider=provider)
        state = generate_id()
        self.client.logout()
        response = self.client.get(
            reverse("authentik_providers_oauth2:authorize"),
            data={
                "response_type": "code",
                "client_id": "test",
                "state": state,
                "redirect_uri": "foo://localhost",
                "ui_locales": "invalid",
            },
        )
        parsed = parse_qs(urlparse(response.url).query)
        self.assertNotIn("locale", parsed)

    def test_authentication_flow(self):
        """Test custom authentication flow"""
        brand = create_test_brand()
        global_auth = create_test_flow()
        FlowStageBinding.objects.create(
            target=global_auth, stage=DummyStage.objects.create(name=generate_id()), order=10
        )
        brand.flow_authentication = global_auth
        brand.save()

        flow = create_test_flow()
        auth_flow = create_test_flow()
        FlowStageBinding.objects.create(
            target=auth_flow, stage=DummyStage.objects.create(name=generate_id()), order=10
        )
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=flow,
            authentication_flow=auth_flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "foo://localhost")],
            access_code_validity="seconds=100",
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        Application.objects.create(name="app", slug="app", provider=provider)
        state = generate_id()
        response = self.client.get(
            reverse("authentik_providers_oauth2:authorize"),
            data={
                "response_type": "code",
                "client_id": "test",
                "state": state,
                "redirect_uri": "foo://localhost",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn(auth_flow.slug, response.url)
        self.assertNotIn(global_auth.slug, response.url)

    @apply_blueprint("default/flow-default-authentication-flow.yaml")
    def test_login_hint(self):
        """Login hint"""
        flow = create_test_flow()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "foo://localhost")],
            access_code_validity="seconds=100",
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        Application.objects.create(name="app", slug="app", provider=provider)
        state = generate_id()
        response = self.client.get(
            reverse("authentik_providers_oauth2:authorize"),
            data={
                "response_type": "code",
                "client_id": "test",
                "state": state,
                "redirect_uri": "foo://localhost",
                "login_hint": "foo",
            },
        )
        self.assertEqual(response.status_code, 302)
        plan = self.client.session.get(SESSION_KEY_PLAN)
        self.assertEqual(plan.context[PLAN_CONTEXT_PENDING_USER_IDENTIFIER], "foo")

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_dpop_jkt_persisted(self):
        """Test that dpop_jkt is persisted in the authorization code"""
        flow = create_test_flow()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test",
            authorization_flow=flow,
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "foo://localhost")],
            access_code_validity="seconds=100",
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-bound_key",
                ]
            )
        )
        Application.objects.create(name="app", slug="app", provider=provider)
        state = generate_id()
        user = create_test_admin_user()
        self.client.force_login(user)
        dpop_jkt = "n4bQgYhMfWWaL-qgxVrQFaO_TxsrC4Is0V1sFbDwCgg"
        response = self.client.get(
            reverse("authentik_providers_oauth2:authorize"),
            data={
                "response_type": "code",
                "client_id": "test",
                "state": state,
                "redirect_uri": "foo://localhost",
                "scope": f"{SCOPE_OPENID} {SCOPE_BOUND_KEY}",
                "dpop_jkt": dpop_jkt,
            },
        )
        code: AuthorizationCode = AuthorizationCode.objects.filter(user=user).first()
        self.assertIsNotNone(code)
        self.assertEqual(code.dpop_jkt, dpop_jkt)
        self.assertEqual(
            response.url,
            f"foo://localhost?code={code.code}&state={state}",
        )

    def test_dpop_jkt_without_bound_key_rejected(self):
        """dpop_jkt supplied without bound_key scope must be rejected, not 500"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test-dpop-nobk",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/Foo")],
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        request = self.factory.get(
            "/",
            data={
                "response_type": "code",
                "client_id": provider.client_id,
                "redirect_uri": "http://local.invalid/Foo",
                "scope": SCOPE_OPENID,
                "dpop_jkt": "n4bQgYhMfWWaL-qgxVrQFaO_TxsrC4Is0V1sFbDwCgg",
            },
        )
        with self.assertRaises(AuthorizeError) as cm:
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.error, "invalid_request")

    @apply_blueprint("system/providers-oauth2.yaml")
    def test_bound_key_without_dpop_jkt_rejected(self):
        """bound_key scope without dpop_jkt must be rejected"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test-bk-nojkt",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/Foo")],
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        provider.property_mappings.set(
            ScopeMapping.objects.filter(
                managed__in=[
                    "goauthentik.io/providers/oauth2/scope-openid",
                    "goauthentik.io/providers/oauth2/scope-bound_key",
                ]
            )
        )
        request = self.factory.get(
            "/",
            data={
                "response_type": "code",
                "client_id": provider.client_id,
                "redirect_uri": "http://local.invalid/Foo",
                "scope": f"{SCOPE_OPENID} {SCOPE_BOUND_KEY}",
            },
        )
        with self.assertRaises(AuthorizeError) as cm:
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.error, "invalid_request")

    def test_malformed_dpop_jkt_rejected(self):
        """dpop_jkt that isn't a 43-char base64url thumbprint must be rejected"""
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id="test-bad-jkt",
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/Foo")],
            grant_types=[GrantType.AUTHORIZATION_CODE],
        )
        request = self.factory.get(
            "/",
            data={
                "response_type": "code",
                "client_id": provider.client_id,
                "redirect_uri": "http://local.invalid/Foo",
                "scope": f"{SCOPE_OPENID} {SCOPE_BOUND_KEY}",
                "dpop_jkt": "too-short",
            },
        )
        with self.assertRaises(AuthorizeError) as cm:
            OAuthAuthorizationParams.from_request(request)
        self.assertEqual(cm.exception.error, "invalid_request")
