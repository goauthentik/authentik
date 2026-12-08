"""Sentry event scrubbing"""

from django.test import SimpleTestCase

from authentik.lib.tracing.sentry import _event_scrubber


class TestSentryScrubber(SimpleTestCase):
    def test_proxy_secret_scrubbed(self):
        """The mTLS proxy secret never reaches Sentry, even when PII is sent."""
        for send_pii in (False, True):
            with self.subTest(send_pii=send_pii):
                event = {
                    "request": {
                        "headers": {
                            "X-Authentik-Proxy-Secret": "proxy-secret",
                            "Authorization": "Bearer token",
                            "Accept": "application/json",
                        }
                    }
                }
                _event_scrubber(send_pii).scrub_event(event)
                headers = event["request"]["headers"]
                self.assertNotIn("proxy-secret", str(headers["X-Authentik-Proxy-Secret"]))
                self.assertNotIn("token", str(headers["Authorization"]))
                self.assertEqual(headers["Accept"], "application/json")
