"""Test Devices API"""

from datetime import UTC, datetime
from importlib import import_module
from json import loads

from django.apps import apps
from django.db import connection
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.lib.generators import generate_id
from authentik.stages.authenticator_duo.models import AuthenticatorDuoStage, DuoDevice
from authentik.stages.authenticator_sms.models import AuthenticatorSMSStage, SMSDevice
from authentik.stages.authenticator_static.models import StaticDevice
from authentik.stages.authenticator_totp.models import TOTPDevice
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice


class TestDevicesAPI(APITestCase):
    """Test applications API"""

    def setUp(self) -> None:
        self.admin = create_test_admin_user()
        self.user1 = create_test_user()
        self.device1 = self.user1.staticdevice_set.create()
        self.user2 = create_test_user()
        self.device2 = self.user2.staticdevice_set.create()

    def test_user_api(self):
        """Test user API"""
        self.client.force_login(self.user1)
        response = self.client.get(
            reverse(
                "authentik_api:device-list",
            )
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())
        self.assertEqual(len(body), 1)
        self.assertEqual(body[0]["pk"], str(self.device1.pk))

    def test_user_api_as_admin(self):
        """Test user API"""
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse(
                "authentik_api:device-list",
            )
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())
        self.assertEqual(len(body), 0)

    def test_admin_api(self):
        """Test admin API"""
        self.client.force_login(self.admin)
        response = self.client.get(
            reverse(
                "authentik_api:admin-device-list",
            )
        )
        self.assertEqual(response.status_code, 200)
        body = loads(response.content.decode())
        self.assertEqual(len(body), 2)
        self.assertEqual(
            {body[0]["pk"], body[1]["pk"]}, {str(self.device1.pk), str(self.device2.pk)}
        )

    @override_settings(TIME_ZONE="America/New_York")
    def test_negative_timezone_epoch_created(self):
        """Epoch created timestamps serialize cleanly under negative UTC offsets."""
        epoch = datetime(1970, 1, 1, 0, 0, tzinfo=UTC)
        StaticDevice.objects.filter(pk=self.device1.pk).update(created=epoch)

        self.client.force_login(self.user1)
        user_response = self.client.get(reverse("authentik_api:device-list"))
        self.assertEqual(user_response.status_code, 200)
        self.assertEqual(len(loads(user_response.content.decode())), 1)

        self.client.force_login(self.admin)
        admin_response = self.client.get(reverse("authentik_api:admin-device-list"))
        self.assertEqual(admin_response.status_code, 200)
        self.assertEqual(len(loads(admin_response.content.decode())), 2)

    @override_settings(TIME_ZONE="America/New_York")
    def test_migrations_fix_year_one_created(self):
        """Data migrations replace year-1 created defaults so negative timezones don't overflow."""
        min_created = datetime(1, 1, 1, 0, 0, tzinfo=UTC)
        epoch = datetime(1970, 1, 1, 0, 0, tzinfo=UTC)

        duo_stage = AuthenticatorDuoStage.objects.create(
            name=generate_id(),
            client_id=generate_id(),
            client_secret=generate_id(),
            api_hostname="example.com",
        )
        sms_stage = AuthenticatorSMSStage.objects.create(name=generate_id())

        duo = DuoDevice.objects.create(user=self.user1, stage=duo_stage, duo_user_id=generate_id())
        sms = SMSDevice.objects.create(user=self.user1, stage=sms_stage, phone_number="+15550100")
        totp = TOTPDevice.objects.create(user=self.user1, name="totp")
        webauthn = WebAuthnDevice.objects.create(
            user=self.user1,
            name="webauthn",
            credential_id=generate_id(),
            public_key=generate_id(),
            rp_id="example.com",
        )

        StaticDevice.objects.filter(pk=self.device1.pk).update(created=min_created)
        DuoDevice.objects.filter(pk=duo.pk).update(created=min_created)
        SMSDevice.objects.filter(pk=sms.pk).update(created=min_created)
        TOTPDevice.objects.filter(pk=totp.pk).update(created=min_created)
        WebAuthnDevice.objects.filter(pk=webauthn.pk).update(created=min_created)

        self.client.force_login(self.user1)
        self.assertEqual(self.client.get(reverse("authentik_api:device-list")).status_code, 400)

        migration_modules = [
            "authentik.stages.authenticator_duo.migrations.0009_fix_duodevice_created_epoch",
            "authentik.stages.authenticator_sms.migrations.0011_fix_smsdevice_created_epoch",
            "authentik.stages.authenticator_static.migrations.0013_fix_staticdevice_created_epoch",
            "authentik.stages.authenticator_totp.migrations.0013_fix_totpdevice_created_epoch",
            "authentik.stages.authenticator_webauthn.migrations.0020_fix_webauthndevice_created_epoch",
        ]
        with connection.schema_editor() as schema_editor:
            for mod_path in migration_modules:
                import_module(mod_path).fix_created_epoch(apps, schema_editor)

        for device in (self.device1, duo, sms, totp):
            device.refresh_from_db()
            self.assertEqual(device.created, epoch)
        webauthn.refresh_from_db()
        self.assertEqual(webauthn.created, webauthn.created_on)
        self.device2.refresh_from_db()
        self.assertNotEqual(self.device2.created, epoch)

        response = self.client.get(reverse("authentik_api:device-list"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(loads(response.content.decode())), 5)
