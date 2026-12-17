"""Kerberos service, policy status and outpost policy API tests"""

from datetime import datetime, timedelta
from http import HTTPStatus
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils.timezone import now
from rest_framework.test import APITestCase

from authentik.core.models import User
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.enterprise.providers.kerberos.models import (
    KerberosPolicySnapshot,
    KerberosProvider,
    KerberosService,
    validate_policy_max_age,
    validate_service_principal,
)
from authentik.enterprise.providers.kerberos.tasks import update_policy
from authentik.enterprise.tests import enterprise_test
from authentik.lib.generators import generate_id
from authentik.outposts.models import Outpost, OutpostState, OutpostType
from authentik.policies.models import PolicyBinding

LIST = "authentik_api:kerberosservice-list"
DETAIL = "authentik_api:kerberosservice-detail"


def parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


class TestKerberosServiceModel(TestCase):
    """Kerberos service and provider field validation"""

    def test_principal_valid(self):
        for principal in [
            "nfs/nfs.example.com",
            "HTTP/www.example.com",
            "host/client-1.example.com",
            "ldap/dc_1.example.com/EXAMPLE.COM",
            "a/b",
            "a/" + "a" * 253,
        ]:
            with self.subTest(principal=principal):
                validate_service_principal(principal)

    def test_principal_invalid(self):
        for principal in [
            "",
            # A single component would print like a user principal
            "nfs",
            "service",
            "nfs/",
            "/nfs",
            "nfs//host",
            "a/b/c/d",
            "nfs/nfs.example.com@EXAMPLE.COM",
            "nfs/nfs example.com",
            "nfs/nfs\\.example.com",
            "nfs/nfs.example.com\n",
            "nfs/café",
            "a/" + "a" * 254,
        ]:
            with self.subTest(principal=principal), self.assertRaises(ValidationError):
                validate_service_principal(principal)

    def test_principal_reserved(self):
        for principal in [
            "krbtgt/EXAMPLE.COM",
            "krbtgt/OTHER.COM",
            "KRBTGT/EXAMPLE.COM",
            "kadmin/admin",
            "kadmin/changepw",
            "kadmin/history",
            "kiprop/kdc.example.com",
            "K/M",
            "k/m",
            "WELLKNOWN/ANONYMOUS",
        ]:
            with self.subTest(principal=principal), self.assertRaises(ValidationError) as ctx:
                validate_service_principal(principal)
            self.assertIn("reserved", str(ctx.exception))
        # Only the exact K/M, not other K/ principals
        validate_service_principal("K/other")
        validate_service_principal("host/krbtgt.example.com")

    def test_unique_per_provider(self):
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        other = KerberosProvider.objects.create(name=generate_id(), realm="OTHER.COM")
        KerberosService.objects.create(provider=provider, name="a", principal="nfs/x")
        KerberosService.objects.create(provider=other, name="a", principal="nfs/x")
        with self.assertRaises(IntegrityError):
            KerberosService.objects.create(provider=provider, name="b", principal="nfs/x")

    def test_policy_max_age_bounds(self):
        for value in ["minutes=10", "seconds=600", "minutes=30", "days=7"]:
            with self.subTest(value=value):
                validate_policy_max_age(value)
        for value in ["minutes=9", "seconds=599", "seconds=0", "days=36500", "garbage"]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                validate_policy_max_age(value)

    def test_policy_max_age_default(self):
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.assertEqual(provider.policy_max_age, "minutes=30")
        self.assertEqual(provider.policy_max_age_seconds, 1800)


