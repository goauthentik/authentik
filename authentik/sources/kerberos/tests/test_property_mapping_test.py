"""Kerberos Source property mapping test context tests"""

from base64 import b64encode
from http import HTTPStatus
from json import dumps, loads
from types import SimpleNamespace
from unittest.mock import Mock, patch

from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse
from gssapi import RequirementFlag
from rest_framework.test import APITestCase

from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Group, User
from authentik.core.sources.mapper import SourceMapper
from authentik.core.tests.utils import create_test_admin_user
from authentik.lib.generators import generate_id
from authentik.sources.kerberos.models import KerberosSource, KerberosSourcePropertyMapping
from authentik.sources.kerberos.sync import KerberosSync
from authentik.sources.kerberos.views import SPNEGOSourceFlowManager, SPNEGOView
from authentik.tasks.models import Task

# `locals()` inside the generated handler are exactly the variables the expression can see
LOCALS_EXPRESSION = 'return {"attributes": {"ctx": sorted(locals().keys())}}'
# Same, and makes the user part of a group so that group mappings run
LOCALS_GROUPS_EXPRESSION = (
    'return {"groups": [source.realm], "attributes": {"ctx": sorted(locals().keys())}}'
)


class TestKerberosPropertyMappingTestExamples(TestCase):
    """Test that the Kerberos test examples match the variables the real paths provide"""

    def test_examples_serializable(self):
        """Examples are JSON serializable and use the realm of the source, if any"""
        realm = generate_id().upper()
        for source, expected_realm in (
            (None, "EXAMPLE.COM"),
            (KerberosSource(), "EXAMPLE.COM"),
            (KerberosSource(realm=realm, slug=generate_id()), realm),
        ):
            examples = KerberosSourcePropertyMapping().get_test_examples(source=source)
            self.assertEqual(
                [(str(example.name), example.object_type) for example in examples],
                [
                    ("Kerberos User", User),
                    ("Kerberos Group", Group),
                    ("Kerberos SPNEGO User", User),
                ],
            )
            for example in examples:
                dumps(example.context)
                self.assertEqual(example.context["principal"], f"alice@{expected_realm}")
            self.assertEqual(examples[1].context["group_id"], expected_realm)

    def test_example_properties(self):
        """The `properties` of every example are the ones the source derives"""
        source = KerberosSource(realm=generate_id().upper(), slug=generate_id())
        mapper = SourceMapper(source)
        user, group, spnego = KerberosSourcePropertyMapping().get_test_examples(source=source)
        self.assertEqual(
            user.context["properties"],
            {
                **mapper.get_base_properties(
                    User,
                    principal=user.context["principal"],
                    principal_obj=SimpleNamespace(expire_time=None),
                ),
                "attributes": {},
            },
        )
        self.assertEqual(
            group.context["properties"],
            {
                **mapper.get_base_properties(
                    Group,
                    group_id=group.context["group_id"],
                    principal=group.context["principal"],
                    principal_obj=SimpleNamespace(expire_time=None),
                ),
                "attributes": {},
            },
        )
        self.assertEqual(
            spnego.context["properties"],
            {
                **mapper.get_base_properties(
                    User,
                    principal=spnego.context["principal"],
                    spnego_info=spnego.context["spnego_info"],
                ),
                "attributes": {},
            },
        )

    def test_parity_sync(self):
        """The sync examples match the variables of the kadmin sync"""
        realm = generate_id().upper()
        source = KerberosSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            realm=realm,
            sync_users=True,
        )
        source.user_property_mappings.set(
            [
                KerberosSourcePropertyMapping.objects.create(
                    name=generate_id(), expression=LOCALS_GROUPS_EXPRESSION
                )
            ]
        )
        source.group_property_mappings.set(
            [
                KerberosSourcePropertyMapping.objects.create(
                    name=generate_id(), expression=LOCALS_EXPRESSION
                )
            ]
        )
        sync = KerberosSync(source, Task())
        sync._connection = Mock(
            list_principals=Mock(return_value=[f"alice@{realm}"]),
            get_principal=Mock(
                return_value=SimpleNamespace(name=f"alice@{realm}", expire_time=None)
            ),
        )
        self.assertEqual(sync.sync(), 1)

        visible = {
            User: set(User.objects.get(username="alice").attributes["ctx"]),
            Group: set(Group.objects.get(name=realm).attributes["ctx"]),
        }
        self.assertIn("principal_obj", visible[User])
        self.assertIn("principal_obj", visible[Group])
        examples = [
            example
            for example in KerberosSourcePropertyMapping().get_test_examples(source=source)
            if "spnego_info" not in example.context
        ]
        self.assertEqual(len(examples), 2)
        for example in examples:
            with self.subTest(example=str(example.name)):
                self.assertEqual(
                    set(example.context),
                    visible[example.object_type]
                    - {"request", "source"}
                    - KerberosSourcePropertyMapping.test_context_unavailable,
                )

    def test_parity_spnego(self):
        """The SPNEGO example matches the variables of the SPNEGO login"""
        source = KerberosSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            realm=generate_id().upper(),
        )
        source.user_property_mappings.set(
            [
                KerberosSourcePropertyMapping.objects.create(
                    name=generate_id(), expression=LOCALS_GROUPS_EXPRESSION
                )
            ]
        )
        source.group_property_mappings.set(
            [
                KerberosSourcePropertyMapping.objects.create(
                    name=generate_id(), expression=LOCALS_EXPRESSION
                )
            ]
        )
        examples = KerberosSourcePropertyMapping().get_test_examples(source=source)
        example = next(example for example in examples if "spnego_info" in example.context)
        group_example = next(example for example in examples if example.object_type is Group)
        spnego_info = example.context["spnego_info"]

        # A completed GSSAPI exchange, as `gssapi.sec_contexts.SecurityContext` reports it
        server_ctx = Mock(
            complete=True,
            step=Mock(return_value=b""),
            initiator_name=Mock(display_as=Mock(return_value=spnego_info["initiator_name"])),
            target_name=Mock(display_as=Mock(return_value=spnego_info["target_name"])),
            mech=spnego_info["mech"],
            actual_flags={RequirementFlag(flag) for flag in spnego_info["actual_flags"]},
        )
        request = RequestFactory().get(
            f"/?state={generate_id()}",
            HTTP_AUTHORIZATION=f"Negotiate {b64encode(b'token').decode()}",
        )
        request.session = {}
        with (
            patch.object(SPNEGOView, "get_server_ctx", return_value=server_ctx),
            patch.object(
                SPNEGOSourceFlowManager,
                "get_flow",
                autospec=True,
                return_value=HttpResponse(),
            ) as get_flow,
        ):
            SPNEGOView.as_view()(request, source_slug=source.slug)
        flow_manager: SPNEGOSourceFlowManager = get_flow.call_args.args[0]

        self.assertEqual(flow_manager.user_info["principal"], example.context["principal"])
        self.assertEqual(
            {
                **flow_manager.user_info["spnego_info"],
                "actual_flags": sorted(flow_manager.user_info["spnego_info"]["actual_flags"]),
            },
            spnego_info,
        )
        self.assertEqual(set(flow_manager.groups_properties.keys()), {source.realm})
        user_visible = set(flow_manager.user_properties["attributes"]["ctx"])
        group_visible = set(flow_manager.groups_properties[source.realm]["attributes"]["ctx"])
        self.assertIn("spnego_info", user_visible)
        self.assertEqual(
            set(example.context),
            user_visible - {"request", "source"},
        )
        # Group mappings see the same variables as during sync, plus `spnego_info`
        self.assertEqual(
            set(group_example.context) | {"spnego_info"},
            group_visible - {"request", "source"},
        )


