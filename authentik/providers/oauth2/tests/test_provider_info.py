"""Provider info (OpenID discovery) tests"""

from unittest.mock import patch

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Application
from authentik.core.tests.utils import RequestFactory, create_test_flow
from authentik.lib.config import CONFIG
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.models import (
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    ScopeMapping,
)
from authentik.providers.oauth2.tests.mtls import header_source
from authentik.providers.oauth2.tests.utils import OAuthTestCase
from authentik.providers.oauth2.views.provider import ProviderInfoView, claims_cache_key


class TestProviderInfo(OAuthTestCase):
    """Test provider info view"""

    @apply_blueprint("system/providers-oauth2.yaml")
    def setUp(self) -> None:
        super().setUp()
        self.provider = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
        )
        self.provider.property_mappings.set(ScopeMapping.objects.all())
        self.app = Application.objects.create(
            name=generate_id(), slug=generate_id(), provider=self.provider
        )

    def get_info(self, app: Application | None = None) -> dict:
        """Fetch the discovery document"""
        response = self.client.get(
            reverse(
                "authentik_providers_oauth2:provider-info",
                kwargs={"application_slug": (app or self.app).slug},
            )
        )
        self.assertEqual(response.status_code, 200)
        return response.json()

    def test_info(self):
        """Test discovery document"""
        body = self.get_info()
        self.assertTrue(body["issuer"].endswith(f"/application/o/{self.app.slug}/"))
        self.assertTrue(body["token_endpoint"].endswith("/token/"))
        self.assertIn("openid", body["scopes_supported"])
        self.assertIn("email", body["scopes_supported"])
        for claim in ["sub", "iss", "aud", "exp", "iat", "acr", "amr", "nonce"]:
            self.assertIn(claim, body["claims_supported"])
        # Claims from the default scope mappings
        self.assertIn("email", body["claims_supported"])
        self.assertIn("preferred_username", body["claims_supported"])

    def test_mtls_discovery(self):
        """RFC 8705 §§3.3 and 5 advertise capabilities and optional back-channel aliases."""
        info = self.get_info()
        self.assertTrue(info["tls_client_certificate_bound_access_tokens"])
        # Existing clients that pick the first listed method keep using client secrets, and
        # self-signed certificates can't pass authentik's own TLS listener.
        self.assertEqual(
            info["token_endpoint_auth_methods_supported"],
            ["client_secret_post", "client_secret_basic", "tls_client_auth"],
        )
        with header_source():
            info = self.get_info()
        self.assertEqual(
            info["token_endpoint_auth_methods_supported"][2:],
            ["tls_client_auth", "self_signed_tls_client_auth"],
        )
        # The header source advertises nothing until the proxy secret is set.
        with CONFIG.patch("oauth2.mtls_certificate_source", "header"):
            info = self.get_info()
        self.assertFalse(info["tls_client_certificate_bound_access_tokens"])
        self.assertEqual(
            info["token_endpoint_auth_methods_supported"],
            ["client_secret_post", "client_secret_basic"],
        )
        with CONFIG.patch("oauth2.mtls_certificate_source", "invalid"):
            info = self.get_info()
        self.assertFalse(info["tls_client_certificate_bound_access_tokens"])
        self.assertEqual(
            info["token_endpoint_auth_methods_supported"],
            ["client_secret_post", "client_secret_basic"],
        )
        self.assertNotIn("mtls_endpoint_aliases", info)
        with CONFIG.patch("oauth2.mtls_endpoint_origin", "https://mtls.example.org"):
            info = self.get_info()
        aliases = info["mtls_endpoint_aliases"]
        self.assertEqual(aliases["token_endpoint"], "https://mtls.example.org/application/o/token/")
        self.assertNotIn("authorization_endpoint", aliases)
        self.assertNotIn("mtls.example.org", info["issuer"])

    def test_claims_cached(self):
        """Test claims are only evaluated once"""
        claims = self.get_info()["claims_supported"]
        # Anything hitting get_claims again means the cache didn't take
        with patch.object(ProviderInfoView, "get_claims", return_value=claims) as get_claims:
            self.assertEqual(self.get_info()["claims_supported"], claims)
        get_claims.assert_not_called()

    def test_claims_cached_per_provider(self):
        """Test cached claims aren't shared between providers"""
        self.get_info()
        other = OAuth2Provider.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            authorization_flow=create_test_flow(),
            redirect_uris=[RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid")],
            signing_key=self.keypair,
        )
        other.property_mappings.set(
            ScopeMapping.objects.filter(managed="goauthentik.io/providers/oauth2/scope-openid")
        )
        other_app = Application.objects.create(
            name=generate_id(), slug=generate_id(), provider=other
        )
        self.assertNotIn("email", self.get_info(other_app)["claims_supported"])
        self.assertIn("email", self.get_info()["claims_supported"])

    def test_claims_mapping_error(self):
        """Test failing scope mapping is skipped"""
        self.provider.property_mappings.add(
            ScopeMapping.objects.create(
                name=generate_id(),
                scope_name=generate_id(),
                expression="raise Exception('test')",
            )
        )
        body = self.get_info()
        self.assertIn("email", body["claims_supported"])

    def test_private_key_not_loaded(self):
        """Test the signing algorithm is read without loading the private key, whose validation
        is slow for RSA keys"""
        with patch("authentik.crypto.models._load_private_key", side_effect=AssertionError):
            body = self.get_info()
        self.assertEqual(body["id_token_signing_alg_values_supported"], ["RS256"])

    def test_queries(self):
        """Test a request with cached claims loads the application, provider and keys in one
        query"""
        self.get_info()
        request = RequestFactory().get("/")
        # provider, scope names, cached claims and dynamic client registration
        with self.assertNumQueries(4):
            response = ProviderInfoView.as_view()(request, application_slug=self.app.slug)
        self.assertEqual(response.status_code, 200)

    def test_claims_queries(self):
        """Test evaluating the claims does not query once per scope mapping"""
        request = RequestFactory().get("/")

        def count_queries() -> int:
            cache.delete(claims_cache_key(self.provider))
            with CaptureQueriesContext(connection) as ctx:
                ProviderInfoView.as_view()(request, application_slug=self.app.slug)
            return len(ctx.captured_queries)

        def mapping() -> ScopeMapping:
            return ScopeMapping.objects.create(
                name=generate_id(), scope_name=generate_id(), expression="return {'claim': 1}"
            )

        self.provider.property_mappings.set([mapping()])
        one = count_queries()
        self.provider.property_mappings.add(mapping(), mapping(), mapping())
        self.assertEqual(count_queries(), one)

    def test_authorization_server_metadata_path(self):
        """Test RFC 8414 metadata, at the path that removes the issuer's trailing slash, and
        at the trailing-slash path served before"""
        issuer = self.get_info()["issuer"]
        base = f"/.well-known/oauth-authorization-server/application/o/{self.app.slug}"
        for name, expected in (
            ("providers-oauth2-authorization-server-metadata-rfc8414", base),
            ("providers-oauth2-authorization-server-metadata", f"{base}/"),
        ):
            url = reverse(
                f"authentik_providers_oauth2_root:{name}",
                kwargs={"application_slug": self.app.slug},
            )
            self.assertEqual(url, expected)
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)
            self.assertEqual(response.json()["issuer"], issuer)
