"""Test the context of the property mapping test endpoint"""

from http import HTTPStatus
from json import loads
from unittest.mock import patch

from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.api.property_mappings import (
    RESERVED_TEST_CONTEXT_KEYS,
    PropertyMappingViewSet,
)
from authentik.core.models import Group, PropertyMapping, PropertyMappingTestExample, User
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.lib.generators import generate_id
from authentik.providers.oauth2.models import ScopeMapping
from authentik.sources.ldap.models import LDAPSource, LDAPSourcePropertyMapping

SOURCE_EXPRESSION = """return {
    "attributes": {
        "slug": source.slug,
        "name": source.name,
        "path": source.get_user_path(),
        "properties": properties,
    }
}"""


class TestPropertyMappingTestExamples(APITestCase):
    """Test the property mapping test_examples endpoint"""

    def test_examples_empty(self):
        """A plain property mapping has no examples"""
        self.client.force_login(create_test_admin_user())
        mapping = PropertyMapping.objects.create(name=generate_id(), expression="return {}")
        response = self.client.get(
            reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk})
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertJSONEqual(response.content.decode(), [])

    def test_examples(self):
        """Examples are serialized with name and context only"""
        self.client.force_login(create_test_admin_user())
        mapping = PropertyMapping.objects.create(name=generate_id(), expression="return {}")
        examples = [
            PropertyMappingTestExample(
                name="Example User", context={"data": {"userName": "jdoe"}}, object_type=User
            )
        ]
        with patch.object(PropertyMapping, "get_test_examples", return_value=examples):
            response = self.client.get(
                reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk})
            )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertJSONEqual(
            response.content.decode(),
            [{"name": "Example User", "context": {"data": {"userName": "jdoe"}}}],
        )

    def test_examples_source(self):
        """Examples of a source mapping get the source the test endpoint injects,
        other mappings get none"""
        self.client.force_login(create_test_admin_user())
        mapping = LDAPSourcePropertyMapping.objects.create(name=generate_id(), expression="")
        source = LDAPSource.objects.create(name=generate_id(), slug=generate_id())
        source.user_property_mappings.add(mapping)
        url = reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk})
        with patch.object(
            LDAPSourcePropertyMapping, "get_test_examples", return_value=[]
        ) as get_test_examples:
            self.assertEqual(self.client.get(url).status_code, HTTPStatus.OK)
        get_test_examples.assert_called_once_with(source=source)

        mapping = PropertyMapping.objects.create(name=generate_id(), expression="")
        url = reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk})
        with patch.object(
            PropertyMapping, "get_test_examples", return_value=[]
        ) as get_test_examples:
            self.assertEqual(self.client.get(url).status_code, HTTPStatus.OK)
        get_test_examples.assert_called_once_with(source=None)

    def test_examples_denied(self):
        """Examples require the view permission on the mapping"""
        user = create_test_user()
        self.client.force_login(user)
        mapping = ScopeMapping.objects.create(
            name=generate_id(), scope_name=generate_id(), expression="return {}"
        )
        url = reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk})
        self.assertEqual(self.client.get(url).status_code, HTTPStatus.FORBIDDEN)
        user.assign_perms_to_managed_role("authentik_core.view_propertymapping")
        self.assertEqual(self.client.get(url).status_code, HTTPStatus.OK)