class TestKerberosServiceAPI(APITestCase):
    """Kerberos service API tests"""

    def setUp(self):
        self.admin = create_test_admin_user()
        self.provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")

    @enterprise_test()
    def test_create(self):
        self.client.force_login(self.admin)
        res = self.client.post(
            reverse(LIST),
            data={"provider": self.provider.pk, "name": "NFS", "principal": "nfs/nfs.example.com"},
        )
        self.assertEqual(res.status_code, HTTPStatus.CREATED, res.content)
        body = res.json()
        service = KerberosService.objects.get(pk=body["pk"])
        self.assertEqual(body["pbm_uuid"], str(service.pbm_uuid))
        self.assertEqual(body["full_principal"], "nfs/nfs.example.com@EXAMPLE.COM")
        self.assertEqual(body["binding_count"], 0)
        self.assertEqual(body["policy_engine_mode"], "any")

    def test_create_without_license(self):
        with patch("authentik.enterprise.license.LicenseKey.cached_summary") as summary:
            summary.return_value.status.is_valid = False
            self.client.force_login(self.admin)
            res = self.client.post(
                reverse(LIST),
                data={"provider": self.provider.pk, "name": "NFS", "principal": "nfs/x"},
            )
        self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
        self.assertFalse(KerberosService.objects.exists())

    @enterprise_test()
    def test_create_invalid_principal(self):
        self.client.force_login(self.admin)
        for principal in ["krbtgt/EXAMPLE.COM", "K/M", "nfs/x@EXAMPLE.COM", "a/b/c/d", "", "nfs"]:
            with self.subTest(principal=principal):
                res = self.client.post(
                    reverse(LIST),
                    data={"provider": self.provider.pk, "name": "x", "principal": principal},
                )
                self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
                self.assertIn("principal", res.json())

    @enterprise_test()
    def test_create_duplicate(self):
        KerberosService.objects.create(provider=self.provider, name="a", principal="nfs/x")
        self.client.force_login(self.admin)
        res = self.client.post(
            reverse(LIST), data={"provider": self.provider.pk, "name": "b", "principal": "nfs/x"}
        )
        self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)

    @enterprise_test()
    def test_provider_immutable(self):
        service = KerberosService.objects.create(
            provider=self.provider, name="a", principal="nfs/x"
        )
        other = KerberosProvider.objects.create(name=generate_id(), realm="OTHER.COM")
        self.client.force_login(self.admin)
        url = reverse(DETAIL, kwargs={"pk": service.pk})
        res = self.client.patch(url, data={"provider": other.pk})
        self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("provider", res.json())
        res = self.client.patch(url, data={"provider": self.provider.pk, "name": "renamed"})
        self.assertEqual(res.status_code, HTTPStatus.OK, res.content)

    @enterprise_test()
    def test_list_filter_and_binding_count(self):
        service = KerberosService.objects.create(
            provider=self.provider, name="a", principal="nfs/x"
        )
        other = KerberosProvider.objects.create(name=generate_id(), realm="OTHER.COM")
        KerberosService.objects.create(provider=other, name="b", principal="nfs/y")
        PolicyBinding.objects.create(target=service, order=0, user=self.admin)
        PolicyBinding.objects.create(target=service, order=1, user=create_test_user())
        # Disabled bindings don't decide anything, so they aren't counted
        PolicyBinding.objects.create(
            target=service, order=2, user=create_test_user(), enabled=False
        )
        # Dry-run bindings only report, so they aren't counted either
        PolicyBinding.objects.create(target=service, order=3, user=create_test_user(), dry_run=True)
        self.client.force_login(self.admin)
        res = self.client.get(reverse(LIST), data={"provider": self.provider.pk})
        self.assertEqual(res.status_code, HTTPStatus.OK)
        body = res.json()
        self.assertEqual(body["pagination"]["count"], 1)
        self.assertEqual(body["results"][0]["pk"], str(service.pk))
        self.assertEqual(body["results"][0]["binding_count"], 2)

    @enterprise_test()
    def test_bindings_api_target(self):
        """The standard bindings API accepts a service as the target"""
        service = KerberosService.objects.create(
            provider=self.provider, name="a", principal="nfs/x"
        )
        self.client.force_login(self.admin)
        res = self.client.post(
            reverse("authentik_api:policybinding-list"),
            data={"target": str(service.pk), "user": self.admin.pk, "order": 0},
        )
        self.assertEqual(res.status_code, HTTPStatus.CREATED, res.content)
        res = self.client.get(
            reverse("authentik_api:policybinding-list"), data={"target": str(service.pk)}
        )
        self.assertEqual(res.json()["pagination"]["count"], 1)

    @enterprise_test()
    def test_policy_max_age_api(self):
        self.client.force_login(self.admin)
        url = reverse("authentik_api:kerberosprovider-detail", kwargs={"pk": self.provider.pk})
        res = self.client.patch(url, data={"policy_max_age": "minutes=9"})
        self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("policy_max_age", res.json())
        res = self.client.patch(url, data={"policy_max_age": "minutes=10"})
        self.assertEqual(res.status_code, HTTPStatus.OK, res.content)
        self.assertEqual(res.json()["policy_max_age"], "minutes=10")

    @enterprise_test()
    def test_policy_max_age_reaches_outpost(self):
        """Saving the provider tells its outposts to refetch, which picks up the new max age"""
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        outpost.providers.add(self.provider)
        self.client.force_login(self.admin)
        with patch("authentik.outposts.signals.outpost_send_update.send_with_options") as send:
            res = self.client.patch(
                reverse("authentik_api:kerberosprovider-detail", kwargs={"pk": self.provider.pk}),
                data={"policy_max_age": "hours=1"},
            )
        self.assertEqual(res.status_code, HTTPStatus.OK, res.content)
        self.assertIn((outpost.pk,), [call.kwargs.get("args") for call in send.call_args_list])


