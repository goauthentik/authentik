"""test admin tasks"""

from unittest.mock import patch

from django.apps import apps
from django.core.cache import cache
from django.test import TestCase
from requests import RequestException
from requests_mock import Mocker

from authentik.admin.tasks import (
    VERSION_CACHE_KEY,
    VERSION_URL,
    UpdateVersionInfo,
    update_latest_version,
)
from authentik.events.models import Event, EventAction
from authentik.lib.config import CONFIG

RESPONSE_VALID = {
    "$schema": "https://version.goauthentik.io/schema.json",
    "stable": {
        "version": "99999999.9999999",
        "changelog": "See https://goauthentik.io/test",
        "changelog_url": "https://goauthentik.io/test",
        "reason": "bugfix",
    },
}


class TestAdminTasks(TestCase):
    """test admin tasks"""

    def test_version_valid_response(self):
        """Test Update checker with valid response"""
        with Mocker() as mocker, CONFIG.patch("disable_update_check", False):
            mocker.get(VERSION_URL, json=RESPONSE_VALID)
            update_latest_version.send()
            self.assertEqual(UpdateVersionInfo.get_cached().version, "99999999.9999999")
            self.assertTrue(
                Event.objects.filter(
                    action=EventAction.UPDATE_AVAILABLE,
                    context__new_version="99999999.9999999",
                    context__message="New version 99999999.9999999 available!",
                ).exists()
            )
            # test that a consecutive check doesn't create a duplicate event
            update_latest_version.send()
            self.assertEqual(
                len(
                    Event.objects.filter(
                        action=EventAction.UPDATE_AVAILABLE,
                        context__new_version="99999999.9999999",
                        context__message="New version 99999999.9999999 available!",
                    )
                ),
                1,
            )

    def test_version_error(self):
        """Test Update checker with invalid response"""
        with Mocker() as mocker:
            mocker.get(VERSION_URL, status_code=400)
            update_latest_version.send()
            self.assertFalse(UpdateVersionInfo.get_cached().valid)
            self.assertFalse(
                Event.objects.filter(
                    action=EventAction.UPDATE_AVAILABLE, context__new_version="0.0.0"
                ).exists()
            )

    def test_version_disabled(self):
        """Test Update checker while its disabled"""
        with CONFIG.patch("disable_update_check", True):
            update_latest_version.send()
            self.assertFalse(UpdateVersionInfo.get_cached().valid)

    def test_cache_invalid(self):
        """Test cache_invalid stores a valid invalid UpdateVersionInfo"""
        cache.set(VERSION_CACHE_KEY, UpdateVersionInfo.model_validate(RESPONSE_VALID["stable"]))
        self.assertTrue(UpdateVersionInfo.get_cached().valid)
        UpdateVersionInfo.cache_invalid()
        cached = UpdateVersionInfo.get_cached()
        self.assertFalse(cached.valid)
        self.assertEqual(cached, UpdateVersionInfo.get_invalid())

    def test_version_error_reraises_request_exception(self):
        """Test version check error caches invalid info and reraises RequestException"""
        cache.set(VERSION_CACHE_KEY, UpdateVersionInfo.model_validate(RESPONSE_VALID["stable"]))
        with (
            Mocker() as mocker,
            CONFIG.patch("disable_update_check", False),
            patch("authentik.admin.tasks.CurrentTask.get_task"),
        ):
            mocker.get(VERSION_URL, status_code=400)
            with self.assertRaises(RequestException):
                update_latest_version()
        self.assertFalse(UpdateVersionInfo.get_cached().valid)

    def test_clear_update_notifications(self):
        """Test clear of previous notification"""
        admin_config = apps.get_app_config("authentik_admin")
        Event.objects.create(
            action=EventAction.UPDATE_AVAILABLE,
            context={"new_version": "99999999.9999999.9999999"},
        )
        Event.objects.create(action=EventAction.UPDATE_AVAILABLE, context={"new_version": "1.1.1"})
        Event.objects.create(action=EventAction.UPDATE_AVAILABLE, context={})
        admin_config.clear_update_notifications()
        self.assertFalse(
            Event.objects.filter(
                action=EventAction.UPDATE_AVAILABLE, context__new_version="1.1"
            ).exists()
        )
