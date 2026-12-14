"""LDAP property mapping test examples"""

from http import HTTPStatus
from json import dumps, loads
from unittest.mock import MagicMock, patch

from django.urls import reverse
from ldap3.utils.ciDict import CaseInsensitiveDict
from rest_framework.test import APITestCase

from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Group, User
from authentik.core.sources.mapper import SourceMapper
from authentik.core.tests.utils import create_test_admin_user
from authentik.lib.generators import generate_id, generate_key
from authentik.sources.ldap.models import LDAPSource, LDAPSourcePropertyMapping
from authentik.sources.ldap.sync.groups import GroupLDAPSynchronizer
from authentik.sources.ldap.sync.users import UserLDAPSynchronizer
from authentik.sources.ldap.tests.mock_ad import mock_ad_connection
from authentik.sources.ldap.tests.mock_slapd import mock_slapd_connection
from authentik.tasks.models import Task

# `locals()` inside the compiled expression are exactly the variables it can use
LOCALS_EXPRESSION = 'return {"attributes": {"ctx": sorted(locals().keys())}}'


class TestLDAPPropertyMappingExamples(APITestCase):
    """Test LDAP property mapping test examples"""

    def test_examples(self):
        """Examples are JSON-serializable and served by the test_examples endpoint"""
        self.client.force_login(create_test_admin_user())
        mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return {}"
        )
        examples = mapping.get_test_examples()
        for example in examples:
            dumps(example.context)
        response = self.client.get(
            reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk})
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        self.assertJSONEqual(
            response.content.decode(),
            [{"name": str(example.name), "context": example.context} for example in examples],
        )
        self.assertEqual(
            [str(example.name) for example in examples],
            [
                "Active Directory User",
                "Active Directory Group",
                "OpenLDAP User",
                "OpenLDAP Group",
            ],
        )
        # Once the mapping is used by a source, the examples are built for that source
        source = LDAPSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            object_uniqueness_field="uid",
            user_path_template="ldap/%(slug)s/users",
        )
        source.user_property_mappings.add(mapping)
        response = self.client.get(
            reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk})
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        openldap_user = loads(response.content.decode())[2]
        self.assertEqual(
            openldap_user["context"]["properties"],
            {
                "path": f"ldap/{source.slug}/users",
                "attributes": {
                    "distinguishedName": "uid=jdoe,ou=users,dc=example,dc=com",
                    "ldap_uniq": "jdoe",
                },
            },
        )

    def test_example_properties(self):
        """Example `properties` are what the source derives from the example's `dn` and `ldap`"""
        mapping = LDAPSourcePropertyMapping(name=generate_id(), expression="return {}")
        custom = LDAPSource(
            name=generate_id(),
            slug=generate_id(),
            object_uniqueness_field="cn",
            user_path_template="ldap/%(slug)s/users",
        )
        cases = [
            # Without a source, examples mirror a source using the vendor's usual uniqueness field
            (
                None,
                LDAPSource(slug="ldap", object_uniqueness_field="objectSid"),
                "Active Directory",
            ),
            (None, LDAPSource(slug="ldap", object_uniqueness_field="entryUUID"), "OpenLDAP"),
            (custom, custom, ""),
        ]
        for passed_source, source, vendor in cases:
            examples = [
                example
                for example in mapping.get_test_examples(source=passed_source)
                if str(example.name).startswith(vendor)
            ]
            self.assertNotEqual(examples, [])
            for example in examples:
                with self.subTest(example=str(example.name), source=source.slug):
                    self.assertEqual(
                        example.context["properties"],
                        SourceMapper(source).get_base_properties(
                            example.object_type,
                            dn=example.context["dn"],
                            ldap=CaseInsensitiveDict(example.context["ldap"]),
                        ),
                    )

    def test_get_test_context(self):
        """`ldap` is case-insensitive like during sync, missing keys are tolerated"""
        mapping = LDAPSourcePropertyMapping(name=generate_id(), expression="return {}")
        self.assertEqual(mapping.get_test_context({}), {})
        context = mapping.get_test_context({"ldap": {"sAMAccountName": "jdoe"}, "dn": "foo"})
        self.assertIsInstance(context["ldap"], CaseInsensitiveDict)
        self.assertEqual(context["ldap"]["samaccountname"], "jdoe")
        self.assertEqual(context["dn"], "foo")

    def test_parity_ad(self):
        """Examples have exactly the variables a sync from Active Directory provides"""
        source = LDAPSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            base_dn="dc=t,dc=goauthentik,dc=io",
        )
        ctx_mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression=LOCALS_EXPRESSION
        )
        username_mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression='return {"username": ldap.get("sAMAccountName")}'
        )
        name_mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression='return {"name": ldap.get("name")}'
        )
        source.user_property_mappings.set([ctx_mapping, username_mapping, name_mapping])
        source.group_property_mappings.set([ctx_mapping, name_mapping])
        connection = MagicMock(return_value=mock_ad_connection())
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            UserLDAPSynchronizer(source, Task()).sync_full()
            GroupLDAPSynchronizer(source, Task()).sync_full()

        unavailable = {"request", "source"} | LDAPSourcePropertyMapping.test_context_unavailable
        user_names = set(User.objects.get(username="erin.h").attributes["ctx"])
        group_names = set(Group.objects.get(name="Test Group").attributes["ctx"])
        self.assertIn("source", user_names)
        self.assertIn("source", group_names)
        for example in ctx_mapping.get_test_examples():
            with self.subTest(example=str(example.name)):
                names = user_names if example.object_type is User else group_names
                self.assertEqual(set(example.context), names - unavailable)

    def test_parity_openldap(self):
        """Examples have exactly the variables a sync from OpenLDAP provides"""
        source = LDAPSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            base_dn="dc=goauthentik,dc=io",
            additional_user_dn="ou=users",
            additional_group_dn="ou=groups",
            object_uniqueness_field="uid",
            group_object_filter="(objectClass=groupOfNames)",
        )
        ctx_mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression=LOCALS_EXPRESSION
        )
        username_mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression='return {"username": ldap.get("uid")}'
        )
        name_mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression='return {"name": ldap.get("cn")}'
        )
        source.user_property_mappings.set([ctx_mapping, username_mapping])
        source.group_property_mappings.set([ctx_mapping, name_mapping])
        connection = MagicMock(return_value=mock_slapd_connection(generate_key()))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            UserLDAPSynchronizer(source, Task()).sync_full()
            GroupLDAPSynchronizer(source, Task()).sync_full()

        unavailable = {"request", "source"} | LDAPSourcePropertyMapping.test_context_unavailable
        user_names = set(User.objects.get(username="user0_sn").attributes["ctx"])
        group_names = set(Group.objects.get(name="group1").attributes["ctx"])
        self.assertIn("source", user_names)
        self.assertIn("source", group_names)
        for example in ctx_mapping.get_test_examples():
            with self.subTest(example=str(example.name)):
                names = user_names if example.object_type is User else group_names
                self.assertEqual(set(example.context), names - unavailable)

    @apply_blueprint("system/sources-ldap.yaml")
    def test_managed_mappings(self):
        """Every managed mapping evaluates successfully with the matching examples"""
        self.client.force_login(create_test_admin_user())
        source = LDAPSource.objects.create(name=generate_id(), slug=generate_id())
        mappings = LDAPSourcePropertyMapping.objects.filter(
            managed__startswith="goauthentik.io/sources/ldap/"
        )
        self.assertEqual(mappings.count(), 9)
        source.user_property_mappings.set(mappings)
        for mapping in mappings:
            vendors = ["Active Directory", "OpenLDAP"]
            if mapping.managed.startswith("goauthentik.io/sources/ldap/ms-"):
                vendors = ["Active Directory"]
            if mapping.managed.startswith("goauthentik.io/sources/ldap/openldap-"):
                vendors = ["OpenLDAP"]
            examples = [
                example
                for example in mapping.get_test_examples()
                if str(example.name).startswith(tuple(vendors))
            ]
            self.assertNotEqual(examples, [])
            for example in examples:
                with self.subTest(mapping=mapping.managed, example=str(example.name)):
                    response = self.client.post(
                        reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                        data={"context": example.context},
                        format="json",
                    )
                    self.assertEqual(response.status_code, HTTPStatus.OK)
                    body = loads(response.content.decode())
                    self.assertTrue(body["successful"], body["result"])

    @apply_blueprint("system/sources-ldap.yaml")
    def test_managed_mapping_dn_path(self):
        """The DN to path mapping uses the source the mapping is attached to"""
        self.client.force_login(create_test_admin_user())
        source = LDAPSource.objects.create(name=generate_id(), slug=generate_id())
        mapping = LDAPSourcePropertyMapping.objects.get(
            managed="goauthentik.io/sources/ldap/default-dn-path"
        )
        source.user_property_mappings.add(mapping)
        example = mapping.get_test_examples()[0]
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={"context": example.context},
            format="json",
        )
        body = loads(response.content.decode())
        self.assertTrue(body["successful"], body["result"])
        self.assertEqual(
            loads(body["result"]), {"path": f"goauthentik.io/sources/{source.slug}/Employees"}
        )

    def test_case_insensitive(self):
        """Attribute lookups are case-insensitive when testing, like during sync"""
        self.client.force_login(create_test_admin_user())
        mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression='return {"username": ldap.get("samaccountname")}',
        )
        example = mapping.get_test_examples()[0]
        response = self.client.post(
            reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
            data={"context": example.context},
            format="json",
        )
        body = loads(response.content.decode())
        self.assertTrue(body["successful"], body["result"])
        self.assertEqual(loads(body["result"]), {"username": "jdoe"})