class TestKerberosServiceRBAC(APITestCase):
    """Kerberos service permission tests"""

    def setUp(self):
        self.provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.service = KerberosService.objects.create(
            provider=self.provider, name="a", principal="nfs/a"
        )
        self.hidden = KerberosService.objects.create(
            provider=self.provider, name="b", principal="nfs/b"
        )
        self.user = create_test_user()
        self.client.force_login(self.user)

    @enterprise_test()
    def test_no_permission(self):
        res = self.client.get(reverse(LIST))
        self.assertEqual(res.status_code, HTTPStatus.FORBIDDEN)
        res = self.client.get(reverse(DETAIL, kwargs={"pk": self.service.pk}))
        self.assertEqual(res.status_code, HTTPStatus.FORBIDDEN)
        res = self.client.post(
            reverse(LIST), data={"provider": self.provider.pk, "name": "c", "principal": "nfs/c"}
        )
        self.assertEqual(res.status_code, HTTPStatus.FORBIDDEN)

    @enterprise_test()
    def test_object_view_permission(self):
        self.user.assign_perms_to_managed_role(
            "authentik_providers_kerberos.view_kerberosservice", self.service
        )
        res = self.client.get(reverse(LIST))
        self.assertEqual(res.status_code, HTTPStatus.OK)
        body = res.json()
        self.assertEqual(body["pagination"]["count"], 1)
        self.assertEqual(body["results"][0]["pk"], str(self.service.pk))
        res = self.client.get(reverse(DETAIL, kwargs={"pk": self.hidden.pk}))
        self.assertEqual(res.status_code, HTTPStatus.NOT_FOUND)
        url = reverse(DETAIL, kwargs={"pk": self.service.pk})
        self.assertEqual(self.client.patch(url, data={"name": "x"}).status_code, 403)
        self.assertEqual(self.client.delete(url).status_code, 403)

    @enterprise_test()
    def test_object_change_and_delete_permission(self):
        self.user.assign_perms_to_managed_role(
            "authentik_providers_kerberos.view_kerberosservice", self.service
        )
        self.user.assign_perms_to_managed_role(
            "authentik_providers_kerberos.change_kerberosservice", self.service
        )
        url = reverse(DETAIL, kwargs={"pk": self.service.pk})
        res = self.client.patch(url, data={"name": "renamed"})
        self.assertEqual(res.status_code, HTTPStatus.OK, res.content)
        self.assertEqual(self.client.delete(url).status_code, HTTPStatus.FORBIDDEN)
        self.user.assign_perms_to_managed_role(
            "authentik_providers_kerberos.delete_kerberosservice", self.service
        )
        self.assertEqual(self.client.delete(url).status_code, HTTPStatus.NO_CONTENT)

    @enterprise_test()
    def test_global_add_permission(self):
        self.user.assign_perms_to_managed_role("authentik_providers_kerberos.add_kerberosservice")
        res = self.client.post(
            reverse(LIST), data={"provider": self.provider.pk, "name": "c", "principal": "nfs/c"}
        )
        self.assertEqual(res.status_code, HTTPStatus.CREATED, res.content)

    @enterprise_test()
    def test_policy_status_needs_provider_view(self):
        url = reverse(
            "authentik_api:kerberosprovider-policy-status", kwargs={"pk": self.provider.pk}
        )
        self.user.assign_perms_to_managed_role(
            "authentik_providers_kerberos.view_kerberosservice", self.service
        )
        self.assertEqual(self.client.get(url).status_code, HTTPStatus.FORBIDDEN)
        self.user.assign_perms_to_managed_role(
            "authentik_providers_kerberos.view_kerberosprovider", self.provider
        )
        self.assertEqual(self.client.get(url).status_code, HTTPStatus.OK)