class TestPropertyMappingTestContext(APITestCase):
    """Test the context the property mapping test endpoint evaluates with"""

    def test_context_not_mutated(self):
        """The validated context is copied, not mutated"""
        self.client.force_login(create_test_admin_user())
        mapping = PropertyMapping.objects.create(name=generate_id(), expression="return foo")
        context = {"foo": "bar"}
        with patch.object(
            PropertyMappingViewSet.PropertyMappingTestSerializer,
            "validate_context",
            return_value=context,
        ):
            response = self.client.post(
                reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                data={"context": context},
                format="json",
            )
        self.assertJSONEqual(response.content.decode(), {"result": '"bar"', "successful": True})
        self.assertEqual(context, {"foo": "bar"})

    def test_reserved_context_keys(self):
        """Keys which collide with evaluate() arguments are rejected, not a server error"""
        self.client.force_login(create_test_admin_user())
        mapping = PropertyMapping.objects.create(name=generate_id(), expression="return {}")
        for key in sorted(RESERVED_TEST_CONTEXT_KEYS):
            with self.subTest(key=key):
                response = self.client.post(
                    reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                    data={"context": {key: True}},
                    format="json",
                )
                self.assertEqual(response.status_code, HTTPStatus.BAD_REQUEST)
                self.assertIn("context", loads(response.content.decode()))

    def test_non_source_mapping(self):
        """Mappings which are not source mappings get neither source nor properties"""
        self.client.force_login(create_test_admin_user())
        for mapping in [
            PropertyMapping.objects.create(
                name=generate_id(), expression="return sorted(locals().keys())"
            ),
            ScopeMapping.objects.create(
                name=generate_id(),
                scope_name=generate_id(),
                expression="return {'names': sorted(locals().keys())}",
            ),
        ]:
            with self.subTest(mapping=mapping):
                response = self.client.post(
                    reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                    data={"context": {"foo": "bar"}},
                    format="json",
                )
                body = loads(response.content.decode())
                self.assertTrue(body["successful"])
                result = str(loads(body["result"]))
                self.assertIn("foo", result)
                self.assertNotIn("source", result)
                self.assertNotIn("properties", result)

    def test_source_mapping_attached(self):
        """The first attached source (by name) is injected for an admin"""
        self.client.force_login(create_test_admin_user())
        mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression=SOURCE_EXPRESSION
        )
        second = LDAPSource.objects.create(name=f"b-{generate_id()}", slug=generate_id())
        second.user_property_mappings.add(mapping)
        first = LDAPSource.objects.create(name=f"a-{generate_id()}", slug=generate_id())
        first.group_property_mappings.add(mapping)
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={"context": {"ldap": {}, "dn": "cn=jdoe,dc=example,dc=com"}},
            format="json",
        )
        body = loads(response.content.decode())
        self.assertTrue(body["successful"], body["result"])
        self.assertEqual(
            loads(body["result"]),
            {
                "attributes": {
                    "slug": first.slug,
                    "name": first.name,
                    "path": first.get_user_path(),
                    "properties": {"attributes": {}},
                }
            },
        )

    def test_source_mapping_not_attached(self):
        """An unsaved default source is injected when no source uses the mapping"""
        self.client.force_login(create_test_admin_user())
        mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression=SOURCE_EXPRESSION
        )
        LDAPSource.objects.create(name=generate_id(), slug=generate_id())
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={"context": {"ldap": {}, "dn": "cn=jdoe,dc=example,dc=com"}},
            format="json",
        )
        body = loads(response.content.decode())
        self.assertTrue(body["successful"], body["result"])
        self.assertEqual(
            loads(body["result"]),
            {
                "attributes": {
                    "slug": "",
                    "name": "",
                    "path": LDAPSource().get_user_path(),
                    "properties": {"attributes": {}},
                }
            },
        )

    def test_source_mapping_not_viewable(self):
        """A source the user cannot view is never injected"""
        user = create_test_user()
        user.assign_perms_to_managed_role(
            ["authentik_core.view_propertymapping", "authentik_core.add_propertymapping"]
        )
        self.client.force_login(user)
        mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression=SOURCE_EXPRESSION
        )
        source = LDAPSource.objects.create(name=generate_id(), slug=generate_id())
        source.user_property_mappings.add(mapping)
        url = reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk})
        data = {"context": {"ldap": {}, "dn": "cn=jdoe,dc=example,dc=com"}}

        body = loads(self.client.post(url, data=data, format="json").content.decode())
        self.assertTrue(body["successful"], body["result"])
        self.assertEqual(loads(body["result"])["attributes"]["slug"], "")
        self.assertNotIn(source.slug, body["result"])
        self.assertNotIn(source.name, body["result"])

        user.assign_perms_to_managed_role("authentik_sources_ldap.view_ldapsource", source)
        body = loads(self.client.post(url, data=data, format="json").content.decode())
        self.assertTrue(body["successful"], body["result"])
        self.assertEqual(loads(body["result"])["attributes"]["slug"], source.slug)

    def test_skip_object(self):
        """SkipObject is reported as a skipped object, not as a failure"""
        self.client.force_login(create_test_admin_user())
        for mapping, context in [
            (PropertyMapping.objects.create(name=generate_id(), expression="raise SkipObject"), {}),
            (
                LDAPSourcePropertyMapping.objects.create(
                    name=generate_id(), expression="raise SkipObject"
                ),
                {"ldap": {}, "dn": "cn=jdoe,dc=example,dc=com"},
            ),
        ]:
            with self.subTest(mapping=mapping):
                response = self.client.post(
                    reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                    data={"context": context},
                    format="json",
                )
                self.assertEqual(response.status_code, HTTPStatus.OK)
                self.assertJSONEqual(
                    response.content.decode(),
                    {
                        "result": (
                            "SkipObject raised: this object would be skipped during a real "
                            "synchronization or login."
                        ),
                        "successful": True,
                    },
                )

    def test_source_mapping_context_source_kept(self):
        """A source and properties set in the context are not replaced"""
        self.client.force_login(create_test_admin_user())
        mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return {'source': source, 'properties': properties}"
        )
        source = LDAPSource.objects.create(name=generate_id(), slug=generate_id())
        source.user_property_mappings.add(mapping)
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={"context": {"ldap": {}, "source": "foo", "properties": {"name": "bar"}}},
            format="json",
        )
        body = loads(response.content.decode())
        self.assertTrue(body["successful"], body["result"])
        self.assertEqual(loads(body["result"]), {"source": "foo", "properties": {"name": "bar"}})


