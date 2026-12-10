"""Test SCIM source property mapping test examples"""

from http import HTTPStatus
from json import dumps, loads

from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.models import Group, User
from authentik.core.tests.utils import create_test_admin_user
from authentik.lib.generators import generate_id
from authentik.sources.scim.models import (
    SCIMSource,
    SCIMSourceGroup,
    SCIMSourcePropertyMapping,
    SCIMSourceUser,
)
from authentik.sources.scim.views.v2.base import SCIM_CONTENT_TYPE


class TestSCIMPropertyMappingTestExamples(APITestCase):
    """Test that the SCIM example contexts match what the real SCIM path provides"""

    def setUp(self) -> None:
        self.source = SCIMSource.objects.create(name=generate_id(), slug=generate_id())

    def test_examples_json(self):
        """Examples are JSON-serializable and cover users and groups"""
        examples = SCIMSourcePropertyMapping().get_test_examples()
        self.assertEqual({example.object_type for example in examples}, {User, Group})
        for example in examples:
            self.assertEqual(loads(dumps(example.context)), example.context)

    def test_example_properties(self):
        """The example properties are what the source builds from the example data"""
        mapping = SCIMSourcePropertyMapping(name=generate_id(), expression="return {}")
        # Without a source, the examples use the path of a source with the slug "scim"
        self.assertEqual(
            [example.context for example in mapping.get_test_examples()],
            [
                example.context
                for example in mapping.get_test_examples(source=SCIMSource(slug="scim"))
            ],
        )
        for source in [SCIMSource(slug="scim"), self.source]:
            examples = mapping.get_test_examples(source=source)
            self.assertEqual(len(examples), 2)
            for example in examples:
                with self.subTest(source=source.slug, example=str(example.name)):
                    if example.object_type is User:
                        self.assertEqual(
                            example.context["properties"],
                            {
                                **source.get_base_user_properties(data=example.context["data"]),
                                "path": source.get_user_path(),
                                "attributes": {},
                            },
                        )
                    else:
                        self.assertEqual(
                            example.context["properties"],
                            {
                                **source.get_base_group_properties(data=example.context["data"]),
                                "attributes": {},
                            },
                        )

    def test_parity_user(self):
        """User examples provide exactly the variables the SCIM users endpoint provides"""
        mapping = SCIMSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression='return {"attributes": {"ctx": sorted(locals().keys())}}',
        )
        self.source.user_property_mappings.set([mapping])
        examples = [
            example
            for example in mapping.get_test_examples(source=self.source)
            if example.object_type is User
        ]
        self.assertTrue(examples)
        for example in examples:
            response = self.client.post(
                reverse(
                    "authentik_sources_scim:v2-users",
                    kwargs={"source_slug": self.source.slug},
                ),
                data=dumps(example.context["data"]),
                content_type=SCIM_CONTENT_TYPE,
                HTTP_AUTHORIZATION=f"Bearer {self.source.token.key}",
            )
            self.assertEqual(response.status_code, HTTPStatus.CREATED, response.content)
            connection = SCIMSourceUser.objects.get(
                source=self.source, external_id=example.context["data"]["externalId"]
            )
            visible = set(connection.user.attributes["ctx"])
            self.assertEqual(
                set(example.context),
                visible - {"request", "source"} - mapping.test_context_unavailable,
            )

    def test_parity_group(self):
        """Group examples provide exactly the variables the SCIM groups endpoint provides"""
        mapping = SCIMSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression='return {"attributes": {"ctx": sorted(locals().keys())}}',
        )
        self.source.group_property_mappings.set([mapping])
        examples = [
            example
            for example in mapping.get_test_examples(source=self.source)
            if example.object_type is Group
        ]
        self.assertTrue(examples)
        for example in examples:
            response = self.client.post(
                reverse(
                    "authentik_sources_scim:v2-groups",
                    kwargs={"source_slug": self.source.slug},
                ),
                data=dumps(example.context["data"]),
                content_type=SCIM_CONTENT_TYPE,
                HTTP_AUTHORIZATION=f"Bearer {self.source.token.key}",
            )
            self.assertEqual(response.status_code, HTTPStatus.CREATED, response.content)
            connection = SCIMSourceGroup.objects.get(
                source=self.source, external_id=example.context["data"]["externalId"]
            )
            visible = set(connection.group.attributes["ctx"])
            self.assertEqual(
                set(example.context),
                visible - {"request", "source"} - mapping.test_context_unavailable,
            )

    def test_endpoint_examples(self):
        """Every example evaluates successfully in the property mapping test endpoint"""
        self.client.force_login(create_test_admin_user())
        mapping = SCIMSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression="""return {
                "attributes": {
                    "display_name": data.get("displayName"),
                    "name": properties.get("name"),
                    "source": source.slug,
                }
            }""",
        )
        self.source.user_property_mappings.set([mapping])
        examples = mapping.get_test_examples()
        self.assertTrue(examples)
        for example in examples:
            response = self.client.post(
                reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                data={"context": example.context},
                format="json",
            )
            self.assertEqual(response.status_code, HTTPStatus.OK)
            body = loads(response.content)
            self.assertTrue(body["successful"], body["result"])
            self.assertEqual(
                loads(body["result"]),
                {
                    "attributes": {
                        "display_name": example.context["data"]["displayName"],
                        "name": example.context["properties"]["name"],
                        "source": self.source.slug,
                    }
                },
            )

    def test_endpoint_missing_data(self):
        """Testing without `data` fails with a hint pointing to the example contexts"""
        self.client.force_login(create_test_admin_user())
        mapping = SCIMSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression='return {"attributes": {"title": data.get("title")}}',
        )
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={"context": {}},
            format="json",
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        body = loads(response.content)
        self.assertFalse(body["successful"])
        self.assertIn("NameError", body["result"])
        self.assertIn("Hint: 'data'", body["result"])

    def test_endpoint_test_examples(self):
        """The test examples endpoint lists the SCIM examples"""
        self.client.force_login(create_test_admin_user())
        mapping = SCIMSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression="return {}",
        )
        response = self.client.get(
            reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk}),
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertEqual(
            loads(response.content),
            [
                {"name": str(example.name), "context": example.context}
                for example in mapping.get_test_examples()
            ],
        )
