"""Test the OAuth source property mapping test examples"""

from http import HTTPStatus
from json import dumps, loads
from unittest.mock import patch

from django.http import HttpResponse
from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.models import Group, User
from authentik.core.tests.utils import RequestFactory, create_test_admin_user
from authentik.lib.generators import generate_id
from authentik.sources.oauth.models import OAuthSource, OAuthSourcePropertyMapping
from authentik.sources.oauth.types.registry import RequestKind, registry
from authentik.sources.oauth.views.callback import OAuthSourceFlowManager

LOCALS_EXPRESSION = 'return {"attributes": {"ctx": sorted(locals().keys())}}'


class TestOAuthPropertyMappingExamples(APITestCase):
    """Test the OAuth source property mapping test examples"""

    def test_example_properties(self):
        """The example properties are what an OpenID Connect source builds from the example
        info, and examples are JSON-serializable"""
        source = OAuthSource(name=generate_id(), slug="example", provider_type="openidconnect")
        examples = OAuthSourcePropertyMapping().get_test_examples()
        self.assertEqual({example.object_type for example in examples}, {User, Group})
        for example in examples:
            with self.subTest(example=str(example.name)):
                # Must be JSON-serializable to be sent by the API
                dumps(example.context)
                info = example.context["info"]
                if example.object_type is User:
                    self.assertEqual(
                        example.context["properties"],
                        {
                            **source.get_base_user_properties(info=info),
                            "path": source.get_user_path(),
                            "attributes": {},
                        },
                    )
                else:
                    self.assertIn(example.context["group_id"], info["groups"])
                    self.assertEqual(
                        example.context["properties"],
                        {
                            **source.get_base_group_properties(
                                info=info, group_id=example.context["group_id"]
                            ),
                            "attributes": {},
                        },
                    )

    def test_examples_parity(self):
        """Example contexts provide exactly the variables the real login callback provides"""
        source = OAuthSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            provider_type="openidconnect",
            authorization_url="",
            access_token_url="http://mock/token",
            profile_url="http://mock/userinfo",
            consumer_key=generate_id(),
        )
        source.user_property_mappings.add(
            OAuthSourcePropertyMapping.objects.create(
                name=generate_id(), expression=LOCALS_EXPRESSION
            )
        )
        source.group_property_mappings.add(
            OAuthSourcePropertyMapping.objects.create(
                name=generate_id(), expression=LOCALS_EXPRESSION
            )
        )
        examples = OAuthSourcePropertyMapping().get_test_examples()
        user_example = next(example for example in examples if example.object_type is User)

        view = registry.find("openidconnect", kind=RequestKind.CALLBACK)(
            request=RequestFactory().get("/")
        )
        view.source = source
        view.token = user_example.context["token"]
        client = view.get_client(source)
        with (
            patch.object(client, "get_profile_info", return_value=user_example.context["info"]),
            patch.object(
                OAuthSourceFlowManager,
                "get_flow",
                autospec=True,
                return_value=HttpResponse(),
            ) as get_flow,
        ):
            view.redirect_flow_manager(client)
        flow_manager: OAuthSourceFlowManager = get_flow.call_args.args[0]

        self.assertEqual(
            set(flow_manager.groups_properties.keys()), set(user_example.context["info"]["groups"])
        )
        group_visible = {
            frozenset(group_properties["attributes"]["ctx"])
            for group_properties in flow_manager.groups_properties.values()
        }
        self.assertEqual(len(group_visible), 1)
        visible = {
            User: set(flow_manager.user_properties["attributes"]["ctx"]),
            Group: set(group_visible.pop()),
        }
        self.assertIn("client", visible[User])
        self.assertIn("group_id", visible[Group])
        for example in examples:
            with self.subTest(example=str(example.name)):
                self.assertEqual(
                    set(example.context),
                    visible[example.object_type]
                    - {"request", "source"}
                    - OAuthSourcePropertyMapping.test_context_unavailable,
                )

    def test_examples_endpoint(self):
        """Every example context evaluates successfully in the test endpoint"""
        self.client.force_login(create_test_admin_user())
        expressions = {
            User: """return {
                "username": properties["username"],
                "path": source.get_user_path(),
                "attributes": {
                    "email_verified": info["email_verified"],
                    "scope": token["scope"].split(),
                },
            }""",
            Group: """return {
                "name": group_id.title(),
                "attributes": {"issuer": info["iss"], "base_name": properties["name"]},
            }""",
        }
        expected = {
            User: {
                "username": "jane.doe",
                # Not attached to a source, so tested with an unsaved default source
                "path": OAuthSource().get_user_path(),
                "attributes": {
                    "email_verified": True,
                    "scope": ["openid", "email", "profile"],
                },
            },
            Group: {
                "name": "Engineering",
                "attributes": {"issuer": "https://idp.example.com", "base_name": "engineering"},
            },
        }
        for example in OAuthSourcePropertyMapping().get_test_examples():
            with self.subTest(example=str(example.name)):
                mapping = OAuthSourcePropertyMapping.objects.create(
                    name=generate_id(), expression=expressions[example.object_type]
                )
                response = self.client.post(
                    reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                    data={"context": example.context},
                    format="json",
                )
                self.assertEqual(response.status_code, HTTPStatus.OK)
                body = loads(response.content.decode())
                self.assertTrue(body["successful"], body["result"])
                self.assertEqual(loads(body["result"]), expected[example.object_type])

    def test_examples_endpoint_client_hint(self):
        """Using `client` explains that it is only available during a real login"""
        self.client.force_login(create_test_admin_user())
        mapping = OAuthSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return client.do_request('get', 'http://mock')"
        )
        example = OAuthSourcePropertyMapping().get_test_examples()[0]
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={"context": example.context},
            format="json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        body = loads(response.content.decode())
        self.assertFalse(body["successful"])
        self.assertIn(
            "'client' is only available during a real synchronization or login", body["result"]
        )