class TestPropertyMappingTestHints(APITestCase):
    """Test hints for variables missing when testing a property mapping"""

    def setUp(self) -> None:
        super().setUp()
        self.client.force_login(create_test_admin_user())

    def test_hint_example_variable(self):
        """A variable from the examples must be set in the context"""
        mapping = PropertyMapping.objects.create(name=generate_id(), expression="return data")
        examples = [PropertyMappingTestExample(name="Example", context={"data": {}})]
        with patch.object(PropertyMapping, "get_test_examples", return_value=examples):
            response = self.client.post(
                reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            )
        body = loads(response.content.decode())
        self.assertFalse(body["successful"])
        self.assertIn("NameError: name 'data' is not defined", body["result"])
        self.assertIn(
            "Hint: 'data' is provided by the source during a real synchronization or login and "
            "must be set in the context when testing.",
            body["result"],
        )
        self.assertLess(body["result"].index("NameError"), body["result"].index("Hint"))

    def test_hint_unavailable_variable(self):
        """A variable which can't be expressed in JSON is explained"""
        mapping = PropertyMapping.objects.create(name=generate_id(), expression="return client")
        with patch.object(PropertyMapping, "test_context_unavailable", frozenset(["client"])):
            response = self.client.post(
                reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            )
        body = loads(response.content.decode())
        self.assertFalse(body["successful"])
        self.assertIn("NameError: name 'client' is not defined", body["result"])
        self.assertIn(
            "Hint: 'client' is only available during a real synchronization or login and "
            "cannot be provided when testing.",
            body["result"],
        )

    def test_hint_source_variable(self):
        """Source mappings expect the variables of their examples"""
        mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return {'dn': dn}"
        )
        examples = [PropertyMappingTestExample(name="Example", context={"ldap": {}, "dn": ""})]
        with patch.object(LDAPSourcePropertyMapping, "get_test_examples", return_value=examples):
            response = self.client.post(
                reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                data={"context": {"ldap": {}}},
                format="json",
            )
        body = loads(response.content.decode())
        self.assertFalse(body["successful"])
        self.assertIn(
            "Hint: 'dn' is provided by the source during a real synchronization or login",
            body["result"],
        )

    def test_hint_user(self):
        """A missing user or group asks to select one, except for source mappings,
        which never get a user or group during a real synchronization or login"""
        for name in ["user", "group"]:
            with self.subTest(name=name, mapping="plain"):
                mapping = PropertyMapping.objects.create(
                    name=generate_id(), expression=f"return {name}.name"
                )
                response = self.client.post(
                    reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                )
                body = loads(response.content.decode())
                self.assertFalse(body["successful"])
                self.assertIn(
                    f"Hint: '{name}' is only defined when a {name} is selected", body["result"]
                )
            with self.subTest(name=name, mapping="source"):
                mapping = LDAPSourcePropertyMapping.objects.create(
                    name=generate_id(), expression=f"return {name}.name"
                )
                response = self.client.post(
                    reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                    data={"context": {"ldap": {}, "dn": "cn=jdoe,dc=example,dc=com"}},
                    format="json",
                )
                body = loads(response.content.decode())
                self.assertFalse(body["successful"])
                self.assertIn(f"NameError: name '{name}' is not defined", body["result"])
                self.assertIn(
                    f"Hint: '{name}' is not available to source property mappings during a "
                    "real synchronization or login.",
                    body["result"],
                )
                self.assertNotIn("is selected", body["result"])

    def test_no_hint_with_group(self):
        """A selected group is defined, so there's nothing to hint"""
        mapping = PropertyMapping.objects.create(name=generate_id(), expression="return group.name")
        group = Group.objects.create(name=generate_id())
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={"group": group.pk},
        )
        self.assertJSONEqual(
            response.content.decode(), {"result": f'"{group.name}"', "successful": True}
        )

    def test_no_hint_unknown_variable(self):
        """An unknown variable gets no hint"""
        mapping = PropertyMapping.objects.create(name=generate_id(), expression="return foo")
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
        )
        body = loads(response.content.decode())
        self.assertFalse(body["successful"])
        self.assertIn("NameError: name 'foo' is not defined", body["result"])
        self.assertNotIn("Hint", body["result"])
