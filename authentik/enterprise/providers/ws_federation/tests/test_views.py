"""WS-Federation provider view tests"""

from urllib.parse import urlencode

from django.test import TestCase
from django.urls import reverse

from authentik.core.models import Application
from authentik.core.tests.utils import create_test_admin_user, create_test_cert, create_test_flow
from authentik.enterprise.providers.ws_federation.models import WSFederationProvider
from authentik.enterprise.providers.ws_federation.processors.constants import (
    WS_FED_ACTION_SIGN_IN,
    WS_FED_POST_KEY_RESULT,
)
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id


class TestWSFedViews(TestCase):
    """WS-Federation provider view tests"""

    def setUp(self):
        self.flow = create_test_flow()
        self.provider = WSFederationProvider.objects.create(
            name=generate_id(),
            authorization_flow=self.flow,
            signing_kp=create_test_cert(),
            acs_url="https://t.goauthentik.io",
            audience=generate_id(),
        )
        self.app = Application.objects.create(
            name=generate_id(), slug=generate_id(), provider=self.provider
        )
        self.user = create_test_admin_user()
        self.client.force_login(self.user)

    def sign_in(self):
        return self.client.get(
            reverse("authentik_providers_ws_federation:wsfed")
            + "?"
            + urlencode({"wa": WS_FED_ACTION_SIGN_IN, "wtrealm": self.provider.audience})
        )

    def test_sign_in_authorize_event(self):
        """A WS-Federation sign-in creates an authorize_application event"""
        response = self.sign_in()
        self.assertEqual(response.status_code, 302)
        self.assertFalse(Event.objects.filter(action=EventAction.AUTHORIZE_APPLICATION).exists())

        challenge = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": self.flow.slug})
        ).json()
        self.assertEqual(challenge["component"], "ak-stage-autosubmit")
        self.assertEqual(challenge["url"], self.provider.acs_url)
        self.assertIn(WS_FED_POST_KEY_RESULT, challenge["attrs"])

        events = Event.objects.filter(action=EventAction.AUTHORIZE_APPLICATION)
        self.assertEqual(events.count(), 1)
        event = events.first()
        self.assertEqual(event.user["pk"], self.user.pk)
        self.assertIn("http_request", event.context)
        self.assertEqual(event.context["authorized_application"]["pk"], self.app.pk.hex)
        self.assertEqual(event.context["flow"], self.flow.pk.hex)
        self.assertNotIn(WS_FED_POST_KEY_RESULT, event.context)
