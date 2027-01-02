"""plex Source tests"""

from unittest.mock import patch

from django.http import HttpRequest, QueryDict
from django.test import TestCase
from django.urls import reverse
from requests.exceptions import RequestException
from requests_mock import Mocker

from authentik.core.models import User
from authentik.core.tests.utils import create_test_flow
from authentik.events.models import Event, EventAction
from authentik.flows.models import FlowDesignation, FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_REDIRECT
from authentik.flows.storage import FlowExecution
from authentik.lib.generators import generate_key
from authentik.sources.plex.models import PlexSource, UserPlexSourceConnection
from authentik.sources.plex.plex import PlexAuth
from authentik.sources.plex.tasks import check_plex_token
from authentik.stages.dummy.models import DummyStage

USER_INFO_RESPONSE = {
    "id": 1234123419,
    "uuid": "qwerqewrqewrqwr",
    "username": "username",
    "title": "title",
    "email": "foo@bar.baz",
}
RESOURCES_RESPONSE = [
    {
        "name": "foo",
        "clientIdentifier": "allowed",
        "provides": "server",
    },
    {
        "name": "foo",
        "clientIdentifier": "denied",
        "provides": "server",
    },
]
FRIENDS_RESPONSE = """<?xml version="1.0" encoding="UTF-8"?>
<MediaContainer size="2">
    <User id="555" title="friend" username="friend" />
    <User title="managed user" />
</MediaContainer>
"""


class TestPlexSource(TestCase):
    """plex Source tests"""

    def setUp(self):
        self.source: PlexSource = PlexSource.objects.create(
            name="test",
            slug="test",
        )

    def test_login_challenge(self):
        """Test login_challenge"""
        ui_login_button = self.source.ui_login_button(None)
        self.assertTrue(ui_login_button.challenge.is_valid(raise_exception=True))

    def test_get_user_info(self):
        """Test get_user_info"""
        token = generate_key()
        api = PlexAuth(self.source, token)
        with Mocker() as mocker:
            mocker.get("https://plex.tv/api/v2/user", json=USER_INFO_RESPONSE)
            self.assertEqual(
                api.get_user_info(),
                (
                    USER_INFO_RESPONSE,
                    1234123419,
                ),
            )
        self.assertEqual(mocker.last_request.headers["X-Plex-Token"], token)
        self.assertNotIn(token, mocker.last_request.url)

    def test_check_server_overlap(self):
        """Test check_server_overlap"""
        token = generate_key()
        api = PlexAuth(self.source, token)
        with Mocker() as mocker:
            mocker.get("https://plex.tv/api/v2/resources", json=RESOURCES_RESPONSE)
            self.assertFalse(api.check_server_overlap())
        self.source.allowed_servers = ["allowed"]
        self.source.save()
        with Mocker() as mocker:
            mocker.get("https://plex.tv/api/v2/resources", json=RESOURCES_RESPONSE)
            self.assertTrue(api.check_server_overlap())

    def test_get_friends(self):
        """Test get_friends"""
        api = PlexAuth(self.source, generate_key())
        with Mocker() as mocker:
            mocker.get("https://plex.tv/api/users/", text=FRIENDS_RESPONSE)
            self.assertEqual(api.get_friends(), [555])

    def test_check_friends_overlap(self):
        """Test check_friends_overlap"""
        api = PlexAuth(self.source, generate_key())
        with Mocker() as mocker:
            mocker.get("https://plex.tv/api/v2/user", json=USER_INFO_RESPONSE)
            mocker.get("https://plex.tv/api/users/", text=FRIENDS_RESPONSE)
            self.assertTrue(api.check_friends_overlap(1234123419))
            self.assertTrue(api.check_friends_overlap(555))
            self.assertFalse(api.check_friends_overlap(999))
        with Mocker() as mocker:
            mocker.get("https://plex.tv/api/v2/user", json=USER_INFO_RESPONSE)
            mocker.get("https://plex.tv/api/users/", status_code=410)
            self.assertFalse(api.check_friends_overlap(555))

    def test_check_task(self):
        """Test token check task"""
        with Mocker() as mocker:
            mocker.get("https://plex.tv/api/v2/user", json=USER_INFO_RESPONSE)
            check_plex_token.send(self.source.pk)
            self.assertFalse(Event.objects.filter(action=EventAction.CONFIGURATION_ERROR).exists())
        with Mocker() as mocker:
            mocker.get("https://plex.tv/api/v2/user", exc=RequestException())
            check_plex_token.send(self.source.pk)
            self.assertTrue(Event.objects.filter(action=EventAction.CONFIGURATION_ERROR).exists())

    def test_user_base_properties(self):
        """Test user base properties"""
        properties = self.source.get_base_user_properties(info=USER_INFO_RESPONSE)
        self.assertEqual(
            properties,
            {
                "username": "username",
                "name": "title",
                "email": "foo@bar.baz",
            },
        )

    def test_group_base_properties(self):
        """Test group base properties"""
        for group_id in ["group 1", "group 2"]:
            properties = self.source.get_base_group_properties(group_id=group_id)
            self.assertEqual(properties, {"name": group_id})


class TestPlexRedeemTokenQuery(TestCase):
    """Redeeming a Plex token should use the query of the tab that sent it"""

    def setUp(self):
        flow = create_test_flow(FlowDesignation.AUTHENTICATION)
        FlowStageBinding.objects.create(
            target=flow, stage=DummyStage.objects.create(name="dummy"), order=0
        )
        self.source = PlexSource.objects.create(
            name="test-redeem",
            slug="test-redeem",
            authentication_flow=flow,
            allow_friends=True,
            plex_token="owner",
        )
        UserPlexSourceConnection.objects.create(
            user=User.objects.create(username="plex-user"),
            source=self.source,
            identifier="1234123419",
            plex_token="token",
        )

    def _redeem(self, body):
        with (
            patch.object(PlexAuth, "get_user_info", return_value=(USER_INFO_RESPONSE, 1234123419)),
            patch.object(PlexAuth, "check_friends_overlap", return_value=True),
            patch.object(PlexAuth, "check_server_overlap", return_value=True),
        ):
            return self.client.post(
                reverse("authentik_api:plexsource-redeem-token") + "?slug=test-redeem",
                data=body,
                content_type="application/json",
            )

    def test_redeem_uses_query_sent_by_tab(self):
        """The tab's own next wins over the next another tab stored in the session"""
        request = HttpRequest()
        request.session = self.client.session
        other_tab = QueryDict(mutable=True)
        other_tab["next"] = "/application/b/"
        FlowExecution(request).query = other_tab
        request.session.save()

        response = self._redeem({"plex_token": "token", "query": "next=/application/a/"})
        self.assertEqual(response.status_code, 200)
        request.session = self.client.session
        plan = FlowExecution(request).plan
        self.assertEqual(plan.context[PLAN_CONTEXT_REDIRECT], "/application/a/")
