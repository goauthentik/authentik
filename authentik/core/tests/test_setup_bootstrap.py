"""Test that the default admin objects are only created until the initial setup is done"""

from os import environ
from unittest.mock import patch

from django.test import TransactionTestCase
from django.urls import reverse

from authentik.admin.flags import patch_flag
from authentik.blueprints.models import BlueprintInstance, BlueprintInstanceStatus
from authentik.blueprints.v1.tasks import blueprints_find, check_blueprint_v1_file
from authentik.core.apps import Setup
from authentik.core.models import Group, Token, User
from authentik.lib.generators import generate_id

BOOTSTRAP_PATH = "system/bootstrap.yaml"
EVENTS_PATH = "default/events-default.yaml"
ADMIN_USERNAME = "akadmin"
ADMIN_GROUP = "authentik Admins"
TOKEN_IDENTIFIER = "authentik-bootstrap-token"  # nosec


class TestSetupBootstrap(TransactionTestCase):
    """Test that the default admin objects are only created until the initial setup is done"""

    def setUp(self):
        self.enterContext(patch.dict(environ))
        environ.pop("AUTHENTIK_BOOTSTRAP_PASSWORD", None)
        environ.pop("AUTHENTIK_BOOTSTRAP_PASSWORD_HASH", None)
        environ.pop("AUTHENTIK_BOOTSTRAP_TOKEN", None)
        User.objects.filter(username=ADMIN_USERNAME).delete()
        Group.objects.filter(name=ADMIN_GROUP).delete()

    def upgrade(self, *paths: str):
        """Discover blueprints whose file changed since they were last applied, which is what
        happens on an upgrade that changes a packaged blueprint"""
        for path in paths:
            BlueprintInstance.objects.update_or_create(
                path=path,
                defaults={"name": path, "enabled": True, "last_applied_hash": generate_id()},
            )
        for path in paths:
            blueprint = next(item for item in blueprints_find() if item.path == path)
            check_blueprint_v1_file(blueprint)
            instance = BlueprintInstance.objects.get(path=path)
            self.assertEqual(instance.status, BlueprintInstanceStatus.SUCCESSFUL)
            self.assertEqual(instance.last_applied_hash, blueprint.hash)

    @patch_flag(Setup, False)
    def test_not_setup(self):
        """The default admin objects are created while authentik isn't setup"""
        environ["AUTHENTIK_BOOTSTRAP_TOKEN"] = generate_id()

        self.upgrade(BOOTSTRAP_PATH)

        group = Group.objects.get(name=ADMIN_GROUP)
        self.assertTrue(group.is_superuser)
        user = User.objects.get(username=ADMIN_USERNAME)
        self.assertTrue(user.groups.filter(pk=group.pk).exists())
        self.assertTrue(Token.objects.filter(identifier=TOKEN_IDENTIFIER, user=user).exists())

    @patch_flag(Setup, False)
    def test_not_setup_events(self):
        """The default admin group exists after only applying the events blueprint"""
        self.upgrade(EVENTS_PATH)

        self.assertTrue(Group.objects.filter(name=ADMIN_GROUP).exists())

    @patch_flag(Setup, True)
    def test_setup_deleted(self):
        """Deleted default admin objects are not created again"""
        environ["AUTHENTIK_BOOTSTRAP_TOKEN"] = generate_id()

        self.upgrade(BOOTSTRAP_PATH, EVENTS_PATH)

        self.assertFalse(User.objects.filter(username=ADMIN_USERNAME).exists())
        self.assertFalse(Group.objects.filter(name=ADMIN_GROUP).exists())
        self.assertFalse(Token.objects.filter(identifier=TOKEN_IDENTIFIER).exists())

    @patch_flag(Setup, True)
    def test_setup_group_renamed(self):
        """A renamed default admin group is not created again"""
        group = Group.objects.create(name=generate_id(), is_superuser=True)

        self.upgrade(BOOTSTRAP_PATH, EVENTS_PATH)

        self.assertFalse(Group.objects.filter(name=ADMIN_GROUP).exists())
        group.refresh_from_db()
        self.assertTrue(group.is_superuser)

    @patch_flag(Setup, True)
    def test_setup_existing(self):
        """Default admin objects which still exist are left alone"""
        group = Group.objects.create(name=ADMIN_GROUP, is_superuser=True)
        user = User.objects.create(username=ADMIN_USERNAME, name=generate_id())
        user.groups.add(group)

        self.upgrade(BOOTSTRAP_PATH, EVENTS_PATH)

        self.assertEqual(User.objects.get(username=ADMIN_USERNAME).name, user.name)
        self.assertEqual(Group.objects.get(name=ADMIN_GROUP).pk, group.pk)

    @patch_flag(Setup, True)
    def test_setup_deleted_flow_closed(self):
        """The initial setup stays closed after the default admin user was deleted
        (CVE-2023-46249)"""
        self.upgrade("default/flow-oobe.yaml", BOOTSTRAP_PATH)
        self.assertFalse(User.objects.filter(username=ADMIN_USERNAME).exists())

        res = self.client.get(reverse("authentik_core:setup"))
        self.assertRedirects(
            res, reverse("authentik_core:root-redirect"), fetch_redirect_response=False
        )
        res = self.client.get(
            reverse("authentik_api:flow-executor", kwargs={"flow_slug": "initial-setup"})
        )
        self.assertEqual(res.json()["component"], "ak-stage-access-denied")
