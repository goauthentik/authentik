"""Test OAuth2 utility helpers"""

from django.http import HttpResponse
from django.test import TestCase

from authentik.core.tests.utils import RequestFactory
from authentik.providers.oauth2.models import (
    AccessToken,
    AuthorizationCode,
    JWTAlgorithms,
    OAuth2Provider,
    RedirectURI,
    RedirectURIMatchingMode,
    token_hash_claim,
)
from authentik.providers.oauth2.utils import cors_allow


class TestCorsAllow(TestCase):
    """Tests for ``cors_allow``: ensures regex-mode redirect URI entries are honoured
    for CORS origin validation, not only for the authorize-step redirect_uri check."""

    def setUp(self):
        self.factory = RequestFactory()

    def test_strict_match(self):
        """Strict origin entry matches scheme + host + port (regression)."""
        request = self.factory.post("/", HTTP_ORIGIN="http://local.invalid")
        response = cors_allow(
            request,
            HttpResponse(),
            [RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/callback")],
        )
        self.assertEqual(response["Access-Control-Allow-Origin"], "http://local.invalid")
        self.assertEqual(response["Access-Control-Allow-Credentials"], "true")

    def test_strict_no_match(self):
        """Strict entry on a different host does not allow the origin."""
        request = self.factory.post("/", HTTP_ORIGIN="http://other.invalid")
        response = cors_allow(
            request,
            HttpResponse(),
            [RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/callback")],
        )
        self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_regex_match(self):
        """Regex entry matching the Origin sets the CORS header."""
        request = self.factory.post("/", HTTP_ORIGIN="https://app-abc123.example.com")
        response = cors_allow(
            request,
            HttpResponse(),
            [
                RedirectURI(
                    RedirectURIMatchingMode.REGEX,
                    r"https://app-\w+\.example\.com",
                )
            ],
        )
        self.assertEqual(response["Access-Control-Allow-Origin"], "https://app-abc123.example.com")

    def test_regex_no_match(self):
        """Regex entry that does not match the Origin must not allow the request."""
        request = self.factory.post("/", HTTP_ORIGIN="https://evil.example.com")
        response = cors_allow(
            request,
            HttpResponse(),
            [
                RedirectURI(
                    RedirectURIMatchingMode.REGEX,
                    r"https://app-\w+\.example\.com",
                )
            ],
        )
        self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_regex_with_optional_path_group(self):
        """A regex written as ``host(/path)?`` should match the bare Origin (without path)
        as well as the full redirect URI used by the authorize step."""
        regex = r"https://app-\w+\.example\.com(/callback)?"
        # Origin (no path)
        response = cors_allow(
            self.factory.post("/", HTTP_ORIGIN="https://app-foo.example.com"),
            HttpResponse(),
            [RedirectURI(RedirectURIMatchingMode.REGEX, regex)],
        )
        self.assertEqual(response["Access-Control-Allow-Origin"], "https://app-foo.example.com")
        # Origin equal to a wrong host: must not match.
        response = cors_allow(
            self.factory.post("/", HTTP_ORIGIN="https://other.example.com"),
            HttpResponse(),
            [RedirectURI(RedirectURIMatchingMode.REGEX, regex)],
        )
        self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_regex_full_redirect_uri_does_not_match_bare_origin(self):
        """A regex written for the full redirect URI (including a mandatory path) will
        not match a bare Origin header. This is the documented behavior: users wanting
        regex CORS support should write ``host(/path)?`` or add a separate origin entry."""
        request = self.factory.post("/", HTTP_ORIGIN="https://app-abc.example.com")
        response = cors_allow(
            request,
            HttpResponse(),
            [
                RedirectURI(
                    RedirectURIMatchingMode.REGEX,
                    r"https://app-\w+\.example\.com/callback",
                )
            ],
        )
        self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_malformed_regex_is_skipped(self):
        """Malformed regexes are logged and skipped; a later valid entry still matches."""
        request = self.factory.post("/", HTTP_ORIGIN="https://good.example.com")
        response = cors_allow(
            request,
            HttpResponse(),
            [
                RedirectURI(RedirectURIMatchingMode.REGEX, r"["),  # invalid regex
                RedirectURI(RedirectURIMatchingMode.REGEX, r"https://good\.example\.com"),
            ],
        )
        self.assertEqual(response["Access-Control-Allow-Origin"], "https://good.example.com")

    def test_malformed_regex_alone_does_not_500(self):
        """A malformed regex with no other allowed entries must return the response
        unchanged rather than raising."""
        request = self.factory.post("/", HTTP_ORIGIN="https://anything.example.com")
        response = cors_allow(
            request,
            HttpResponse(),
            [RedirectURI(RedirectURIMatchingMode.REGEX, r"[")],
        )
        self.assertNotIn("Access-Control-Allow-Origin", response)

    def test_options_request_allowed_without_match(self):
        """Pre-flight OPTIONS requests are allowed through without an entry match
        (regression: existing behavior)."""
        request = self.factory.options(
            "/",
            HTTP_ORIGIN="https://anywhere.example.com",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="content-type",
        )
        response = cors_allow(request, HttpResponse(), [])
        self.assertEqual(response["Access-Control-Allow-Origin"], "https://anywhere.example.com")

    def test_bare_string_treated_as_strict(self):
        """Backwards compatibility: bare string entries are treated as STRICT."""
        request = self.factory.post("/", HTTP_ORIGIN="http://local.invalid")
        response = cors_allow(request, HttpResponse(), ["http://local.invalid/callback"])
        self.assertEqual(response["Access-Control-Allow-Origin"], "http://local.invalid")

    def test_mixed_strict_and_regex(self):
        """A provider with one strict and one regex entry honours both."""
        entries = (
            RedirectURI(RedirectURIMatchingMode.STRICT, "http://local.invalid/callback"),
            RedirectURI(RedirectURIMatchingMode.REGEX, r"https://app-\w+\.example\.com"),
        )
        # Strict origin matches via the strict entry.
        response = cors_allow(
            self.factory.post("/", HTTP_ORIGIN="http://local.invalid"), HttpResponse(), entries
        )
        self.assertEqual(response["Access-Control-Allow-Origin"], "http://local.invalid")
        # Regex origin matches via the regex entry.
        response = cors_allow(
            self.factory.post("/", HTTP_ORIGIN="https://app-xyz.example.com"),
            HttpResponse(),
            entries,
        )
        self.assertEqual(response["Access-Control-Allow-Origin"], "https://app-xyz.example.com")


class TestTokenHashClaim(TestCase):
    sample = "YmJiZTAwYmYtMzgyOC00NzhkLTkyOTItNjJjNDM3MGYzOWIy9sFhvH8K_x8UIHj1osisS57f5DduL"

    def test_ml_dsa_algorithms_use_shake256(self):
        for algorithm in (JWTAlgorithms.MLDSA44, JWTAlgorithms.MLDSA65, JWTAlgorithms.MLDSA87):
            with self.subTest(algorithm=algorithm):
                self.assertEqual(
                    token_hash_claim(self.sample, algorithm),
                    "sB_U72jyb0WgtX8TsVoqJnm6CD295W9gfSDRxkilB3I",
                )

    def test_rs256_keeps_sha256(self):
        self.assertEqual(
            token_hash_claim(self.sample, JWTAlgorithms.RS256),
            "xsZZrUssMXjL3FBlzoSh2g",
        )

    def test_properties_use_provider_algorithm(self):
        provider = OAuth2Provider(pk=1)
        provider.__dict__["jwt_alg"] = JWTAlgorithms.MLDSA65
        self.assertEqual(
            AuthorizationCode(code=self.sample, provider=provider).c_hash,
            "sB_U72jyb0WgtX8TsVoqJnm6CD295W9gfSDRxkilB3I",
        )
        self.assertEqual(
            AccessToken(token=self.sample, provider=provider).at_hash,
            "sB_U72jyb0WgtX8TsVoqJnm6CD295W9gfSDRxkilB3I",
        )

    def test_properties_keep_sha256_for_rs256(self):
        provider = OAuth2Provider(pk=1)
        provider.__dict__["jwt_alg"] = JWTAlgorithms.RS256
        self.assertEqual(
            AccessToken(token=self.sample, provider=provider).at_hash,
            "xsZZrUssMXjL3FBlzoSh2g",
        )
