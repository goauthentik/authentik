"""LDAP Source tests"""

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, PropertyMock, patch

from django.core.cache import cache
from django.db.models import Q
from django.test import TestCase
from ldap3.core.exceptions import LDAPInvalidFilterError
from ldap3.utils.conv import escape_filter_chars

from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import (
    Group,
    Session,
    SourceGroupMatchingModes,
    SourceUserMatchingModes,
    User,
)
from authentik.core.tests.utils import create_test_admin_user, create_test_session
from authentik.events.models import Event, EventAction
from authentik.lib.generators import generate_id, generate_key
from authentik.lib.sync.outgoing.exceptions import StopSync
from authentik.lib.utils.reflection import class_to_path
from authentik.sources.ldap.models import (
    GroupLDAPSourceConnection,
    LDAPSource,
    LDAPSourcePropertyMapping,
    UserLDAPSourceConnection,
)
from authentik.sources.ldap.sync.forward_delete_groups import GroupLDAPForwardDeletion
from authentik.sources.ldap.sync.forward_delete_users import (
    DELETE_CHUNK_SIZE,
    UserLDAPForwardDeletion,
)
from authentik.sources.ldap.sync.groups import GroupLDAPSynchronizer
from authentik.sources.ldap.sync.membership import (
    GroupHierarchyLDAPSynchronizer,
    MembershipLDAPSynchronizer,
)
from authentik.sources.ldap.sync.users import UserLDAPSynchronizer
from authentik.sources.ldap.sync.vendor.freeipa import FreeIPA
from authentik.sources.ldap.sync.vendor.ms_ad import MicrosoftActiveDirectory
from authentik.sources.ldap.tasks import (
    CACHE_KEY_SYNC_REQUESTED,
    ldap_sync,
    ldap_sync_page,
    ldap_sync_paginator,
)
from authentik.sources.ldap.tests.mock_ad import mock_ad_connection
from authentik.sources.ldap.tests.mock_freeipa import mock_freeipa_connection
from authentik.sources.ldap.tests.mock_slapd import (
    group_in_slapd_cn,
    group_in_slapd_uid,
    mock_slapd_connection,
    user_in_slapd_cn,
    user_in_slapd_uid,
)
from authentik.stages.password.models import PasswordDevice
from authentik.tasks.models import Task

LDAP_PASSWORD = generate_key()


