"""plex Source tests"""

from http import HTTPStatus
from json import dumps, loads

from django.test import TestCase
from django.urls import reverse
from requests.exceptions import RequestException
from requests_mock import Mocker
from rest_framework.test import APITestCase

from authentik.core.models import Group, User
from authentik.core.sources.flow_manager import PLAN_CONTEXT_SOURCE_GROUPS
from authentik.core.tests.utils import create_test_admin_user, create_test_flow
from authentik.events.models import Event, EventAction
from authentik.flows.planner import FlowPlan
from authentik.flows.views.executor import SESSION_KEY_PLAN
from authentik.lib.generators import generate_id, generate_key
from authentik.sources.plex.models import PlexSource, PlexSourcePropertyMapping
from authentik.sources.plex.plex import PlexAuth
from authentik.sources.plex.tasks import check_plex_token
from authentik.stages.prompt.stage import PLAN_CONTEXT_PROMPT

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


class TestPlexSourcePropertyMappingTest(APITestCase):
    """Test the property mapping test examples of plex sources"""

    def test_examples_match_real_path(self):
        """The examples contain exactly the variables and properties a real login provides"""
        user_mapping = PlexSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression=(
                'return {"groups": ["plex-users"], "attributes": {'
                '"ctx": sorted(locals().keys()), '
                '"properties": {k: v for k, v in properties.items() if k != "attributes"}}}'
            ),
        )
        group_mapping = PlexSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression=(
                'return {"attributes": {"ctx": sorted(locals().keys()), '
                '"properties": {k: v for k, v in properties.items() if k != "attributes"}}}'
            ),
        )
        source = PlexSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            enrollment_flow=create_test_flow(),
            allow_friends=False,
            allowed_servers=["allowed"],
        )
        source.user_property_mappings.add(user_mapping)
        source.group_property_mappings.add(group_mapping)
        examples = {
            example.object_type: example
            for example in user_mapping.get_test_examples(source=source)
        }
        self.assertEqual(set(examples), {User, Group})
        self.assertEqual(examples[User].context["info"], examples[Group].context["info"])
        self.assertEqual(examples[Group].context["group_id"], "plex-users")
        with Mocker() as mocker:
            # Log in with the example's user info, plus the token plex.tv returns
            mocker.get(
                "https://plex.tv/api/v2/user",
                json={**examples[User].context["info"], "authToken": generate_key()},
            )
            mocker.get("https://plex.tv/api/v2/resources", json=RESOURCES_RESPONSE)
            response = self.client.post(
                reverse("authentik_api:plexsource-redeem-token") + f"?slug={source.slug}",
                data={"plex_token": generate_key()},
                format="json",
            )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        plan: FlowPlan = self.client.session[SESSION_KEY_PLAN]
        visible = {
            User: plan.context[PLAN_CONTEXT_PROMPT]["attributes"],
            Group: plan.context[PLAN_CONTEXT_SOURCE_GROUPS]["plex-users"]["attributes"],
        }
        self.assertIn("auth_api", visible[User]["ctx"])
        for object_type, example in examples.items():
            with self.subTest(example=str(example.name)):
                self.assertEqual(
                    set(example.context),
                    set(visible[object_type]["ctx"])
                    - {"request", "source"}
                    - PlexSourcePropertyMapping.test_context_unavailable,
                )
                self.assertEqual(
                    example.context["properties"],
                    {**visible[object_type]["properties"], "attributes": {}},
                )
                self.assertNotIn("authToken", dumps(example.context))

    def test_example_properties(self):
        """The example properties are the base properties the source derives from the
        example's info, using the user path of the source the mapping is tested with"""
        mapping = PlexSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return {}"
        )
        source = PlexSource(slug=generate_id(), user_path_template="custom/%(slug)s")
        for test_source, path in (
            (source, f"custom/{source.slug}"),
            (PlexSource(), "goauthentik.io/sources/plex"),
            (None, "goauthentik.io/sources/plex"),
        ):
            examples = {
                example.object_type: example.context
                for example in mapping.get_test_examples(source=test_source)
            }
            self.assertEqual(
                examples[User]["properties"],
                {
                    **source.get_base_user_properties(info=examples[User]["info"]),
                    "path": path,
                    "attributes": {},
                },
            )
            self.assertEqual(
                examples[Group]["properties"],
                {
                    **source.get_base_group_properties(group_id=examples[Group]["group_id"]),
                    "attributes": {},
                },
            )

    def test_examples_endpoint(self):
        """Every example evaluates with the test endpoint to the expected result"""
        self.client.force_login(create_test_admin_user())
        mappings = {
            User: PlexSourcePropertyMapping.objects.create(
                name=generate_id(),
                expression=(
                    'return {"username": info["username"], "attributes": {'
                    '"plex_id": info["id"], "name": properties["name"], '
                    '"path": properties["path"], "source_path": source.get_user_path()}}'
                ),
            ),
            Group: PlexSourcePropertyMapping.objects.create(
                name=generate_id(),
                expression=(
                    'return {"name": group_id, "attributes": {'
                    '"plex_id": info["id"], "name": properties["name"], '
                    '"source": source.slug}}'
                ),
            ),
        }
        source = PlexSource.objects.create(name=generate_id(), slug=generate_id())
        source.user_property_mappings.add(mappings[User])
        source.group_property_mappings.add(mappings[Group])
        expected = {
            User: {
                "username": "jdoe",
                "attributes": {
                    "plex_id": 1234123419,
                    "name": "Jane Doe",
                    "path": f"goauthentik.io/sources/{source.slug}",
                    "source_path": f"goauthentik.io/sources/{source.slug}",
                },
            },
            Group: {
                "name": "plex-users",
                "attributes": {"plex_id": 1234123419, "name": "plex-users", "source": source.slug},
            },
        }
        for example in mappings[User].get_test_examples(source=source):
            with self.subTest(example=str(example.name)):
                mapping = mappings[example.object_type]
                response = self.client.post(
                    reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                    data={"context": loads(dumps(example.context))},
                    format="json",
                )
                self.assertEqual(response.status_code, HTTPStatus.OK)
                body = loads(response.content.decode())
                self.assertTrue(body["successful"], body["result"])
                self.assertEqual(loads(body["result"]), expected[example.object_type])

    def test_auth_api_hint(self):
        """Using `auth_api` when testing explains that it is only available during a login"""
        self.client.force_login(create_test_admin_user())
        mapping = PlexSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression='return {"attributes": {"servers": auth_api.get_resources()}}',
        )
        example = mapping.get_test_examples()[0]
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={"context": example.context},
            format="json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        body = loads(response.content.decode())
        self.assertFalse(body["successful"])
        self.assertIn("NameError", body["result"])
        self.assertIn(
            "Hint: 'auth_api' is only available during a real synchronization or login and "
            "cannot be provided when testing.",
            body["result"],
        )
