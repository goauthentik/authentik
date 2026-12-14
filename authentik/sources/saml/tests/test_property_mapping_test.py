"""Test SAML source property mapping test examples"""

from base64 import b64encode
from http import HTTPStatus
from json import dumps, loads
from unittest.mock import MagicMock, patch

from django.test import TestCase
from django.urls import reverse
from freezegun import freeze_time
from rest_framework.test import APITestCase

from authentik.common.saml.constants import NS_SAML_ASSERTION
from authentik.core.models import Group, User
from authentik.core.tests.utils import RequestFactory, create_test_admin_user, create_test_flow
from authentik.lib.generators import generate_id
from authentik.lib.tests.utils import load_fixture
from authentik.lib.xml import lxml_from_string
from authentik.sources.saml.models import (
    TEST_EXAMPLE_RESPONSE,
    SAMLSource,
    SAMLSourcePropertyMapping,
)
from authentik.sources.saml.processors.response import ResponseProcessor

LOCALS_EXPRESSION = 'return {"attributes": {"ctx": sorted(locals().keys())}}'


@patch(
    "authentik.sources.saml.processors.response.reverse",
    MagicMock(return_value="https://127.0.0.1:9443/source/saml/google/acs/"),
)
class TestPropertyMappingTestExamplesParity(TestCase):
    """The test examples provide exactly the variables the SAML response path provides"""

    @freeze_time("2022-10-14T14:15:00")
    def test_user_parity(self):
        """User example matches the user mapping variables"""
        source = SAMLSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            issuer_override="https://accounts.google.com/o/saml2?idpid=",
            allow_idp_initiated=True,
            pre_authentication_flow=create_test_flow(),
        )
        mapping = SAMLSourcePropertyMapping.objects.create(
            name=generate_id(), expression=LOCALS_EXPRESSION
        )
        source.user_property_mappings.add(mapping)
        request = RequestFactory().post(
            "/",
            data={
                "SAMLResponse": b64encode(
                    load_fixture("fixtures/response_success_groups.xml").encode()
                ).decode()
            },
        )
        parser = ResponseProcessor(source, request)
        parser.parse()
        sfm = parser.prepare_flow_manager()
        visible = set(sfm.user_properties["attributes"]["ctx"])

        examples = [ex for ex in mapping.get_test_examples() if ex.object_type is User]
        self.assertEqual(len(examples), 1)
        for example in examples:
            self.assertEqual(
                set(example.context),
                visible - {"request", "source"} - mapping.test_context_unavailable,
            )

    @freeze_time("2022-10-14T14:15:00")
    def test_group_parity(self):
        """Group example matches the group mapping variables"""
        source = SAMLSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            issuer_override="https://accounts.google.com/o/saml2?idpid=",
            allow_idp_initiated=True,
            pre_authentication_flow=create_test_flow(),
        )
        mapping = SAMLSourcePropertyMapping.objects.create(
            name=generate_id(), expression=LOCALS_EXPRESSION
        )
        source.group_property_mappings.add(mapping)
        request = RequestFactory().post(
            "/",
            data={
                "SAMLResponse": b64encode(
                    load_fixture("fixtures/response_success_groups.xml").encode()
                ).decode()
            },
        )
        parser = ResponseProcessor(source, request)
        parser.parse()
        sfm = parser.prepare_flow_manager()
        self.assertEqual(set(sfm.groups_properties), {"group 1", "group 2"})
        visible = set(sfm.groups_properties["group 1"]["attributes"]["ctx"])

        examples = [ex for ex in mapping.get_test_examples() if ex.object_type is Group]
        self.assertEqual(len(examples), 1)
        for example in examples:
            self.assertEqual(
                set(example.context),
                visible - {"request", "source"} - mapping.test_context_unavailable,
            )

    def test_example_properties(self):
        """The example properties are what the source builds from the example response"""
        source = SAMLSource(name=generate_id(), slug="example-idp")
        mapping = SAMLSourcePropertyMapping(name=generate_id(), expression="return {}")
        root = lxml_from_string(TEST_EXAMPLE_RESPONSE)
        assertion = root.find(f"{{{NS_SAML_ASSERTION}}}Assertion")
        name_id = assertion.find(f"{{{NS_SAML_ASSERTION}}}Subject").find(
            f"{{{NS_SAML_ASSERTION}}}NameID"
        )
        user_properties = source.get_base_user_properties(
            root=root, assertion=assertion, name_id=name_id
        )
        user_properties["path"] = source.get_user_path()
        user_properties["attributes"] = {}
        for example in mapping.get_test_examples():
            with self.subTest(example=str(example.name)):
                # Must be JSON-serializable to be sent by the API
                dumps(example.context)
                if example.object_type is User:
                    self.assertEqual(example.context["properties"], user_properties)
                else:
                    self.assertIn(example.context["group_id"], user_properties["groups"])
                    self.assertEqual(
                        example.context["properties"],
                        {
                            **source.get_base_group_properties(
                                group_id=example.context["group_id"]
                            ),
                            "attributes": {},
                        },
                    )


