"""Test URL utils"""

from django.test import SimpleTestCase

from authentik.lib.utils.urls import is_url_absolute


class TestIsURLAbsolute(SimpleTestCase):
    """Test is_url_absolute"""

    def test_same_host(self):
        """Paths and view names stay on this host"""
        for url in [
            "/if/user/",
            "/application/o/authorize/?redirect_uri=https://example.org/",
            "authentik_core:root-redirect",
        ]:
            with self.subTest(url=url):
                self.assertFalse(is_url_absolute(url))

    def test_other_host(self):
        """URLs a browser opens on another host, including ones urlparse finds no host in"""
        for url in [
            "https://example.org/",
            "//example.org/",
            "https:///example.org/",
            "/\\example.org/",
            "\\\\example.org/",
            "javascript:alert(1)",
        ]:
            with self.subTest(url=url):
                self.assertTrue(is_url_absolute(url))