class TestKerberosPropertyMappingTestEndpoint(APITestCase):
    """Test the property mapping test endpoint with the Kerberos test examples"""

    @apply_blueprint("system/sources-kerberos.yaml")
    def test_managed_mappings(self):
        """Every managed mapping succeeds with every example of the attached source"""
        self.client.force_login(create_test_admin_user())
        mappings = KerberosSourcePropertyMapping.objects.filter(
            managed__startswith="goauthentik.io/sources/kerberos/"
        )
        self.assertEqual(mappings.count(), 4)
        realm = generate_id().upper()
        source = KerberosSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            realm=realm,
        )
        source.user_property_mappings.set(mappings)
        for mapping in mappings:
            response = self.client.get(
                reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk})
            )
            self.assertEqual(response.status_code, HTTPStatus.OK)
            examples = loads(response.content.decode())
            self.assertEqual(len(examples), 3)
            for example in examples:
                with self.subTest(mapping=mapping.managed, example=example["name"]):
                    self.assertEqual(example["context"]["principal"], f"alice@{realm}")
                    response = self.client.post(
                        reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                        data={"context": example["context"]},
                        format="json",
                    )
                    self.assertEqual(response.status_code, HTTPStatus.OK)
                    body = loads(response.content.decode())
                    self.assertTrue(body["successful"], body["result"])
                    if mapping.managed == "goauthentik.io/sources/kerberos/user/realm-as-group":
                        self.assertEqual(loads(body["result"]), {"groups": [realm]})

    @apply_blueprint("system/sources-kerberos.yaml")
    def test_ignore_other_realms_unattached(self):
        """Without an attached source, the examples use EXAMPLE.COM, which the unsaved
        default source does not match, so the object would be skipped"""
        self.client.force_login(create_test_admin_user())
        mapping = KerberosSourcePropertyMapping.objects.get(
            managed="goauthentik.io/sources/kerberos/user/default/ignore-other-realms"
        )
        response = self.client.get(
            reverse("authentik_api:propertymapping-test-examples", kwargs={"pk": mapping.pk})
        )
        self.assertEqual(response.status_code, HTTPStatus.OK)
        examples = loads(response.content.decode())
        self.assertEqual(len(examples), 3)
        for example in examples:
            with self.subTest(example=example["name"]):
                self.assertEqual(example["context"]["principal"], "alice@EXAMPLE.COM")
                response = self.client.post(
                    reverse("authentik_api:propertymapping-test", kwargs={"pk": mapping.pk}),
                    data={"context": example["context"]},
                    format="json",
                )
                self.assertEqual(response.status_code, HTTPStatus.OK)
                body = loads(response.content.decode())
                self.assertTrue(body["successful"], body["result"])
                self.assertEqual(
                    body["result"],
                    "SkipObject raised: this object would be skipped during a real "
                    "synchronization or login.",
                )

    def test_example_variables(self):
        """A mapping using every example variable succeeds and sees the attached source"""
        self.client.force_login(create_test_admin_user())
        mapping = KerberosSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression="""return {
    "attributes": {
        "realm": source.realm,
        "principal": principal,
        "base": properties.get("username", properties.get("name")),
        "group_id": locals().get("group_id"),
        "initiator": locals().get("spnego_info", {}).get("initiator_name"),
    }
}""",
        )
        realm = generate_id().upper()
        source = KerberosSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            realm=realm,
        )
        source.group_property_mappings.add(mapping)
        user, group, spnego = mapping.get_test_examples(source=source)

        for example, expected in (
            (user, {"base": "alice", "group_id": None, "initiator": None}),
            (group, {"base": realm, "group_id": realm, "initiator": None}),
            (spnego, {"base": "alice", "group_id": None, "initiator": f"alice@{realm}"}),
        ):
            with self.subTest(example=str(example.name)):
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
                        "attributes": {
                            "realm": realm,
                            "principal": f"alice@{realm}",
                            **expected,
                        }
                    },
                )

    def test_unavailable_hint(self):
        """Referencing a variable only available during a real sync explains why it fails"""
        self.client.force_login(create_test_admin_user())
        mapping = KerberosSourcePropertyMapping.objects.create(
            name=generate_id(),
            expression='return {"attributes": {"policy": principal_obj.policy}}',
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
            "Hint: 'principal_obj' is only available during a real synchronization or login "
            "and cannot be provided when testing.",
            body["result"],
        )
