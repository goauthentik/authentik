"""Kerberos provider API tests"""

from http import HTTPStatus
from json import loads
from unittest.mock import patch

from django.urls import reverse
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.enterprise.providers.kerberos.api import KerberosOutpostConfigSerializer
from authentik.enterprise.providers.kerberos.models import KerberosProvider
from authentik.enterprise.tests import enterprise_test
from authentik.lib.generators import generate_id
from authentik.outposts.models import Outpost, OutpostType

LOOSER_ENCTYPES = [
    ["rc4-hmac"],
    ["aes256-cts-hmac-sha1-96"],
    ["aes128-cts-hmac-sha1-96"],
    ["des3-cbc-sha1"],
    ["des-cbc-crc"],
    ["camellia256-cts-cmac"],
    ["aes256-cts-hmac-sha384-192", "aes128-cts-hmac-sha256-128", "rc4-hmac"],
    ["aes256-cts-hmac-sha384-192"],
]


class TestKerberosProviderAPI(APITestCase):
    """Kerberos provider API tests"""

    def setUp(self):
        self.admin = create_test_admin_user()

    @enterprise_test()
    def test_create(self):
        self.client.force_login(self.admin)
        res = self.client.post(
            reverse("authentik_api:kerberosprovider-list"),
            data={"name": generate_id(), "realm": "EXAMPLE.COM"},
        )
        self.assertEqual(res.status_code, HTTPStatus.CREATED, res.content)
        body = loads(res.content)
        self.assertEqual(body["realm"], "EXAMPLE.COM")
        self.assertEqual(body["max_ticket_lifetime"], "hours=10")
        self.assertEqual(body["max_renewable_lifetime"], "days=7")
        self.assertEqual(
            body["enctypes"], ["aes256-cts-hmac-sha384-192", "aes128-cts-hmac-sha256-128"]
        )
        self.assertEqual(body["master_key_type"], "aes256-cts-hmac-sha384-192")
        self.assertEqual(body["component"], "ak-provider-kerberos-form")
        self.assertTrue(KerberosProvider.objects.filter(realm="EXAMPLE.COM").exists())

    def test_create_without_license(self):
        # The enterprise API gate consults LicenseKey.cached_summary(), not validate()
        with patch("authentik.enterprise.license.LicenseKey.cached_summary") as summary:
            summary.return_value.status.is_valid = False
            self.client.force_login(self.admin)
            res = self.client.post(
                reverse("authentik_api:kerberosprovider-list"),
                data={"name": generate_id(), "realm": "EXAMPLE.COM"},
            )
        self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
        self.assertFalse(KerberosProvider.objects.filter(realm="EXAMPLE.COM").exists())

    @enterprise_test()
    def test_create_invalid_realm(self):
        self.client.force_login(self.admin)
        for realm in ["example.com", "EXAMPLE.COM\n}", "EXAMPLE..COM", ""]:
            with self.subTest(realm=realm):
                res = self.client.post(
                    reverse("authentik_api:kerberosprovider-list"),
                    data={"name": generate_id(), "realm": realm},
                )
                self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
                self.assertIn("realm", loads(res.content))

    @enterprise_test()
    def test_renewable_shorter_than_ticket(self):
        self.client.force_login(self.admin)
        res = self.client.post(
            reverse("authentik_api:kerberosprovider-list"),
            data={
                "name": generate_id(),
                "realm": "EXAMPLE.COM",
                "max_ticket_lifetime": "hours=10",
                "max_renewable_lifetime": "hours=1",
            },
        )
        self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("max_renewable_lifetime", loads(res.content))

    @enterprise_test()
    def test_renewable_shorter_than_ticket_patch(self):
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.client.force_login(self.admin)
        res = self.client.patch(
            reverse("authentik_api:kerberosprovider-detail", kwargs={"pk": provider.pk}),
            data={"max_ticket_lifetime": "days=8"},
        )
        self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
        provider.refresh_from_db()
        self.assertEqual(provider.max_ticket_lifetime, "hours=10")

    @enterprise_test()
    def test_lifetime_outside_outpost_range(self):
        """Lifetimes the outpost can't receive as whole int32 seconds are rejected"""
        self.client.force_login(self.admin)
        for value in ["seconds=0.5", "days=36500"]:
            with self.subTest(value=value):
                res = self.client.post(
                    reverse("authentik_api:kerberosprovider-list"),
                    data={
                        "name": generate_id(),
                        "realm": "EXAMPLE.COM",
                        "max_ticket_lifetime": value,
                        "max_renewable_lifetime": value,
                    },
                )
                self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
                body = loads(res.content)
                self.assertIn("max_ticket_lifetime", body)
                self.assertIn("max_renewable_lifetime", body)
        self.assertFalse(KerberosProvider.objects.exists())

    def test_outpost_config_lifetime_bounds(self):
        """The outpost config declares the int32 range the outpost accepts"""
        fields = KerberosOutpostConfigSerializer().fields
        for name in ["max_ticket_lifetime", "max_renewable_lifetime"]:
            with self.subTest(field=name):
                field = fields[name]
                self.assertEqual(field.min_value, 1)
                self.assertEqual(field.max_value, 2**31 - 1)
                for value in [0, 2**31]:
                    with self.assertRaises(ValidationError):
                        field.run_validation(value)
                self.assertEqual(field.run_validation(2**31 - 1), 2**31 - 1)

    @enterprise_test()
    def test_realm_immutable(self):
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.client.force_login(self.admin)
        res = self.client.patch(
            reverse("authentik_api:kerberosprovider-detail", kwargs={"pk": provider.pk}),
            data={"realm": "OTHER.COM"},
        )
        self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
        self.assertIn("realm", loads(res.content))
        provider.refresh_from_db()
        self.assertEqual(provider.realm, "EXAMPLE.COM")
        # Sending the same realm back is fine
        res = self.client.patch(
            reverse("authentik_api:kerberosprovider-detail", kwargs={"pk": provider.pk}),
            data={"realm": "EXAMPLE.COM", "max_ticket_lifetime": "hours=8"},
        )
        self.assertEqual(res.status_code, HTTPStatus.OK, res.content)

    @enterprise_test()
    def test_enctypes_locked_on_create(self):
        self.client.force_login(self.admin)
        for key in ["enctypes", "supported_enctypes", "permitted_enctypes"]:
            for enctypes in LOOSER_ENCTYPES:
                with self.subTest(key=key, enctypes=enctypes):
                    res = self.client.post(
                        reverse("authentik_api:kerberosprovider-list"),
                        data={"name": generate_id(), "realm": "EXAMPLE.COM", key: enctypes},
                        format="json",
                    )
                    self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
                    self.assertIn(key, loads(res.content))
        for master_key_type in ["aes256-cts-hmac-sha1-96", "des3-cbc-sha1", "rc4-hmac"]:
            with self.subTest(master_key_type=master_key_type):
                res = self.client.post(
                    reverse("authentik_api:kerberosprovider-list"),
                    data={
                        "name": generate_id(),
                        "realm": "EXAMPLE.COM",
                        "master_key_type": master_key_type,
                    },
                    format="json",
                )
                self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
                self.assertIn("master_key_type", loads(res.content))
        self.assertFalse(KerberosProvider.objects.filter(realm="EXAMPLE.COM").exists())

    @enterprise_test()
    def test_enctypes_locked_on_update(self):
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        outpost.providers.add(provider)
        self.client.force_login(self.admin)
        url = reverse("authentik_api:kerberosprovider-detail", kwargs={"pk": provider.pk})
        for enctypes in LOOSER_ENCTYPES:
            with self.subTest(method="patch", enctypes=enctypes):
                res = self.client.patch(url, data={"enctypes": enctypes}, format="json")
                self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
            with self.subTest(method="put", enctypes=enctypes):
                res = self.client.put(
                    url,
                    data={"name": provider.name, "realm": provider.realm, "enctypes": enctypes},
                    format="json",
                )
                self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)
        res = self.client.patch(
            url, data={"master_key_type": "aes256-cts-hmac-sha1-96"}, format="json"
        )
        self.assertEqual(res.status_code, HTTPStatus.BAD_REQUEST)

        # The outpost still gets only AES-SHA2
        self.client.force_login(outpost.user)
        res = self.client.get(reverse("authentik_api:kerberosprovideroutpost-list"))
        self.assertEqual(res.status_code, HTTPStatus.OK)
        result = loads(res.content)["results"][0]
        self.assertEqual(
            result["enctypes"], ["aes256-cts-hmac-sha384-192", "aes128-cts-hmac-sha256-128"]
        )
        self.assertEqual(result["master_key_type"], "aes256-cts-hmac-sha384-192")

    @enterprise_test()
    def test_enctypes_echo_accepted(self):
        """A client that sends back the values it read isn't rejected"""
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.client.force_login(self.admin)
        url = reverse("authentik_api:kerberosprovider-detail", kwargs={"pk": provider.pk})
        body = loads(self.client.get(url).content)
        body["max_ticket_lifetime"] = "hours=8"
        res = self.client.put(url, data=body, format="json")
        self.assertEqual(res.status_code, HTTPStatus.OK, res.content)
        provider.refresh_from_db()
        self.assertEqual(provider.max_ticket_lifetime, "hours=8")