class LDAPSyncTests(TestCase):
    """LDAP Sync tests"""

    @apply_blueprint("system/sources-ldap.yaml")
    def setUp(self):
        self.source: LDAPSource = LDAPSource.objects.create(
            name="ldap",
            slug="ldap",
            base_dn="dc=goauthentik,dc=io",
            additional_user_dn="ou=users",
            additional_group_dn="ou=groups",
        )

    def test_sync_missing_page(self):
        """Test sync with missing page"""
        connection = MagicMock(return_value=mock_ad_connection())
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync_page.send(self.source.pk, class_to_path(UserLDAPSynchronizer), "foo")

    def test_sync_error(self):
        """Test user sync"""
        self.source.base_dn = "dc=t,dc=goauthentik,dc=io"
        self.source.additional_user_dn = ""
        self.source.additional_group_dn = ""
        self.source.save()
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/ms")
            )
        )
        mapping = LDAPSourcePropertyMapping.objects.create(
            name="name",
            expression="q",
        )
        self.source.user_property_mappings.set([mapping])
        self.source.save()
        connection = MagicMock(return_value=mock_ad_connection())
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            user_sync = UserLDAPSynchronizer(self.source, Task())
            with self.assertRaises(StopSync):
                user_sync.sync_full()
            self.assertFalse(User.objects.filter(username="user0_sn").exists())
            self.assertFalse(User.objects.filter(username="user1_sn").exists())
        events = Event.objects.filter(
            action=EventAction.CONFIGURATION_ERROR,
            context__message="Failed to evaluate property mapping: 'name'",
            context__mapping__pk=mapping.pk.hex,
        )
        self.assertTrue(events.exists())

    def test_sync_mapping(self):
        """Test property mappings"""
        none = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return None"
        )
        byte_mapping = LDAPSourcePropertyMapping.objects.create(
            name=generate_id(), expression="return b''"
        )
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/ms")
            )
        )
        self.source.user_property_mappings.add(none, byte_mapping)
        connection = MagicMock(return_value=mock_ad_connection())

        # we basically just test that the mappings don't throw errors
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            user_sync = UserLDAPSynchronizer(self.source, Task())
            user_sync.sync_full()

    def test_sync_users_ad(self):
        """Test user sync"""
        self.source.base_dn = "dc=t,dc=goauthentik,dc=io"
        self.source.additional_user_dn = ""
        self.source.additional_group_dn = ""
        self.source.save()
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/ms")
            )
        )
        connection = MagicMock(return_value=mock_ad_connection())

        # Create the user beforehand so we can set attributes and check they aren't removed
        user = User.objects.create(
            username="erin.h",
            attributes={
                "foo": "bar",
            },
        )
        UserLDAPSourceConnection.objects.create(
            user=user,
            source=self.source,
            identifier="S-1-5-21-1955698215-2946288202-2760262721-1114",
        )

        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            user_sync = UserLDAPSynchronizer(self.source, Task())
            user_sync.sync_full()

            user.refresh_from_db()
            self.assertEqual(user.name, "Erin M. Hagens")
            self.assertEqual(user.attributes["foo"], "bar")
            self.assertTrue(user.is_active)
            self.assertEqual(user.path, "goauthentik.io/sources/ldap/ak-test")

            deactivated = User.objects.filter(username="deactivated.a").first()
            self.assertIsNotNone(deactivated)
            self.assertFalse(deactivated.is_active)

    def test_sync_ad_legacy(self):
        """Test user sync"""
        self.source.base_dn = "dc=t,dc=goauthentik,dc=io"
        self.source.additional_user_dn = ""
        self.source.additional_group_dn = ""
        self.source.save()
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/ms")
            )
        )
        self.source.group_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                managed="goauthentik.io/sources/ldap/default-name"
            )
        )
        connection = MagicMock(return_value=mock_ad_connection())

        # Create the user beforehand so we can set attributes and check they aren't removed
        user = User.objects.create(
            username="erin.h",
            attributes={
                "ldap_uniq": "S-1-5-21-1955698215-2946288202-2760262721-1114",
                "foo": "bar",
            },
        )
        group = Group.objects.create(
            name="Administrators", attributes={"ldap_uniq": "S-1-5-32-544", "foo": "bar"}
        )

        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            user_sync = UserLDAPSynchronizer(self.source, Task())
            user_sync.sync_full()
            group_sync = GroupLDAPSynchronizer(self.source, Task())
            group_sync.sync_full()

            user.refresh_from_db()
            group.refresh_from_db()

            self.assertEqual(user.name, "Erin M. Hagens")
            self.assertEqual(user.attributes["foo"], "bar")
            self.assertTrue(user.is_active)
            self.assertEqual(user.path, "goauthentik.io/sources/ldap/ak-test")
            self.assertTrue(
                UserLDAPSourceConnection.objects.filter(
                    source=self.source,
                    user=user,
                    identifier="S-1-5-21-1955698215-2946288202-2760262721-1114",
                ).exists()
            )

            deactivated = User.objects.filter(username="deactivated.a").first()
            self.assertIsNotNone(deactivated)
            self.assertFalse(deactivated.is_active)

            self.assertEqual(group.name, "Administrators")
            self.assertTrue(
                GroupLDAPSourceConnection.objects.filter(
                    source=self.source, group=group, identifier="S-1-5-32-544"
                ).exists()
            )
            self.assertEqual(group.attributes["foo"], "bar")

    def test_sync_users_openldap(self):
        """Test user sync"""
        self.source.object_uniqueness_field = "uid"
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/openldap")
            )
        )
        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            user_sync = UserLDAPSynchronizer(self.source, Task())
            user_sync.sync_full()
            self.assertTrue(User.objects.filter(username="user0_sn").exists())
            self.assertFalse(User.objects.filter(username="user1_sn").exists())

    def test_sync_users_openldap_link_existing(self):
        """Test that linking to an existing user persists the source connection"""
        self.source.object_uniqueness_field = "uid"
        self.source.user_matching_mode = SourceUserMatchingModes.USERNAME_LINK
        self.source.save()
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/openldap")
            )
        )
        existing = User.objects.create(username="user0_sn")
        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            UserLDAPSynchronizer(self.source, Task()).sync_full()
        self.assertTrue(
            UserLDAPSourceConnection.objects.filter(source=self.source, user=existing).exists()
        )

    def test_sync_users_freeipa_ish(self):
        """Test user sync (FreeIPA-ish), mainly testing vendor quirks"""
        self.source.object_uniqueness_field = "uid"
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/openldap")
            )
        )
        connection = MagicMock(return_value=mock_freeipa_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            user_sync = UserLDAPSynchronizer(self.source, Task())
            user_sync.sync_full()
            self.assertTrue(User.objects.filter(username="user0_sn").exists())
            self.assertFalse(User.objects.filter(username="user1_sn").exists())
            self.assertFalse(User.objects.get(username="user-nsaccountlock").is_active)

    def test_sync_users_freeipa_deactivate_deletes_sessions(self):
        """Test that a user deactivated by sync (nsaccountlock) has their sessions deleted"""
        self.source.object_uniqueness_field = "uid"
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/openldap")
            )
        )
        user = User.objects.create(username="user-nsaccountlock", is_active=True)
        UserLDAPSourceConnection.objects.create(
            user=user,
            source=self.source,
            identifier="user-nsaccountlock",
        )
        session = create_test_session(user)
        connection = MagicMock(return_value=mock_freeipa_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            user_sync = UserLDAPSynchronizer(self.source, Task())
            user_sync.sync_full()
            user.refresh_from_db()
            self.assertFalse(user.is_active)
            self.assertFalse(
                Session.objects.filter(session_key=session.session.session_key).exists()
            )

    def test_sync_groups_freeipa_memberOf(self):
        """Test group sync when membership is derived from memberOf user attribute"""
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.lookup_groups_from_user = True
        self.source.group_membership_field = "memberOf"
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/openldap")
            )
        )
        self.source.group_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                managed="goauthentik.io/sources/ldap/openldap-cn"
            )
        )
        connection = MagicMock(return_value=mock_freeipa_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            user_sync = UserLDAPSynchronizer(self.source, Task())
            user_sync.sync_full()
            group_sync = GroupLDAPSynchronizer(self.source, Task())
            group_sync.sync_full()
            membership_sync = MembershipLDAPSynchronizer(self.source, Task())
            membership_sync.sync_full()

            self.assertTrue(
                User.objects.filter(username="user4_sn").exists(), "User does not exist"
            )
            # Test if membership mapping based on memberOf works.
            memberof_group = Group.objects.filter(name="reverse-lookup-group")
            self.assertTrue(memberof_group.exists(), "Group does not exist")
            self.assertTrue(
                memberof_group.first().users.filter(username="user4_sn").exists(),
                "User not a member of the group",
            )

    def test_sync_groups_ad(self):
        """Test group sync"""
        self.source.base_dn = "dc=t,dc=goauthentik,dc=io"
        self.source.additional_user_dn = ""
        self.source.additional_group_dn = ""
        self.source.save()
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/ms")
            )
        )
        self.source.group_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                managed="goauthentik.io/sources/ldap/default-name"
            )
        )
        connection = MagicMock(return_value=mock_ad_connection())
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            _user = create_test_admin_user()
            parent_group = Group.objects.get(name=_user.username)
            self.source.sync_parent_group = parent_group
            self.source.save()
            group_sync = GroupLDAPSynchronizer(self.source, Task())
            group_sync.sync_full()
            membership_sync = MembershipLDAPSynchronizer(self.source, Task())
            membership_sync.sync_full()
            group: Group = Group.objects.filter(name="Test Group").first()
            self.assertIsNotNone(group)
            self.assertEqual(group.parents.first(), parent_group)

    def test_sync_groups_openldap(self):
        """Test group sync"""
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/openldap")
            )
        )
        self.source.group_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                managed="goauthentik.io/sources/ldap/openldap-cn"
            )
        )
        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            self.source.save()
            group_sync = GroupLDAPSynchronizer(self.source, Task())
            group_sync.sync_full()
            membership_sync = MembershipLDAPSynchronizer(self.source, Task())
            membership_sync.sync_full()
            group = Group.objects.filter(name="group1")
            self.assertTrue(group.exists())

    def test_sync_groups_openldap_link_existing(self):
        """Test that linking to an existing group persists the source connection"""
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.group_matching_mode = SourceGroupMatchingModes.NAME_LINK
        self.source.save()
        self.source.group_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                managed="goauthentik.io/sources/ldap/openldap-cn"
            )
        )
        existing = Group.objects.create(name="group1")
        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            GroupLDAPSynchronizer(self.source, Task()).sync_full()
        self.assertTrue(
            GroupLDAPSourceConnection.objects.filter(source=self.source, group=existing).exists()
        )

    def test_sync_groups_openldap_posix_group(self):
        """Test posix group sync"""
        self.source.object_uniqueness_field = "cn"
        self.source.group_membership_field = "memberUid"
        self.source.user_object_filter = "(objectClass=posixAccount)"
        self.source.group_object_filter = "(objectClass=posixGroup)"
        self.source.user_membership_attribute = "uid"
        self.source.user_property_mappings.set(
            [
                *LDAPSourcePropertyMapping.objects.filter(
                    Q(managed__startswith="goauthentik.io/sources/ldap/default")
                    | Q(managed__startswith="goauthentik.io/sources/ldap/openldap")
                ).all(),
                LDAPSourcePropertyMapping.objects.create(
                    name="name",
                    expression='return {"attributes": {"uid": list_flatten(ldap.get("uid"))}}',
                ),
            ]
        )
        self.source.group_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                managed="goauthentik.io/sources/ldap/openldap-cn"
            )
        )
        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            self.source.save()
            user_sync = UserLDAPSynchronizer(self.source, Task())
            user_sync.sync_full()
            group_sync = GroupLDAPSynchronizer(self.source, Task())
            group_sync.sync_full()
            membership_sync = MembershipLDAPSynchronizer(self.source, Task())
            membership_sync.sync_full()
            # Test if membership mapping based on memberUid works.
            posix_group = Group.objects.filter(name="group-posix").first()
            self.assertTrue(posix_group.users.filter(name="user-posix").exists())

    def test_sync_groups_openldap_posix_group_nonstandard_membership_attribute(self):
        """Test posix group sync"""
        self.source.object_uniqueness_field = "cn"
        self.source.group_membership_field = "memberUid"
        self.source.user_object_filter = "(objectClass=posixAccount)"
        self.source.group_object_filter = "(objectClass=posixGroup)"
        self.source.user_membership_attribute = "cn"
        self.source.user_property_mappings.set(
            [
                *LDAPSourcePropertyMapping.objects.filter(
                    Q(managed__startswith="goauthentik.io/sources/ldap/default")
                    | Q(managed__startswith="goauthentik.io/sources/ldap/openldap")
                ).all(),
                LDAPSourcePropertyMapping.objects.create(
                    name="name",
                    expression='return {"attributes": {"cn": list_flatten(ldap.get("cn"))}}',
                ),
            ]
        )
        self.source.group_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                managed="goauthentik.io/sources/ldap/openldap-cn"
            )
        )
        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            self.source.save()
            user_sync = UserLDAPSynchronizer(self.source, Task())
            user_sync.sync_full()
            group_sync = GroupLDAPSynchronizer(self.source, Task())
            group_sync.sync_full()
            membership_sync = MembershipLDAPSynchronizer(self.source, Task())
            membership_sync.sync_full()
            # Test if membership mapping based on memberUid works.
            posix_group = Group.objects.filter(name="group-posix").first()
            self.assertTrue(posix_group.users.filter(name="user-posix").exists())

    def test_sync_users_freeipa_krb_last_pwd_change_list(self):
        """Ensure list-valued krbLastPwdChange is handled correctly."""
        connection = MagicMock(return_value=mock_freeipa_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            user = User.objects.create(username=generate_id())
            PasswordDevice.set_password(user, "test-password")

            freeipa_sync = FreeIPA(self.source, Task())
            freeipa_sync.check_pwd_last_set(
                attributes={"krbLastPwdChange": [datetime.now(UTC)]},
                user=user,
                created=True,
            )

            user.refresh_from_db()
            self.assertFalse(user.has_usable_password())

    def test_sync_users_password_reset_once(self):
        """Test a directory password change resets the password once, not on every sync"""
        for syncer, attribute, mock in (
            (MicrosoftActiveDirectory, "pwdLastSet", mock_ad_connection()),
            (FreeIPA, "krbLastPwdChange", mock_freeipa_connection(LDAP_PASSWORD)),
        ):
            with (
                self.subTest(syncer=syncer.name()),
                patch(
                    "authentik.sources.ldap.models.LDAPSource.connection",
                    MagicMock(return_value=mock),
                ),
            ):
                user = User.objects.create(username=generate_id())
                PasswordDevice.set_password(user, generate_id())
                # FreeIPA stores whole seconds
                changed_at = (datetime.now(UTC) + timedelta(seconds=1)).replace(microsecond=0)
                vendor_sync = syncer(self.source, Task())

                vendor_sync.sync({attribute: changed_at}, User.objects.get(pk=user.pk), False)
                user = User.objects.get(pk=user.pk)
                self.assertFalse(user.has_usable_password())
                self.assertEqual(user.password_change_date, changed_at)
                session_hash = user.get_session_auth_hash()

                vendor_sync.sync({attribute: changed_at}, User.objects.get(pk=user.pk), False)
                self.assertEqual(User.objects.get(pk=user.pk).get_session_auth_hash(), session_hash)

    def test_sync_group_hierarchy_ad(self):
        """Test group hierarchy sync"""
        self.source.base_dn = "dc=t,dc=goauthentik,dc=io"
        self.source.additional_user_dn = ""
        self.source.additional_group_dn = ""
        self.source.sync_group_hierarchy = True
        self.source.save()
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/ms")
            )
        )
        self.source.group_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                managed="goauthentik.io/sources/ldap/default-name"
            )
        )
        connection = MagicMock(return_value=mock_ad_connection())
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            _user = create_test_admin_user()
            sync_parent_group = Group.objects.get(name=_user.username)
            self.source.sync_parent_group = sync_parent_group
            self.source.save()
            group_sync = GroupLDAPSynchronizer(self.source, Task())
            group_sync.sync_full()
            hierarchy_sync = GroupHierarchyLDAPSynchronizer(self.source, Task())
            hierarchy_sync.sync_full()
            child_group_name = "Domain Admins"
            parent_group_name = "Administrators"
            group: Group = Group.objects.filter(name=child_group_name).first()
            parent_ad_group = Group.objects.filter(name=parent_group_name).first()
            self.assertIsNotNone(group, f"Child group {child_group_name} not found")
            self.assertIsNotNone(parent_ad_group, f"Parent group {parent_group_name} not found")
            self.assertTrue(
                parent_ad_group in group.parents.all(),
                f"Parent group {parent_group_name} not synced as parent of {child_group_name}",
            )
            self.assertTrue(
                sync_parent_group in group.parents.all(),
                f"Additional parent group missing from {child_group_name}'s parents",
            )
            self.assertTrue(
                sync_parent_group in parent_ad_group.parents.all(),
                f"Additional parent group missing from {parent_group_name}'s parents",
            )

    def test_sync_group_hierarchy_ad_memberOf(self):
        """Test group hierarchy sync"""
        self.source.base_dn = "dc=t,dc=goauthentik,dc=io"
        self.source.additional_user_dn = ""
        self.source.additional_group_dn = ""
        self.source.sync_group_hierarchy = True
        self.source.lookup_groups_from_user = True
        self.source.group_membership_field = "memberOf"
        self.source.save()
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/ms")
            )
        )
        self.source.group_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                managed="goauthentik.io/sources/ldap/default-name"
            )
        )
        connection = MagicMock(return_value=mock_ad_connection())
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            _user = create_test_admin_user()
            sync_parent_group = Group.objects.get(name=_user.username)
            self.source.sync_parent_group = sync_parent_group
            self.source.save()
            group_sync = GroupLDAPSynchronizer(self.source, Task())
            group_sync.sync_full()
            hierarchy_sync = GroupHierarchyLDAPSynchronizer(self.source, Task())
            hierarchy_sync.sync_full()
            child_group_name = "Domain Admins"
            parent_group_name = "Administrators"
            group: Group = Group.objects.filter(name=child_group_name).first()
            parent_ad_group = Group.objects.filter(name=parent_group_name).first()
            self.assertIsNotNone(group, f"Child group {child_group_name} not found")
            self.assertIsNotNone(parent_ad_group, f"Parent group {parent_group_name} not found")
            self.assertTrue(
                parent_ad_group in group.parents.all(),
                f"Parent group {parent_group_name} not synced as parent of {child_group_name}",
            )
            self.assertTrue(
                sync_parent_group in group.parents.all(),
                f"Additional parent group missing from {child_group_name}'s parents",
            )
            self.assertTrue(
                sync_parent_group in parent_ad_group.parents.all(),
                f"Additional parent group missing from {parent_group_name}'s parents",
            )

    def test_tasks_ad(self):
        """Test Scheduled tasks"""
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/ms")
            )
        )
        self.source.save()
        connection = MagicMock(return_value=mock_ad_connection())
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)

    def test_tasks_openldap(self):
        """Test Scheduled tasks"""
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.user_property_mappings.set(
            LDAPSourcePropertyMapping.objects.filter(
                Q(managed__startswith="goauthentik.io/sources/ldap/default")
                | Q(managed__startswith="goauthentik.io/sources/ldap/openldap")
            )
        )
        self.source.save()
        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)

    def _sync_with_a_request_made_during_it(self, fail=False):
        """Run a sync; while it holds the lock, another sync is requested once (and skipped)"""
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.save()
        held_lock = MagicMock()
        held_lock.__enter__.return_value = False
        requested = []

        def paginate_and_request_another_sync(*args, **kwargs):
            if not requested:
                requested.append(True)
                with patch(
                    "authentik.sources.ldap.models.LDAPSource.sync_lock",
                    new_callable=PropertyMock,
                    return_value=held_lock,
                ):
                    ldap_sync.send(self.source.pk)
                self.assertTrue(cache.get(CACHE_KEY_SYNC_REQUESTED + self.source.slug))
                if fail:
                    raise ValueError("sync failed")
            return ldap_sync_paginator(*args, **kwargs)

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with (
            patch("authentik.sources.ldap.models.LDAPSource.connection", connection),
            patch(
                "authentik.sources.ldap.tasks.ldap_sync_paginator",
                side_effect=paginate_and_request_another_sync,
            ),
            patch.object(
                ldap_sync, "send_with_options", wraps=ldap_sync.send_with_options
            ) as send_with_options,
        ):
            ldap_sync.send(self.source.pk)
        return self._follow_up_runs(send_with_options)

    @staticmethod
    def _follow_up_runs(send_with_options):
        # send() goes through send_with_options too; only the follow-up run passes rel_obj
        return [call for call in send_with_options.call_args_list if "rel_obj" in call.kwargs]

    def test_sync_requested_while_running(self):
        """A sync requested while another one runs is run again afterwards, not dropped"""
        follow_ups = self._sync_with_a_request_made_during_it()

        self.assertEqual(len(follow_ups), 1)
        self.assertEqual(follow_ups[0].kwargs["args"], (self.source.pk,))
        self.assertIsNone(cache.get(CACHE_KEY_SYNC_REQUESTED + self.source.slug))

    def test_sync_requested_while_running_runs_after_a_failed_sync(self):
        """The requested sync still runs when the sync holding the lock fails"""
        follow_ups = self._sync_with_a_request_made_during_it(fail=True)

        self.assertEqual(len(follow_ups), 1)
        self.assertIsNone(cache.get(CACHE_KEY_SYNC_REQUESTED + self.source.slug))

    def test_sync_not_requested_runs_once(self):
        """Without a request made during the sync, it does not run again"""
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.save()
        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with (
            patch("authentik.sources.ldap.models.LDAPSource.connection", connection),
            patch.object(
                ldap_sync, "send_with_options", wraps=ldap_sync.send_with_options
            ) as send_with_options,
        ):
            ldap_sync.send(self.source.pk)
        self.assertEqual(self._follow_up_runs(send_with_options), [])
        self.assertIsNone(cache.get(CACHE_KEY_SYNC_REQUESTED + self.source.slug))

    def test_is_sync_running(self):
        """The sync status reads the lock without taking it"""
        self.assertFalse(self.source.is_sync_running())
        with self.source.sync_lock as lock_acquired:
            self.assertTrue(lock_acquired)
            self.assertTrue(self.source.is_sync_running())
        self.assertFalse(self.source.is_sync_running())

    def test_user_deletion(self):
        """Test user deletion"""
        user = User.objects.create_user(username="not-in-the-source")
        UserLDAPSourceConnection.objects.create(
            user=user, source=self.source, identifier="not-in-the-source"
        )
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.delete_not_found_objects = True
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)
        self.assertFalse(User.objects.filter(username="not-in-the-source").exists())

    def test_user_deletion_still_in_source(self):
        """Test that user is not deleted if it's still in the source"""
        username = user_in_slapd_cn
        identifier = user_in_slapd_uid
        user = User.objects.create_user(username=username)
        UserLDAPSourceConnection.objects.create(
            user=user, source=self.source, identifier=identifier
        )
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.delete_not_found_objects = True
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)
        self.assertTrue(User.objects.filter(username=username).exists())

    def test_user_deletion_no_sync(self):
        """Test that user is not deleted if sync_users is False"""
        user = User.objects.create_user(username="not-in-the-source")
        UserLDAPSourceConnection.objects.create(
            user=user, source=self.source, identifier="not-in-the-source"
        )
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.delete_not_found_objects = True
        self.source.sync_users = False
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)
        self.assertTrue(User.objects.filter(username="not-in-the-source").exists())

    def test_user_deletion_no_delete(self):
        """Test that user is not deleted if delete_not_found_objects is False"""
        user = User.objects.create_user(username="not-in-the-source")
        UserLDAPSourceConnection.objects.create(
            user=user, source=self.source, identifier="not-in-the-source"
        )
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)
        self.assertTrue(User.objects.filter(username="not-in-the-source").exists())

    def test_group_deletion(self):
        """Test group deletion"""
        group = Group.objects.create(name="not-in-the-source")
        GroupLDAPSourceConnection.objects.create(
            group=group, source=self.source, identifier="not-in-the-source"
        )
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.delete_not_found_objects = True
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)
        self.assertFalse(Group.objects.filter(name="not-in-the-source").exists())

    def test_group_deletion_still_in_source(self):
        """Test that group is not deleted if it's still in the source"""
        groupname = group_in_slapd_cn
        identifier = group_in_slapd_uid
        group = Group.objects.create(name=groupname)
        GroupLDAPSourceConnection.objects.create(
            group=group, source=self.source, identifier=identifier
        )
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.delete_not_found_objects = True
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)
        self.assertTrue(Group.objects.filter(name=groupname).exists())

    def test_group_deletion_no_sync(self):
        """Test that group is not deleted if sync_groups is False"""
        group = Group.objects.create(name="not-in-the-source")
        GroupLDAPSourceConnection.objects.create(
            group=group, source=self.source, identifier="not-in-the-source"
        )
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.delete_not_found_objects = True
        self.source.sync_groups = False
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)
        self.assertTrue(Group.objects.filter(name="not-in-the-source").exists())

    def test_group_deletion_no_delete(self):
        """Test that group is not deleted if delete_not_found_objects is False"""
        group = Group.objects.create(name="not-in-the-source")
        GroupLDAPSourceConnection.objects.create(
            group=group, source=self.source, identifier="not-in-the-source"
        )
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)
        self.assertTrue(Group.objects.filter(name="not-in-the-source").exists())

    def test_user_deletion_no_results(self):
        """Test that users are NOT deleted when the LDAP user search returns no results
        (e.g. a misconfigured filter or lost permissions). See #27586."""
        user = User.objects.create_user(username="not-in-the-source")
        UserLDAPSourceConnection.objects.create(
            user=user, source=self.source, identifier="not-in-the-source"
        )
        self.source.object_uniqueness_field = "uid"
        self.source.user_object_filter = "(uid=this-matches-nothing)"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.delete_not_found_objects = True
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)
        self.assertTrue(User.objects.filter(username="not-in-the-source").exists())
        self.assertTrue(
            Event.objects.filter(
                action=EventAction.CONFIGURATION_ERROR,
                context__message__icontains="no users",
            ).exists()
        )

    def test_group_deletion_no_results(self):
        """Test that groups are NOT deleted when the LDAP group search returns no results
        (e.g. a misconfigured filter or lost permissions). See #27586."""
        group = Group.objects.create(name="not-in-the-source")
        GroupLDAPSourceConnection.objects.create(
            group=group, source=self.source, identifier="not-in-the-source"
        )
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(cn=this-matches-nothing)"
        self.source.delete_not_found_objects = True
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)
        self.assertTrue(Group.objects.filter(name="not-in-the-source").exists())
        self.assertTrue(
            Event.objects.filter(
                action=EventAction.CONFIGURATION_ERROR,
                context__message__icontains="no groups",
            ).exists()
        )

    def test_user_deletion_no_identifiers(self):
        """Test that users are NOT deleted when the search returns entries but none of them
        have the configured uniqueness attribute"""
        user = User.objects.create_user(username=generate_id())
        UserLDAPSourceConnection.objects.create(
            user=user, source=self.source, identifier=user_in_slapd_uid
        )
        self.source.object_uniqueness_field = "employeeNumber"
        self.source.delete_not_found_objects = True
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            pages = UserLDAPForwardDeletion(self.source, Task()).get_objects()
            to_delete = [pk for page in pages for pk in page]
        self.assertNotIn(user.pk, to_delete)
        self.assertTrue(
            Event.objects.filter(
                action=EventAction.CONFIGURATION_ERROR,
                context__message__icontains="no users",
            ).exists()
        )

    def test_group_deletion_no_identifiers(self):
        """Test that groups are NOT deleted when the search returns entries but none of them
        have the configured uniqueness attribute"""
        group = Group.objects.create(name=generate_id())
        GroupLDAPSourceConnection.objects.create(
            group=group, source=self.source, identifier=group_in_slapd_uid
        )
        self.source.object_uniqueness_field = "employeeNumber"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.delete_not_found_objects = True
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            pages = GroupLDAPForwardDeletion(self.source, Task()).get_objects()
            to_delete = [pk for page in pages for pk in page]
        self.assertNotIn(group.pk, to_delete)
        self.assertTrue(
            Event.objects.filter(
                action=EventAction.CONFIGURATION_ERROR,
                context__message__icontains="no groups",
            ).exists()
        )

    def test_batch_deletion(self):
        """Test batch deletion"""
        BATCH_SIZE = DELETE_CHUNK_SIZE + 1
        for i in range(BATCH_SIZE):
            user = User.objects.create_user(username=f"not-in-the-source-{i}")
            group = Group.objects.create(name=f"not-in-the-source-{i}")
            group.users.add(user)
            UserLDAPSourceConnection.objects.create(
                user=user, source=self.source, identifier=f"not-in-the-source-{i}-user"
            )
            GroupLDAPSourceConnection.objects.create(
                group=group, source=self.source, identifier=f"not-in-the-source-{i}-group"
            )
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.delete_not_found_objects = True
        self.source.save()

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            ldap_sync.send(self.source.pk)

        self.assertFalse(User.objects.filter(username__startswith="not-in-the-source").exists())
        self.assertFalse(Group.objects.filter(name__startswith="not-in-the-source").exists())

    def _create_overlapping_source(self) -> LDAPSource:
        """Configure self.source for deletion and create a second source with the same
        directory and settings"""
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.delete_not_found_objects = True
        self.source.save()
        return LDAPSource.objects.create(
            name=generate_id(),
            slug=generate_id(),
            base_dn=self.source.base_dn,
            additional_user_dn=self.source.additional_user_dn,
            additional_group_dn=self.source.additional_group_dn,
            object_uniqueness_field=self.source.object_uniqueness_field,
            group_object_filter=self.source.group_object_filter,
            delete_not_found_objects=True,
        )

    def test_user_deletion_overlapping_sources(self):
        """Test that a concurrent sync of another source with the same identifiers does not
        cause users that are still in the directory to be deleted"""
        other_source = self._create_overlapping_source()
        user = User.objects.create_user(username=generate_id())
        UserLDAPSourceConnection.objects.create(
            user=user, source=self.source, identifier=user_in_slapd_uid
        )
        other_user = User.objects.create_user(username=generate_id())
        UserLDAPSourceConnection.objects.create(
            user=other_user, source=other_source, identifier=user_in_slapd_uid
        )
        # A connection whose identifier is genuinely absent from the directory, to prove the
        # deletion path actually ran and produced output (and the guard did not fire).
        absent_user = User.objects.create_user(username=generate_id())
        UserLDAPSourceConnection.objects.create(
            user=absent_user, source=self.source, identifier="not-in-the-directory"
        )

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            # The deletion query is lazy, so the other source's run can mark its objects
            # between this source marking its objects and querying for unmarked ones.
            pages = UserLDAPForwardDeletion(self.source, Task()).get_objects()
            list(UserLDAPForwardDeletion(other_source, Task()).get_objects())
            to_delete = [pk for page in pages for pk in page]
        self.assertNotIn(user.pk, to_delete)
        self.assertIn(absent_user.pk, to_delete)

    def test_group_deletion_overlapping_sources(self):
        """Test that a concurrent sync of another source with the same identifiers does not
        cause groups that are still in the directory to be deleted"""
        other_source = self._create_overlapping_source()
        group = Group.objects.create(name=generate_id())
        GroupLDAPSourceConnection.objects.create(
            group=group, source=self.source, identifier=group_in_slapd_uid
        )
        other_group = Group.objects.create(name=generate_id())
        GroupLDAPSourceConnection.objects.create(
            group=other_group, source=other_source, identifier=group_in_slapd_uid
        )
        # A connection whose identifier is genuinely absent from the directory, to prove the
        # deletion path actually ran and produced output (and the guard did not fire).
        absent_group = Group.objects.create(name=generate_id())
        GroupLDAPSourceConnection.objects.create(
            group=absent_group, source=self.source, identifier="not-in-the-directory"
        )

        connection = MagicMock(return_value=mock_slapd_connection(LDAP_PASSWORD))
        with patch("authentik.sources.ldap.models.LDAPSource.connection", connection):
            # The deletion query is lazy, so the other source's run can mark its objects
            # between this source marking its objects and querying for unmarked ones.
            pages = GroupLDAPForwardDeletion(self.source, Task()).get_objects()
            list(GroupLDAPForwardDeletion(other_source, Task()).get_objects())
            to_delete = [pk for page in pages for pk in page]
        self.assertNotIn(group.pk, to_delete)
        self.assertIn(absent_group.pk, to_delete)

    def test_membership_sync_special_chars_in_group_dn(self):
        """Test membership synchronization with special characters in group DN"""
        self.source.object_uniqueness_field = "uid"
        self.source.group_object_filter = "(objectClass=groupOfNames)"
        self.source.lookup_groups_from_user = True
        self.source.group_membership_field = "memberOf"

        # Mock connection with group DN containing special characters
        mock_conn = MagicMock()

        # Simulate group with special characters in DN: parentheses, backslashes, asterisks
        special_group_dn = "cn=test(group),ou=groups,dc=example,dc=com"
        backslash_group_dn = "cn=test\\group,ou=groups,dc=example,dc=com"
        asterisk_group_dn = "cn=test*group,ou=groups,dc=example,dc=com"

        # Mock the paged_search method that would be called with the filter
        mock_standard = MagicMock()
        mock_conn.extend.standard = mock_standard

        # Test case 1: Group DN with parentheses
        with patch("authentik.sources.ldap.models.LDAPSource.connection", return_value=mock_conn):
            membership_sync = MembershipLDAPSynchronizer(self.source, Task())

            # Simulate group data with special characters in DN
            page_data = [{"dn": special_group_dn}]

            # This should not raise LDAPInvalidFilterError anymore
            try:
                membership_sync.sync(page_data)
                # Verify that the filter was properly escaped
                # The call should have been made with escaped characters
                mock_standard.paged_search.assert_called()
                call_args = mock_standard.paged_search.call_args
                search_filter = call_args[1]["search_filter"]
                # The parentheses should be escaped as \28 and \29
                self.assertIn("\\28", search_filter)  # Escaped (
                self.assertIn("\\29", search_filter)  # Escaped )
            except LDAPInvalidFilterError:
                self.fail("LDAPInvalidFilterError should not be raised with escaped filter")

        # Test case 2: Group DN with backslashes
        with patch("authentik.sources.ldap.models.LDAPSource.connection", return_value=mock_conn):
            membership_sync = MembershipLDAPSynchronizer(self.source, Task())
            page_data = [{"dn": backslash_group_dn}]

            try:
                membership_sync.sync(page_data)
                call_args = mock_standard.paged_search.call_args
                search_filter = call_args[1]["search_filter"]
                # The backslash should be escaped as \5c
                self.assertIn("\\5c", search_filter)  # Escaped \
            except LDAPInvalidFilterError:
                self.fail("LDAPInvalidFilterError should not be raised with escaped filter")

        # Test case 3: Group DN with asterisks
        with patch("authentik.sources.ldap.models.LDAPSource.connection", return_value=mock_conn):
            membership_sync = MembershipLDAPSynchronizer(self.source, Task())
            page_data = [{"dn": asterisk_group_dn}]

            try:
                membership_sync.sync(page_data)
                call_args = mock_standard.paged_search.call_args
                search_filter = call_args[1]["search_filter"]
                # The asterisk should be escaped as \2a
                self.assertIn("\\2a", search_filter)  # Escaped *
            except LDAPInvalidFilterError:
                self.fail("LDAPInvalidFilterError should not be raised with escaped filter")

    def test_escape_filter_chars_function(self):
        """Test the escape_filter_chars function directly"""

        # Test various special characters that need escaping
        test_cases = [
            ("test(group)", "test\\28group\\29"),  # parentheses
            ("test\\group", "test\\5cgroup"),  # backslash
            ("test*group", "test\\2agroup"),  # asterisk
            ("test(*)group", "test\\28\\2a\\29group"),  # multiple special chars
            ("normalgroup", "normalgroup"),  # no special chars
            ("", ""),  # empty string
        ]

        for input_str, expected in test_cases:
            with self.subTest(input_str=input_str):
                result = escape_filter_chars(input_str)
                self.assertEqual(result, expected)
