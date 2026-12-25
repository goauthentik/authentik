"""Tests for the packaged account-lockdown blueprint."""

from http import HTTPStatus
from json import loads
from unittest.mock import MagicMock, patch

from django.test import TransactionTestCase
from django.urls import reverse

from authentik.blueprints.models import BlueprintInstance
from authentik.blueprints.v1.importer import Importer
from authentik.blueprints.v1.tasks import blueprints_find, check_blueprint_v1_file
from authentik.core.tests.utils import create_test_admin_user, create_test_brand, create_test_user
from authentik.enterprise.license import LicenseKey
from authentik.flows.models import Flow
from authentik.lib.generators import generate_id

BLUEPRINT_PATH = "example/flow-default-account-lockdown.yaml"


class TestAccountLockdownBlueprint(TransactionTestCase):
    """Test the packaged account-lockdown blueprint behavior."""

    def test_blueprint_is_not_auto_instantiated(self):
        """Test the packaged blueprint is opt-in and skipped by discovery."""
        BlueprintInstance.objects.filter(path=BLUEPRINT_PATH).delete()
        blueprint = next(item for item in blueprints_find() if item.path == BLUEPRINT_PATH)

        check_blueprint_v1_file(blueprint)

        self.assertFalse(BlueprintInstance.objects.filter(path=BLUEPRINT_PATH).exists())

    def test_blueprint_requires_licensed_context(self):
        """Test manual import only creates flows when enterprise is licensed."""
        content = BlueprintInstance(path=BLUEPRINT_PATH).retrieve()
        license_key = LicenseKey("test", 253402300799, "Test license", 1000, 1000)

        with patch("authentik.enterprise.license.LicenseKey.get_total", return_value=license_key):
            importer = Importer.from_string(content, {"goauthentik.io/enterprise/licensed": False})
            valid, logs = importer.validate()
            self.assertTrue(valid, logs)
            self.assertTrue(importer.apply())
            self.assertFalse(Flow.objects.filter(slug="default-account-lockdown").exists())
            self.assertFalse(Flow.objects.filter(slug="default-account-lockdown-complete").exists())

            importer = Importer.from_string(content, {"goauthentik.io/enterprise/licensed": True})
            valid, logs = importer.validate()
            self.assertTrue(valid, logs)
            self.assertTrue(importer.apply())
            self.assertTrue(Flow.objects.filter(slug="default-account-lockdown").exists())
            self.assertTrue(Flow.objects.filter(slug="default-account-lockdown-complete").exists())

    @patch(
        "authentik.enterprise.models.LicenseUsageStatus.is_valid",
        MagicMock(return_value=True),
    )
    def test_example_flow_asks_once(self):
        """Test the example flow locks the account after its own prompt, without a second one"""
        content = BlueprintInstance(path=BLUEPRINT_PATH).retrieve()
        importer = Importer.from_string(content, {"goauthentik.io/enterprise/licensed": True})
        self.assertTrue(importer.apply())
        flow = Flow.objects.get(slug="default-account-lockdown")
        brand = create_test_brand()
        brand.flow_lockdown = flow
        brand.save()
        target = create_test_user()
        self.client.force_login(create_test_admin_user())

        response = self.client.post(
            reverse("authentik_api:user-account-lockdown"),
            data={"user": target.pk},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)

        url = reverse("authentik_api:flow-executor", kwargs={"flow_slug": flow.slug})
        self.assertEqual(loads(self.client.get(url).content)["component"], "ak-stage-prompt")
        response = self.client.post(
            url,
            {"component": "ak-stage-prompt", "lockdown_reason": generate_id()},
            content_type="application/json",
        )
        # The executor redirects back to itself after each finished stage. Django's
        # follow=True treats that as a loop, so follow the redirects here.
        for _ in range(3):
            if response.status_code != HTTPStatus.FOUND:
                break
            response = self.client.get(response.url)

        # The next stage is the admin completion prompt, the lockdown stage didn't ask again
        self.assertEqual(loads(response.content)["component"], "ak-stage-prompt")
        target.refresh_from_db()
        self.assertFalse(target.is_active)