class TestKerberosProviderRBAC(APITestCase):
    """Kerberos provider permission tests"""

    @enterprise_test()
    def test_no_permission(self):
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        user = create_test_user()
        self.client.force_login(user)
        res = self.client.get(reverse("authentik_api:kerberosprovider-list"))
        self.assertEqual(res.status_code, HTTPStatus.FORBIDDEN)
        res = self.client.get(
            reverse("authentik_api:kerberosprovider-detail", kwargs={"pk": provider.pk})
        )
        self.assertEqual(res.status_code, HTTPStatus.FORBIDDEN)
        res = self.client.post(
            reverse("authentik_api:kerberosprovider-list"),
            data={"name": generate_id(), "realm": "OTHER.COM"},
        )
        self.assertEqual(res.status_code, HTTPStatus.FORBIDDEN)

    @enterprise_test()
    def test_object_view_permission(self):
        visible = KerberosProvider.objects.create(name=generate_id(), realm="VISIBLE.COM")
        KerberosProvider.objects.create(name=generate_id(), realm="HIDDEN.COM")
        user = create_test_user()
        user.assign_perms_to_managed_role(
            "authentik_providers_kerberos.view_kerberosprovider", visible
        )
        self.client.force_login(user)
        res = self.client.get(reverse("authentik_api:kerberosprovider-list"))
        self.assertEqual(res.status_code, HTTPStatus.OK)
        body = loads(res.content)
        self.assertEqual(body["pagination"]["count"], 1)
        self.assertEqual(body["results"][0]["realm"], "VISIBLE.COM")
        # View doesn't allow changes or deletion
        url = reverse("authentik_api:kerberosprovider-detail", kwargs={"pk": visible.pk})
        res = self.client.patch(url, data={"max_ticket_lifetime": "hours=1"})
        self.assertEqual(res.status_code, HTTPStatus.FORBIDDEN)
        res = self.client.delete(url)
        self.assertEqual(res.status_code, HTTPStatus.FORBIDDEN)
        self.assertTrue(KerberosProvider.objects.filter(pk=visible.pk).exists())

    @enterprise_test()
    def test_object_change_and_delete_permission(self):
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        user = create_test_user()
        user.assign_perms_to_managed_role(
            "authentik_providers_kerberos.view_kerberosprovider", provider
        )
        user.assign_perms_to_managed_role(
            "authentik_providers_kerberos.change_kerberosprovider", provider
        )
        self.client.force_login(user)
        url = reverse("authentik_api:kerberosprovider-detail", kwargs={"pk": provider.pk})
        res = self.client.patch(url, data={"max_ticket_lifetime": "hours=1"})
        self.assertEqual(res.status_code, HTTPStatus.OK, res.content)
        res = self.client.delete(url)
        self.assertEqual(res.status_code, HTTPStatus.FORBIDDEN)
        user.assign_perms_to_managed_role(
            "authentik_providers_kerberos.delete_kerberosprovider", provider
        )
        res = self.client.delete(url)
        self.assertEqual(res.status_code, HTTPStatus.NO_CONTENT)

    @enterprise_test()
    def test_global_add_permission(self):
        user = create_test_user()
        user.assign_perms_to_managed_role("authentik_providers_kerberos.add_kerberosprovider")
        self.client.force_login(user)
        res = self.client.post(
            reverse("authentik_api:kerberosprovider-list"),
            data={"name": generate_id(), "realm": "EXAMPLE.COM"},
        )
        self.assertEqual(res.status_code, HTTPStatus.CREATED, res.content)


