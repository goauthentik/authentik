"""Test RAC Devices API"""

from django.core.cache import cache
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.models import Application, Group
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.endpoints.models import DeviceAccessGroup
from authentik.lib.generators import generate_id
from authentik.policies.dummy.models import DummyPolicy
from authentik.policies.expression.models import ExpressionPolicy
from authentik.policies.models import PolicyBinding
from authentik.policies.types import CACHE_PREFIX
from authentik.providers.rac.models import Protocols, RACProvider
from authentik.providers.rac.tests import create_test_device


class TestRACDevicesAPI(APITestCase):
    """Test RAC devices API"""

    def setUp(self) -> None:
        self.user = create_test_admin_user()
        self.provider = RACProvider.objects.create(name=generate_id())
        self.app = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
            provider=self.provider,
        )
        self.allowed = create_test_device(name=f"a-{generate_id()}", host=generate_id())
        self.denied = create_test_device(name=f"b-{generate_id()}", host=generate_id())
        PolicyBinding.objects.create(
            target=self.denied,
            policy=DummyPolicy.objects.create(name="deny", result=False, wait_min=1, wait_max=2),
            order=0,
        )

    def list_devices(self, **params) -> list[dict]:
        response = self.client.get(
            reverse("authentik_api:rac_device-list"),
            data={"provider": self.provider.pk, **params},
        )
        self.assertEqual(response.status_code, 200)
        return response.json()["results"]

    def test_list(self):
        """Only devices whose policies pass are listed"""
        self.client.force_login(self.user)
        self.assertEqual(
            self.list_devices(),
            [
                {
                    "device_uuid": str(self.allowed.pk),
                    "name": self.allowed.name,
                    "protocols": [
                        {
                            "protocol": Protocols.RDP,
                            "launch_url": (
                                f"/application/rac/{self.app.slug}/{self.allowed.pk}/rdp/"
                            ),
                        }
                    ],
                    "override_pk": self.allowed.rac_override.pk,
                }
            ],
        )

    def test_list_requires_provider(self):
        """The provider is required, as it determines what is launchable"""
        self.client.force_login(self.user)
        response = self.client.get(reverse("authentik_api:rac_device-list"))
        self.assertEqual(response.status_code, 400)

    def test_list_access_group(self):
        """A provider limited to an access group only lists devices in it"""
        group = DeviceAccessGroup.objects.create(name=generate_id())
        self.provider.access_group = group
        self.provider.save()
        in_group = create_test_device(host=generate_id(), access_group=group)
        self.client.force_login(self.user)
        pks = [device["device_uuid"] for device in self.list_devices()]
        self.assertEqual(pks, [str(in_group.pk)])

    def test_list_access_group_policy(self):
        """Policies bound to the access group gate every device in it"""
        group = DeviceAccessGroup.objects.create(name=generate_id())
        PolicyBinding.objects.create(
            target=group,
            policy=DummyPolicy.objects.create(
                name=f"deny-{generate_id()}", result=False, wait_min=1, wait_max=2
            ),
            order=0,
        )
        create_test_device(host=generate_id(), access_group=group)
        self.client.force_login(self.user)
        pks = [device["device_uuid"] for device in self.list_devices()]
        self.assertEqual(pks, [str(self.allowed.pk)])

    def bind_expression(self, expression: str) -> ExpressionPolicy:
        """Bind an expression policy to the allowed device"""
        policy = ExpressionPolicy.objects.create(name=generate_id(), expression=expression)
        PolicyBinding.objects.create(target=self.allowed, policy=policy, order=0)
        return policy

    def expire_policy_cache(self):
        """Expire policy results, which are cached separately and for less time"""
        cache.delete_many(cache.keys(f"{CACHE_PREFIX}*"))

    def test_list_cache_policy_binding(self):
        """Binding a policy to a device clears the cached list"""
        # Created first, as creating a policy also clears the cached list
        policy = ExpressionPolicy.objects.create(name=generate_id(), expression="return False")
        self.client.force_login(self.user)
        self.assertEqual(len(self.list_devices()), 1)
        PolicyBinding.objects.create(target=self.allowed, policy=policy, order=0)
        self.assertEqual(self.list_devices(), [])

    def test_list_cache_policy(self):
        """Changing a policy bound to a device clears the cached list"""
        policy = self.bind_expression("return True")
        self.client.force_login(self.user)
        self.assertEqual(len(self.list_devices()), 1)
        self.expire_policy_cache()
        policy.expression = "return False"
        policy.save()
        self.assertEqual(self.list_devices(), [])

    def test_list_cache_user(self):
        """Changing a user attribute which a policy checks clears the cached list"""
        self.user.attributes["rac"] = True
        self.user.save()
        self.bind_expression("return request.user.attributes.get('rac', False)")
        self.client.force_login(self.user)
        self.assertEqual(len(self.list_devices()), 1)
        self.expire_policy_cache()
        self.user.attributes["rac"] = False
        self.user.save()
        self.assertEqual(self.list_devices(), [])

    def test_list_cache_clear_prefix_match(self):
        """Clearing the cached list matches by prefix instead of scanning the cache with a regex"""
        with CaptureQueriesContext(connection) as ctx:
            self.user.save()
        cache_queries = [q["sql"] for q in ctx if "django_postgres_cache_cacheentry" in q["sql"]]
        self.assertTrue(any("rac/device" in sql and "LIKE" in sql for sql in cache_queries))
        self.assertFalse(any(" ~ " in sql for sql in cache_queries), cache_queries)

    def test_list_cache_group(self):
        """Changing a group attribute which a policy checks clears the cached list"""
        group = Group.objects.create(name=generate_id(), attributes={"rac": True})
        self.user.groups.add(group)
        self.bind_expression("return request.user.group_attributes().get('rac', False)")
        self.client.force_login(self.user)
        self.assertEqual(len(self.list_devices()), 1)
        self.expire_policy_cache()
        group.attributes["rac"] = False
        group.save()
        self.assertEqual(self.list_devices(), [])

    def test_list_cache_group_parent(self):
        """Removing the parent of a user's group clears the cached list"""
        parent = Group.objects.create(name=generate_id())
        child = Group.objects.create(name=generate_id())
        child.parents.add(parent)
        self.user.groups.add(child)
        PolicyBinding.objects.create(target=self.allowed, group=parent, order=0)
        self.client.force_login(self.user)
        self.assertEqual(len(self.list_devices()), 1)
        child.parents.remove(parent)
        self.assertEqual(self.list_devices(), [])

    def test_list_cache_group_membership(self):
        """Removing a user from a group bound to a device clears the cached list"""
        group = Group.objects.create(name=generate_id())
        self.user.groups.add(group)
        PolicyBinding.objects.create(target=self.allowed, group=group, order=0)
        self.client.force_login(self.user)
        self.assertEqual(len(self.list_devices()), 1)
        self.user.groups.remove(group)
        self.assertEqual(self.list_devices(), [])

    def test_list_cache_application(self):
        """Removing the provider from its application clears the cached list"""
        self.client.force_login(self.user)
        self.assertEqual(len(self.list_devices()), 1)
        self.app.provider = None
        self.app.save()
        self.assertEqual(self.list_devices(), [])

    def test_list_cache_access_group(self):
        """Changing or deleting the provider's access group clears the cached list"""
        group = DeviceAccessGroup.objects.create(name=generate_id())
        create_test_device(host=generate_id(), access_group=group)
        self.client.force_login(self.user)
        self.assertEqual(len(self.list_devices()), 2)
        self.provider.access_group = group
        self.provider.save()
        self.assertEqual(len(self.list_devices()), 1)
        group.delete()
        self.assertEqual(len(self.list_devices()), 2)

    def test_list_protocols(self):
        """Each protocol a device can be reached with has its own launch URL"""
        override = create_test_device(
            name=f"c-{generate_id()}", host=generate_id(), protocol=Protocols.SSH
        )
        # A device which says nothing about itself can be reached with either protocol
        unknown = create_test_device(name=f"d-{generate_id()}")
        self.client.force_login(self.user)
        listed = {d["device_uuid"]: d for d in self.list_devices()}
        self.assertEqual(
            listed[str(override.pk)]["protocols"],
            [
                {
                    "protocol": Protocols.SSH,
                    "launch_url": f"/application/rac/{self.app.slug}/{override.pk}/ssh/",
                }
            ],
        )
        self.assertEqual(
            [entry["protocol"] for entry in listed[str(unknown.pk)]["protocols"]],
            [Protocols.RDP, Protocols.SSH],
        )

    def test_list_regular_user_denied_application(self):
        """A user who is denied the application receives no devices, even though the
        devices themselves have no policy bindings"""
        PolicyBinding.objects.create(
            target=self.app,
            policy=DummyPolicy.objects.create(
                name=f"deny-{generate_id()}", result=False, wait_min=1, wait_max=2
            ),
            order=0,
        )
        user = create_test_user()
        self.assertFalse(user.has_perm("authentik_endpoints.view_device"))
        self.client.force_login(user)
        self.assertEqual(self.list_devices(), [])

    def test_list_regular_user_allowed_application(self):
        """A user who passes an application's policies receives its devices without
        needing device permissions (this is the end-user launch picker)"""
        user = create_test_user()
        self.assertFalse(user.has_perm("authentik_endpoints.view_device"))
        self.client.force_login(user)
        pks = [device["device_uuid"] for device in self.list_devices()]
        self.assertEqual(pks, [str(self.allowed.pk)])

    def test_list_no_attributes_exposed(self):
        """A device's attributes are not exposed through the launch picker"""
        secret = generate_id()
        create_test_device(
            name=f"c-{generate_id()}",
            host=generate_id(),
            attributes={"internal": secret},
        )
        user = create_test_user()
        self.client.force_login(user)
        response = self.client.get(
            reverse("authentik_api:rac_device-list"),
            data={"provider": self.provider.pk},
        )
        self.assertNotIn(secret, response.content.decode())
