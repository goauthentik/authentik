"""Test brands"""

from json import loads

from django.conf import settings
from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.admin.flags import Flag
from authentik.blueprints.tests import apply_blueprint
from authentik.brands.models import SESSION_KEY_BRAND_SAFE_MODE, Brand
from authentik.core.models import Application
from authentik.core.tests.utils import (
    create_test_admin_user,
    create_test_brand,
    create_test_flow,
)
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.models import OAuth2Provider
from authentik.providers.saml.models import SAMLProvider


class TestBrands(APITestCase):
    """Test brands"""

    def setUp(self):
        super().setUp()
        Brand.objects.all().delete()

    @property
    def default_flags(self) -> dict[str, object]:
        """Get current public flags.

        Some tests define temporary Flag subclasses, so this can't be cached in setUp.
        """
        return {flag().key: flag.get() for flag in Flag.available(visibility="public")}

    def test_current_brand(self):
        """Test Current brand API"""
        brand = create_test_brand()
        self.assertJSONEqual(
            self.client.get(reverse("authentik_api:brand-current")).content.decode(),
            {
                "branding_logo": "/static/dist/assets/icons/icon_left_brand.svg",
                "branding_logo_themed_urls": None,
                "branding_favicon": "/static/dist/assets/icons/icon.png",
                "branding_favicon_themed_urls": None,
                "branding_title": "authentik",
                "branding_custom_css": "",
                "branding_map_tiles": "",
                "matched_domain": brand.domain,
                "ui_footer_links": [],
                "ui_theme": "automatic",
                "ui_icon_catalogs": {},
                "ui_icon_aliases": {},
                "default_locale": "",
                "flags": self.default_flags,
            },
        )

    def test_current_brand_authenticated_flags(self):
        """Authenticated-visibility flags are only exposed to authenticated requests"""

        class _AuthedFlag(Flag[bool], key="brands_test_authed_flag"):
            default = True
            visibility = "authenticated"

        create_test_brand()

        # Anonymous requests only see public flags
        anon = loads(self.client.get(reverse("authentik_api:brand-current")).content.decode())
        self.assertNotIn("brands_test_authed_flag", anon["flags"])

        # Authenticated requests additionally see authenticated flags
        self.client.force_login(create_test_admin_user())
        authed = loads(self.client.get(reverse("authentik_api:brand-current")).content.decode())
        self.assertTrue(authed["flags"]["brands_test_authed_flag"])

    def test_brand_subdomain(self):
        """Test Current brand API"""
        Brand.objects.create(domain="bar.baz", branding_title="custom")
        self.assertJSONEqual(
            self.client.get(
                reverse("authentik_api:brand-current"), HTTP_HOST="foo.bar.baz"
            ).content.decode(),
            {
                "branding_logo": "/static/dist/assets/icons/icon_left_brand.svg",
                "branding_logo_themed_urls": None,
                "branding_favicon": "/static/dist/assets/icons/icon.png",
                "branding_favicon_themed_urls": None,
                "branding_title": "custom",
                "branding_custom_css": "",
                "branding_map_tiles": "",
                "matched_domain": "bar.baz",
                "ui_footer_links": [],
                "ui_theme": "automatic",
                "ui_icon_catalogs": {},
                "ui_icon_aliases": {},
                "default_locale": "",
                "flags": self.default_flags,
            },
        )

    def test_fallback(self):
        """Test fallback brand"""
        self.assertJSONEqual(
            self.client.get(reverse("authentik_api:brand-current")).content.decode(),
            {
                "branding_logo": "/static/dist/assets/icons/icon_left_brand.svg",
                "branding_logo_themed_urls": None,
                "branding_favicon": "/static/dist/assets/icons/icon.png",
                "branding_favicon_themed_urls": None,
                "branding_title": "authentik",
                "branding_custom_css": "",
                "branding_map_tiles": "",
                "matched_domain": "fallback",
                "ui_footer_links": [],
                "ui_theme": "automatic",
                "ui_icon_catalogs": {},
                "ui_icon_aliases": {},
                "default_locale": "",
                "flags": self.default_flags,
            },
        )

    @apply_blueprint("default/default-brand.yaml")
    def test_blueprint(self):
        """Test Current brand API"""
        response = loads(self.client.get(reverse("authentik_api:brand-current")).content.decode())
        response.pop("flow_authentication", None)
        response.pop("flow_invalidation", None)
        response.pop("flow_user_settings", None)
        response.pop("flow_request", None)
        self.assertEqual(
            response,
            {
                "branding_logo": "/static/dist/assets/icons/icon_left_brand.svg",
                "branding_logo_themed_urls": None,
                "branding_favicon": "/static/dist/assets/icons/icon.png",
                "branding_favicon_themed_urls": None,
                "branding_title": "authentik",
                "branding_custom_css": "",
                "branding_map_tiles": "",
                "matched_domain": "authentik-default",
                "ui_footer_links": [],
                "ui_theme": "automatic",
                "ui_icon_catalogs": {},
                "ui_icon_aliases": {},
                "default_locale": "",
                "flags": self.default_flags,
            },
        )

    @apply_blueprint("default/default-brand.yaml")
    def test_blueprint_with_other_brand(self):
        """Test Current brand API"""
        Brand.objects.create(domain="bar.baz", branding_title="custom")
        response = loads(self.client.get(reverse("authentik_api:brand-current")).content.decode())
        response.pop("flow_authentication", None)
        response.pop("flow_invalidation", None)
        response.pop("flow_user_settings", None)
        response.pop("flow_request", None)
        self.assertEqual(
            response,
            {
                "branding_logo": "/static/dist/assets/icons/icon_left_brand.svg",
                "branding_logo_themed_urls": None,
                "branding_favicon": "/static/dist/assets/icons/icon.png",
                "branding_favicon_themed_urls": None,
                "branding_title": "authentik",
                "branding_custom_css": "",
                "branding_map_tiles": "",
                "matched_domain": "authentik-default",
                "ui_footer_links": [],
                "ui_theme": "automatic",
                "ui_icon_catalogs": {},
                "ui_icon_aliases": {},
                "default_locale": "",
                "flags": self.default_flags,
            },
        )
        self.assertJSONEqual(
            self.client.get(
                reverse("authentik_api:brand-current"), HTTP_HOST="foo.bar.baz"
            ).content.decode(),
            {
                "branding_logo": "/static/dist/assets/icons/icon_left_brand.svg",
                "branding_logo_themed_urls": None,
                "branding_favicon": "/static/dist/assets/icons/icon.png",
                "branding_favicon_themed_urls": None,
                "branding_title": "custom",
                "branding_custom_css": "",
                "branding_map_tiles": "",
                "matched_domain": "bar.baz",
                "ui_footer_links": [],
                "ui_theme": "automatic",
                "ui_icon_catalogs": {},
                "ui_icon_aliases": {},
                "default_locale": "",
                "flags": self.default_flags,
            },
        )

    def test_brand_subdomain_same_suffix(self):
        """Test Current brand API"""
        Brand.objects.create(domain="bar.baz", branding_title="custom-weak")
        Brand.objects.create(domain="foo.bar.baz", branding_title="custom-strong")
        self.assertJSONEqual(
            self.client.get(
                reverse("authentik_api:brand-current"), HTTP_HOST="foo.bar.baz"
            ).content.decode(),
            {
                "branding_logo": "/static/dist/assets/icons/icon_left_brand.svg",
                "branding_logo_themed_urls": None,
                "branding_favicon": "/static/dist/assets/icons/icon.png",
                "branding_favicon_themed_urls": None,
                "branding_title": "custom-strong",
                "branding_custom_css": "",
                "branding_map_tiles": "",
                "matched_domain": "foo.bar.baz",
                "ui_footer_links": [],
                "ui_theme": "automatic",
                "ui_icon_catalogs": {},
                "ui_icon_aliases": {},
                "default_locale": "",
                "flags": self.default_flags,
            },
        )

    def test_brand_subdomain_other_suffix(self):
        """Test Current brand API"""
        Brand.objects.create(domain="bar.baz", branding_title="custom-weak")
        Brand.objects.create(domain="foo.bar.baz", branding_title="custom-strong")
        self.assertJSONEqual(
            self.client.get(
                reverse("authentik_api:brand-current"), HTTP_HOST="other.bar.baz"
            ).content.decode(),
            {
                "branding_logo": "/static/dist/assets/icons/icon_left_brand.svg",
                "branding_logo_themed_urls": None,
                "branding_favicon": "/static/dist/assets/icons/icon.png",
                "branding_favicon_themed_urls": None,
                "branding_title": "custom-weak",
                "branding_custom_css": "",
                "branding_map_tiles": "",
                "matched_domain": "bar.baz",
                "ui_footer_links": [],
                "ui_theme": "automatic",
                "ui_icon_catalogs": {},
                "ui_icon_aliases": {},
                "default_locale": "",
                "flags": self.default_flags,
            },
        )

    def test_create_default_multiple(self):
        """Test attempted creation of multiple default brands"""
        Brand.objects.create(
            domain="foo",
            default=True,
            branding_title="custom",
        )
        user = create_test_admin_user()
        self.client.force_login(user)
        response = self.client.post(
            reverse("authentik_api:brand-list"), data={"domain": "bar", "default": True}
        )
        self.assertEqual(response.status_code, 400)

    def test_webfinger_no_app(self):
        """Test Webfinger"""
        create_test_brand()
        self.assertJSONEqual(
            self.client.get(reverse("authentik_brands:webfinger")).content.decode(), {}
        )

    def test_webfinger_not_supported(self):
        """Test Webfinger"""
        brand = create_test_brand()
        provider = SAMLProvider.objects.create(
            name=generate_id(),
        )
        app = Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        brand.default_application = app
        brand.save()
        self.assertJSONEqual(
            self.client.get(reverse("authentik_brands:webfinger")).content.decode(), {}
        )

    def test_webfinger_oidc(self):
        """Test Webfinger"""
        brand = create_test_brand()
        provider = OAuth2Provider.objects.create(
            name=generate_id(),
        )
        app = Application.objects.create(name=generate_id(), slug=generate_id(), provider=provider)
        brand.default_application = app
        brand.save()
        self.assertJSONEqual(
            self.client.get(reverse("authentik_brands:webfinger")).content.decode(),
            {
                "links": [
                    {
                        "href": f"http://testserver/application/o/{app.slug}/",
                        "rel": "http://openid.net/specs/connect/1.0/issuer",
                    }
                ],
                "subject": None,
            },
        )

    def test_branding_url(self):
        """Test branding attributes return correct values"""
        brand = create_test_brand()
        brand.branding_default_flow_background = "https://goauthentik.io/img/icon.png"
        brand.branding_favicon = "https://goauthentik.io/img/icon.png"
        brand.branding_logo = "https://goauthentik.io/img/icon.png"
        brand.save()
        self.assertEqual(
            brand.branding_default_flow_background_url(), "https://goauthentik.io/img/icon.png"
        )
        self.assertJSONEqual(
            self.client.get(reverse("authentik_api:brand-current")).content.decode(),
            {
                "branding_logo": "https://goauthentik.io/img/icon.png",
                "branding_logo_themed_urls": None,
                "branding_favicon": "https://goauthentik.io/img/icon.png",
                "branding_favicon_themed_urls": None,
                "branding_title": "authentik",
                "branding_custom_css": "",
                "branding_map_tiles": "",
                "matched_domain": brand.domain,
                "ui_footer_links": [],
                "ui_theme": "automatic",
                "ui_icon_catalogs": {},
                "ui_icon_aliases": {},
                "default_locale": "",
                "flags": self.default_flags,
            },
        )

    def test_custom_css(self):
        """Test custom_css"""
        brand = create_test_brand()
        brand.branding_custom_css = """* {
            font-family: "Foo bar";
        }"""
        brand.save()
        res = self.client.get(reverse("authentik_core:if-user"))
        self.assertEqual(res.status_code, 200)
        self.assertIn(brand.branding_custom_css, res.content.decode())

    def test_custom_css_safe_mode(self):
        """Custom CSS is suppressed and the safe-mode class is set for safe-mode sessions"""
        brand = create_test_brand()
        brand.branding_custom_css = """* {
            font-family: "Foo bar";
        }"""
        brand.save()
        session = self.client.session
        session[SESSION_KEY_BRAND_SAFE_MODE] = True
        session.save()
        res = self.client.get(reverse("authentik_core:if-user"))
        self.assertEqual(res.status_code, 200)
        body = res.content.decode()
        self.assertNotIn(brand.branding_custom_css, body)
        self.assertIn("ak-m-safe-mode", body)
        # A banner is surfaced informing the user that branding is suppressed.
        self.assertIn("ak-c-safe-mode", body)
        self.assertIn("Recovery session is active. Custom branding is disabled.", body)

    def test_current_brand_safe_mode(self):
        """Current brand API suppresses custom CSS for safe-mode sessions"""
        brand = create_test_brand()
        brand.branding_custom_css = "* { color: red; }"
        brand.save()
        session = self.client.session
        session[SESSION_KEY_BRAND_SAFE_MODE] = True
        session.save()
        response = loads(self.client.get(reverse("authentik_api:brand-current")).content.decode())
        self.assertEqual(response["branding_custom_css"], "")

    def test_current_brand_icon_settings(self):
        """Current brand API exposes icon catalogs and aliases from brand attributes"""
        brand = create_test_brand()
        brand.attributes = {
            "settings": {
                "icons": {
                    "catalogs": {
                        "fa": "/static/dist/icons/fa.json",
                        "broken": ["not", "a", "url"],
                    },
                    "aliases": {
                        "copy": "fa:clipboard",
                        "broken": {"parent": "fa:copy"},
                    },
                }
            }
        }
        brand.save()
        response = loads(self.client.get(reverse("authentik_api:brand-current")).content.decode())
        self.assertEqual(response["ui_icon_catalogs"], {"fa": "/static/dist/icons/fa.json"})
        self.assertEqual(response["ui_icon_aliases"], {"copy": "fa:clipboard"})

    def test_current_brand_icon_settings_malformed(self):
        """Malformed icon settings are ignored, not an error"""
        brand = create_test_brand()
        for attributes in [
            {"settings": "nope"},
            {"settings": {"icons": None}},
            {"settings": {"icons": {"catalogs": ["fa"], "aliases": "copy"}}},
        ]:
            brand.attributes = attributes
            brand.save()
            response = self.client.get(reverse("authentik_api:brand-current"))
            self.assertEqual(response.status_code, 200)
            body = loads(response.content.decode())
            self.assertEqual(body["ui_icon_catalogs"], {})
            self.assertEqual(body["ui_icon_aliases"], {})

    def test_locale_cookie_wins_over_brand_locale(self):
        """A language picked in the flow's language selector takes precedence over the
        brand's locale"""
        create_test_brand(attributes={"settings": {"locale": "de"}})
        flow = create_test_flow()
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "fr-FR"
        res = self.client.get(reverse("authentik_core:if-flow", kwargs={"flow_slug": flow.slug}))
        self.assertEqual(res.status_code, 200)
        self.assertIn(b'lang="fr"', res.content)