class TestKerberosOutpostConfigAPI(APITestCase):
    """Kerberos outpost config endpoint tests"""

    def test_outpost_config(self):
        provider = KerberosProvider.objects.create(
            name=generate_id(),
            realm="EXAMPLE.COM",
            max_ticket_lifetime="hours=8",
            max_renewable_lifetime="days=1",
        )
        KerberosProvider.objects.create(name=generate_id(), realm="UNASSIGNED.COM")
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        outpost.providers.add(provider)
        self.client.force_login(outpost.user)
        res = self.client.get(reverse("authentik_api:kerberosprovideroutpost-list"))
        self.assertEqual(res.status_code, HTTPStatus.OK)
        body = loads(res.content)
        self.assertEqual(body["pagination"]["count"], 1)
        self.assertEqual(
            body["results"][0],
            {
                "pk": provider.pk,
                "name": provider.name,
                "realm": "EXAMPLE.COM",
                "max_ticket_lifetime": 28800,
                "max_renewable_lifetime": 86400,
                "enctypes": ["aes256-cts-hmac-sha384-192", "aes128-cts-hmac-sha256-128"],
                "master_key_type": "aes256-cts-hmac-sha384-192",
            },
        )

    def test_outpost_config_other_outpost(self):
        """An outpost doesn't see realms assigned to another outpost"""
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        assigned = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        assigned.providers.add(provider)
        other = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        self.client.force_login(other.user)
        res = self.client.get(reverse("authentik_api:kerberosprovideroutpost-list"))
        self.assertEqual(res.status_code, HTTPStatus.OK)
        self.assertEqual(loads(res.content)["pagination"]["count"], 0)

    def test_outpost_config_not_outpost(self):
        KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.client.force_login(create_test_admin_user())
        res = self.client.get(reverse("authentik_api:kerberosprovideroutpost-list"))
        self.assertEqual(res.status_code, HTTPStatus.FORBIDDEN)

    def test_provider_save_updates_outpost(self):
        """Saving a provider pushes a refresh to its outposts"""
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        outpost = Outpost.objects.create(name=generate_id(), type=OutpostType.KERBEROS)
        outpost.providers.add(provider)
        with patch("authentik.outposts.signals.outpost_send_update.send_with_options") as send:
            provider.max_ticket_lifetime = "hours=1"
            provider.save()
        sent = [call.kwargs.get("args") for call in send.call_args_list]
        self.assertIn((outpost.pk,), sent)