class TestPropertyMappingTestEndpoint(APITestCase):
    """Test SAML source property mappings with the property mapping test endpoint"""

    def test_examples(self):
        """The test_examples endpoint lists the SAML examples"""
        self.client.force_login(create_test_admin_user())
        mapping = SAMLSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return {}"
        )
        response = self.client.get(
            reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk})
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        body = loads(response.content.decode())
        self.assertEqual([example["name"] for example in body], ["SAML User", "SAML Group"])

    def test_user_example(self):
        """The user example evaluates a mapping reading every variable"""
        self.client.force_login(create_test_admin_user())
        mapping = SAMLSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression="""NS = "urn:oasis:names:tc:SAML:2.0:assertion"
attributes = {}
for attribute in assertion.findall(f".//{{{NS}}}Attribute"):
    values = [value.text for value in attribute.findall(f"{{{NS}}}AttributeValue")]
    attributes[attribute.attrib["Name"]] = values[0] if len(values) == 1 else values
return {
    "username": name_id.text,
    "email": attributes.get("email"),
    "name": f"{properties.get('firstname')} {properties.get('lastname')}",
    "attributes": {
        "issuer": root.find(f"{{{NS}}}Issuer").text,
        "path": source.get_user_path(),
    },
}""",
        )
        source = SAMLSource.objects.create(
            name=generate_id(), slug=generate_id(), pre_authentication_flow=create_test_flow()
        )
        source.user_property_mappings.add(mapping)
        examples = [ex for ex in mapping.get_test_examples() if ex.object_type is User]
        self.assertEqual(len(examples), 1)
        for example in examples:
            response = self.client.post(
                reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                data={"context": example.context},
                format="json",
            )
            self.assertEqual(response.status_code, HTTPStatus.OK)
            body = loads(response.content.decode())
            self.assertTrue(body["successful"], body["result"])
            self.assertEqual(
                loads(body["result"]),
                {
                    "username": "jdoe@example.com",
                    "email": "jdoe@example.com",
                    "name": "Jane Doe",
                    "attributes": {
                        "issuer": "https://idp.example.com/metadata",
                        "path": source.get_user_path(),
                    },
                },
            )

    def test_group_example(self):
        """The group example evaluates a mapping reading every variable"""
        self.client.force_login(create_test_admin_user())
        mapping = SAMLSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression="""NS = "urn:oasis:names:tc:SAML:2.0:assertion"
return {
    "name": f"saml-{group_id}",
    "attributes": {
        "issuer": assertion.find(f"{{{NS}}}Issuer").text,
        "member": name_id.text,
        "response": root.attrib["ID"],
        "original_name": properties["name"],
        "path": source.get_user_path(),
    },
}""",
        )
        examples = [ex for ex in mapping.get_test_examples() if ex.object_type is Group]
        self.assertEqual(len(examples), 1)
        for example in examples:
            response = self.client.post(
                reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                data={"context": example.context},
                format="json",
            )
            self.assertEqual(response.status_code, HTTPStatus.OK)
            body = loads(response.content.decode())
            self.assertTrue(body["successful"], body["result"])
            self.assertEqual(
                loads(body["result"]),
                {
                    "name": "saml-engineering",
                    "attributes": {
                        "issuer": "https://idp.example.com/metadata",
                        "member": "jdoe@example.com",
                        "response": "_8e8dc5f69a98cc4c1ff3427e5ce34606fd672f91e6",
                        "original_name": "engineering",
                        "path": SAMLSource().get_user_path(),
                    },
                },
            )

    def test_explicit_elements(self):
        """`assertion` and `name_id` given as XML are parsed instead of derived"""
        self.client.force_login(create_test_admin_user())
        mapping = SAMLSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression="return {'attributes': {'tag': assertion.tag, 'name_id': name_id.text}}",
        )
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={
                "context": {
                    "root": TEST_EXAMPLE_RESPONSE,
                    "assertion": f'<saml:Assertion xmlns:saml="{NS_SAML_ASSERTION}"/>',
                    "name_id": f'<saml:NameID xmlns:saml="{NS_SAML_ASSERTION}">other</saml:NameID>',
                }
            },
            format="json",
        )
        body = loads(response.content.decode())
        self.assertTrue(body["successful"], body["result"])
        self.assertEqual(
            loads(body["result"]),
            {"attributes": {"tag": f"{{{NS_SAML_ASSERTION}}}Assertion", "name_id": "other"}},
        )

    def test_invalid_xml(self):
        """Invalid XML is reported as a failed test, not a server error"""
        self.client.force_login(create_test_admin_user())
        mapping = SAMLSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return {}"
        )
        for root in [
            "<samlp:Response",
            '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]><foo>&xxe;</foo>',
        ]:
            with self.subTest(root=root):
                response = self.client.post(
                    reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                    data={"context": {"root": root, "assertion": None, "name_id": None}},
                    format="json",
                )
                self.assertEqual(response.status_code, HTTPStatus.OK)
                body = loads(response.content.decode())
                self.assertFalse(body["successful"])
                self.assertIn("'root' is not a valid XML document", body["result"])
                self.assertNotIn("root:", body["result"])

    def test_missing_variable_hint(self):
        """A variable the response provides but the context lacks points to the examples"""
        self.client.force_login(create_test_admin_user())
        mapping = SAMLSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return {'username': name_id.text}"
        )
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={"context": {}},
            format="json",
        )
        body = loads(response.content.decode())
        self.assertFalse(body["successful"])
        self.assertIn("NameError", body["result"])
        self.assertIn(
            "Hint: 'name_id' is provided by the source during a real synchronization or login "
            "and must be set in the context when testing.",
            body["result"],
        )