class TestKerberosPolicyStatus(APITestCase):
    """policy_status: authentik's decisions and what each outpost instance holds"""

    def setUp(self):
        User.objects.update(is_active=False)
        self.admin = create_test_admin_user(username="admin")
        self.provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.outpost = Outpost.objects.create(name="kdc", type=OutpostType.KERBEROS)
        self.outpost.providers.add(self.provider)
        self.url = reverse(
            "authentik_api:kerberosprovider-policy-status", kwargs={"pk": self.provider.pk}
        )
        self.client.force_login(self.admin)

    def tearDown(self):
        for state in self.outpost.state:
            state.delete()

    def heartbeat(self, uid: str, version: str | None, computed_at: str | None):
        OutpostState(
            uid=uid,
            last_seen=now(),
            hostname=f"{uid}.example.com",
            args={"kerberosPolicyVersion": version, "kerberosPolicyComputedAt": computed_at},
            _outpost=self.outpost,
        ).save()

    def test_no_snapshot(self):
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, HTTPStatus.OK)
        self.assertEqual(
            res.json(),
            {
                "version": None,
                "computed_at": None,
                "max_age": 1800,
                "stale": True,
                "errors": [],
                "instances": [],
            },
        )

    def test_instances(self):
        update_policy(self.provider)
        snapshot = KerberosPolicySnapshot.objects.get(provider=self.provider)
        KerberosPolicySnapshot.objects.filter(pk=snapshot.pk).update(
            errors=[{"service": "nfs/x", "message": "boom"}]
        )
        self.heartbeat("a-current", snapshot.version, snapshot.computed_at.isoformat())
        old = (now() - timedelta(hours=1)).isoformat().replace("+00:00", "Z")
        self.heartbeat("b-outdated-stale", "0" * 64, old)
        self.heartbeat("c-none", None, None)
        self.heartbeat("d-garbage", 5, "yesterday")

        body = self.client.get(self.url).json()
        self.assertEqual(body["version"], snapshot.version)
        self.assertEqual(parse(body["computed_at"]), snapshot.computed_at)
        self.assertEqual(body["max_age"], 1800)
        self.assertFalse(body["stale"])
        self.assertEqual(body["errors"], [{"service": "nfs/x", "message": "boom"}])
        instances = {instance["uid"]: instance for instance in body["instances"]}
        self.assertEqual(list(instances), ["a-current", "b-outdated-stale", "c-none", "d-garbage"])

        current = instances["a-current"]
        self.assertEqual(current["outpost"], str(self.outpost.pk))
        self.assertEqual(current["outpost_name"], "kdc")
        self.assertEqual(current["hostname"], "a-current.example.com")
        self.assertIsNotNone(current["last_seen"])
        self.assertEqual(current["version"], snapshot.version)
        self.assertEqual(parse(current["computed_at"]), snapshot.computed_at)
        self.assertTrue(current["in_sync"])
        self.assertFalse(current["stale"])

        outdated = instances["b-outdated-stale"]
        self.assertFalse(outdated["in_sync"])
        self.assertTrue(outdated["stale"])
        for uid in ["c-none", "d-garbage"]:
            with self.subTest(uid=uid):
                self.assertIsNone(instances[uid]["version"])
                self.assertIsNone(instances[uid]["computed_at"])
                self.assertFalse(instances[uid]["in_sync"])
                self.assertTrue(instances[uid]["stale"])

    def test_snapshot_stale(self):
        update_policy(self.provider)
        KerberosPolicySnapshot.objects.filter(provider=self.provider).update(
            computed_at=now() - timedelta(minutes=31)
        )
        self.assertTrue(self.client.get(self.url).json()["stale"])


class TestKerberosOutpostPolicyAPI(APITestCase):
    """The outpost policy endpoint"""

    def setUp(self):
        User.objects.update(is_active=False)
        self.provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        self.outpost.providers.add(self.provider)
        self.url = reverse(
            "authentik_api:kerberosprovideroutpost-policy", kwargs={"pk": self.provider.pk}
        )

    def test_not_computed(self):
        self.client.force_login(self.outpost.user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, HTTPStatus.NOT_FOUND)

    def test_policy(self):
        alice = create_test_user(username="alice")
        create_test_user(username="bob")
        service = KerberosService.objects.create(
            provider=self.provider, name="NFS", principal="nfs/nfs.example.com"
        )
        PolicyBinding.objects.create(target=service, order=0, user=alice)
        update_policy(self.provider)
        snapshot = KerberosPolicySnapshot.objects.get(provider=self.provider)
        self.client.force_login(self.outpost.user)
        res = self.client.get(self.url)
        self.assertEqual(res.status_code, HTTPStatus.OK)
        body = res.json()
        self.assertEqual(parse(body.pop("computed_at")), snapshot.computed_at)
        self.assertEqual(
            body,
            {
                "version": snapshot.version,
                "max_age": 1800,
                "principals": ["alice@EXAMPLE.COM", "bob@EXAMPLE.COM"],
                "eligible": [0, 1],
                "machines": ["nfs/nfs.example.com@EXAMPLE.COM"],
                "services": [{"principal": "nfs/nfs.example.com@EXAMPLE.COM", "allowed": [0]}],
            },
        )

    def test_max_age_follows_provider(self):
        update_policy(self.provider)
        self.provider.policy_max_age = "hours=1"
        self.provider.save()
        self.client.force_login(self.outpost.user)
        self.assertEqual(self.client.get(self.url).json()["max_age"], 3600)

    def test_other_outpost(self):
        """An outpost only sees its own realm's decisions"""
        update_policy(self.provider)
        other = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        other_provider = KerberosProvider.objects.create(name=generate_id(), realm="OTHER.COM")
        other.providers.add(other_provider)
        self.client.force_login(other.user)
        self.assertEqual(self.client.get(self.url).status_code, HTTPStatus.NOT_FOUND)

    def test_not_outpost(self):
        update_policy(self.provider)
        self.client.force_login(create_test_admin_user())
        self.assertEqual(self.client.get(self.url).status_code, HTTPStatus.FORBIDDEN)
