"""Kerberos provider model tests"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import TestCase

from authentik.enterprise.providers.kerberos.models import (
    KERBEROS_ENCTYPES,
    KERBEROS_MASTER_KEY_TYPE,
    KerberosProvider,
    validate_lifetime,
    validate_realm,
)
from authentik.lib.generators import generate_id


class TestKerberosProviderModel(TestCase):
    """Kerberos provider model tests"""

    def test_realm_valid(self):
        for realm in ["EXAMPLE.COM", "A-B.C1", "LOCAL", "X", "1.2.3", f"{'A' * 63}.COM"]:
            with self.subTest(realm=realm):
                validate_realm(realm)

    def test_realm_invalid(self):
        for realm in [
            "",
            "example.com",
            "Example.COM",
            "EXAMPLE COM",
            " EXAMPLE.COM",
            "EXAMPLE.COM ",
            ".EXAMPLE.COM",
            "EXAMPLE.COM.",
            "EXAMPLE..COM",
            "-EXAMPLE.COM",
            "EXAMPLE-.COM",
            "EXAMPLE_COM",
            "EXAMPLE.COM}",
            "EXAMPLE.COM\n",
            "EXAMPLE.COM\n}",
            "EXAMPLE.COM\nkdc_ports = 1",
            "EXAMPLE/COM",
            "EXAMPLE@COM",
            "A" * 254,
        ]:
            with self.subTest(realm=realm), self.assertRaises(ValidationError):
                validate_realm(realm)

    def test_realm_full_clean(self):
        provider = KerberosProvider(name=generate_id(), realm="lower.case")
        with self.assertRaises(ValidationError) as ctx:
            provider.full_clean()
        self.assertIn("realm", ctx.exception.message_dict)

    def test_realm_unique(self):
        KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        with self.assertRaises(IntegrityError):
            KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")

    def test_lifetime_valid(self):
        for value in [
            "hours=10",
            "days=7",
            "minutes=5;seconds=30",
            "seconds=1",
            "seconds=1.5",
            "seconds=2147483647",
        ]:
            with self.subTest(value=value):
                validate_lifetime(value)

    def test_lifetime_invalid(self):
        for value in ["", "hours", "foo=1", "hours=0", "seconds=0", "hours=-1", "hours=abc"]:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                validate_lifetime(value)

    def test_lifetime_outside_outpost_range(self):
        """The outpost gets whole seconds as an int32: less than a second rounds to zero, and
        a hundred years overflows"""
        for value in ["seconds=0.5", "seconds=0.999", "days=36500", "seconds=2147483648"]:
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    validate_lifetime(value)
                provider = KerberosProvider(
                    name=generate_id(),
                    realm="EXAMPLE.COM",
                    max_ticket_lifetime=value,
                    max_renewable_lifetime=value,
                )
                with self.assertRaises(ValidationError) as ctx:
                    provider.full_clean()
                self.assertIn("max_ticket_lifetime", ctx.exception.message_dict)
                self.assertIn("max_renewable_lifetime", ctx.exception.message_dict)

    def test_renewable_shorter_than_ticket_full_clean(self):
        """clean() rejects a renewable lifetime shorter than the ticket lifetime, so direct
        ORM writes can't store the inconsistent pair the serializer guards against"""
        provider = KerberosProvider(
            name=generate_id(),
            realm="EXAMPLE.COM",
            max_ticket_lifetime="days=7",
            max_renewable_lifetime="hours=1",
        )
        with self.assertRaises(ValidationError) as ctx:
            provider.full_clean()
        self.assertIn("max_renewable_lifetime", ctx.exception.message_dict)
        # Equal lifetimes pass the model-level check (full_clean still fails on the
        # provider's required flow fields, so call clean() directly)
        provider.max_renewable_lifetime = "days=7"
        provider.clean()

    def test_lifetime_seconds(self):
        provider = KerberosProvider(
            name=generate_id(),
            realm="EXAMPLE.COM",
            max_ticket_lifetime="hours=1;minutes=30",
            max_renewable_lifetime="days=2",
        )
        self.assertEqual(provider.max_ticket_lifetime_seconds, 5400)
        self.assertEqual(provider.max_renewable_lifetime_seconds, 172800)

    def test_defaults(self):
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.assertEqual(provider.max_ticket_lifetime_seconds, 36000)
        self.assertEqual(provider.max_renewable_lifetime_seconds, 604800)

    def test_enctypes_locked_to_aes_sha2(self):
        self.assertEqual(
            KERBEROS_ENCTYPES,
            ("aes256-cts-hmac-sha384-192", "aes128-cts-hmac-sha256-128"),
        )
        self.assertEqual(KERBEROS_MASTER_KEY_TYPE, "aes256-cts-hmac-sha384-192")
        provider = KerberosProvider(name=generate_id(), realm="EXAMPLE.COM")
        self.assertEqual(provider.enctypes, list(KERBEROS_ENCTYPES))
        self.assertEqual(provider.master_key_type, KERBEROS_MASTER_KEY_TYPE)
        # Not stored, so nothing can change them per provider
        field_names = {field.name for field in KerberosProvider._meta.get_fields()}
        self.assertNotIn("enctypes", field_names)
        self.assertNotIn("master_key_type", field_names)

    def test_required_objects(self):
        provider = KerberosProvider.objects.create(name=generate_id(), realm="EXAMPLE.COM")
        self.assertEqual(list(provider.get_required_objects()), [provider])
        self.assertEqual(provider.component, "ak-provider-kerberos-form")
        self.assertIsNone(provider.launch_url)
