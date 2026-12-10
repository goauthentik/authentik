"""Delegated WebAuthn enrollment: authorization, visibility and endpoint checks."""

from datetime import timedelta
from unittest.mock import patch

from django.urls import reverse
from django.utils.timezone import now
from rest_framework.test import APITestCase
from webauthn.helpers.base64url_to_bytes import base64url_to_bytes

from authentik.core.models import Group, Token, TokenIntents, UserTypes
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.enterprise.stages.webauthn_enrollment.tests import license_patch
from authentik.enterprise.stages.webauthn_enrollment.tests import test_api as helpers
from authentik.lib.generators import generate_id
from authentik.rbac.apps import EnableCustomPermissions
from authentik.rbac.models import PermissionCheck
from authentik.stages.authenticator_webauthn.models import AuthenticatorWebAuthnStage
from authentik.stages.authenticator_webauthn.tests.credentials import SoftwareES256Credential

APP = "authentik_stages_authenticator_webauthn"
ENROLLMENT_APP = "authentik_stages_webauthn_enrollment"


_license = license_patch()


def setUpModule():
    _license.start()


def tearDownModule():
    _license.stop()


class TestEnrollmentAuthorization(APITestCase):
    """A previously issued challenge does not preserve revoked authority."""

    def setUp(self):
        self.caller = create_test_user(type=UserTypes.SERVICE_ACCOUNT)
        self.user = create_test_user()
        self.stage = AuthenticatorWebAuthnStage.objects.create(name=generate_id())
        self.caller.assign_perms_to_managed_role(
            [
                f"{ENROLLMENT_APP}.add_webauthnenrollment",
                f"{ENROLLMENT_APP}.change_webauthnenrollment",
                f"{ENROLLMENT_APP}.view_webauthnenrollment",
            ]
        )
        self.caller.assign_perms_to_managed_role("authentik_core.enroll_user_webauthn", self.user)
        self.caller.assign_perms_to_managed_role("authentik_core.view_user", self.user)
        self.caller.assign_perms_to_managed_role(
            f"{APP}.view_authenticatorwebauthnstage", self.stage
        )
        # Session authentication reloads the caller for every HTTP request; do
        # not force-authenticate a stale User carrying a permission cache.
        self.client.force_login(self.caller)

    def begin_for(self, user):
        return self.client.post(
            reverse("authentik_api:admin-webauthnenrollment-begin"),
            {"user": user.pk, "stage": str(self.stage.pk), "idempotency_key": generate_id()},
            format="json",
        )

    def test_view_and_device_creation_permissions_do_not_grant_enrollment_authority(self):
        self.caller.remove_perms_from_managed_role("authentik_core.enroll_user_webauthn", self.user)
        self.caller.assign_perms_to_managed_role(f"{APP}.add_webauthndevice")
        self.assertEqual(self.begin_for(self.user).status_code, 403)

    def test_enrollment_authority_is_scoped_to_the_target_user(self):
        other = create_test_user()
        self.caller.assign_perms_to_managed_role("authentik_core.view_user", other)
        self.assertEqual(self.begin_for(other).status_code, 403)
        self.assertEqual(self.begin_for(self.user).status_code, 201)
        self.caller.assign_perms_to_managed_role("authentik_core.enroll_user_webauthn", other)
        self.assertEqual(self.begin_for(other).status_code, 201)

    def test_global_enrollment_authority_still_requires_target_visibility(self):
        other = create_test_user()
        self.caller.assign_perms_to_managed_role("authentik_core.enroll_user_webauthn")
        self.assertEqual(self.begin_for(other).status_code, 403)
        self.caller.assign_perms_to_managed_role("authentik_core.view_user", other)
        self.assertEqual(self.begin_for(other).status_code, 201)

    def test_issuer_can_cancel_after_losing_enrollment_authority(self):
        original = self.prepare(completed=False)
        self.caller.remove_perms_from_managed_role("authentik_core.enroll_user_webauthn", self.user)
        self.assertEqual(self.complete().status_code, 403)
        cancelled = self.client.post(
            reverse("authentik_api:admin-webauthnenrollment-cancel", kwargs={"pk": original["pk"]})
        )
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.data["status"], "cancelled")

    def prepare(self, completed):
        begun = self.client.post(
            reverse("authentik_api:admin-webauthnenrollment-begin"),
            {"user": self.user.pk, "stage": str(self.stage.pk), "idempotency_key": generate_id()},
            format="json",
        )
        self.assertEqual(begun.status_code, 201)
        self.detail_url = reverse(
            "authentik_api:admin-webauthnenrollment-detail", kwargs={"pk": begun.data["pk"]}
        )
        self.complete_url = reverse(
            "authentik_api:admin-webauthnenrollment-complete",
            kwargs={"pk": begun.data["pk"]},
        )
        credential = SoftwareES256Credential(begun.data["rp_id"], begun.data["origin"])
        self.body = {
            "response": credential.registration_response(
                base64url_to_bytes(begun.data["registration"]["challenge"])
            )
        }
        if completed:
            accepted = self.complete()
            self.assertEqual(accepted.status_code, 200)
        inspected = self.client.get(self.detail_url)
        self.assertEqual(inspected.status_code, 200)
        return inspected.data

    def complete(self):
        return self.client.post(self.complete_url, self.body, format="json")

    def test_api_token_revocation_and_rotation_preserve_attempt_ownership(self):
        self.client.logout()
        token = Token.objects.create(
            identifier=generate_id(),
            user=self.caller,
            intent=TokenIntents.INTENT_API,
            expiring=False,
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token.key}")
        original = self.prepare(completed=False)
        token.delete()
        self.assertEqual(self.complete().status_code, 403)
        replacement = Token.objects.create(
            identifier=generate_id(),
            user=self.caller,
            intent=TokenIntents.INTENT_API,
            expiring=False,
        )
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {replacement.key}")
        self.assertEqual(self.client.get(self.detail_url).data, original)
        completed = self.complete()
        self.assertEqual(completed.status_code, 200)
        self.assertEqual(completed.data["status"], "completed")
        self.assertEqual(self.complete().data, completed.data)

    def assert_rejected_without_changing_attempt(self, expected_status, original):
        rejected = self.complete()
        self.assertEqual(rejected.status_code, expected_status)
        inspected = self.client.get(self.detail_url)
        self.assertEqual(inspected.status_code, 200)
        self.assertEqual(inspected.data, original)

    def permission_revocation(self, permission, obj=None):
        for completed in (False, True):
            with self.subTest(completed=completed):
                original = self.prepare(completed)
                self.caller.remove_perms_from_managed_role(permission, obj)
                try:
                    self.assert_rejected_without_changing_attempt(403, original)
                finally:
                    self.caller.assign_perms_to_managed_role(permission, obj)
                accepted = self.complete()
                self.assertEqual(accepted.status_code, 200)
                self.assertEqual(accepted.data["status"], "completed")
                if completed:
                    self.assertEqual(accepted.data, original)
                replay = self.complete()
                self.assertEqual(replay.status_code, 200)
                self.assertEqual(replay.data, accepted.data)

    def test_revoked_completion_permission_blocks_completion_and_replay(self):
        self.permission_revocation(f"{ENROLLMENT_APP}.change_webauthnenrollment")

    def test_revoked_enrollment_authority_blocks_completion_and_replay(self):
        self.permission_revocation("authentik_core.enroll_user_webauthn", self.user)

    def test_revoked_target_access_blocks_completion_and_replay(self):
        self.permission_revocation("authentik_core.view_user", self.user)

    def test_revoked_stage_access_blocks_completion_and_replay(self):
        self.permission_revocation(f"{APP}.view_authenticatorwebauthnstage", self.stage)

    def test_deleted_stage_does_not_bypass_remaining_replay_authority(self):
        original = self.prepare(completed=True)
        self.client.force_login(create_test_admin_user())
        deleted = self.client.delete(
            reverse("authentik_api:authenticatorwebauthnstage-detail", kwargs={"pk": self.stage.pk})
        )
        self.assertEqual(deleted.status_code, 204)
        self.client.force_login(self.caller)
        replay = self.complete()
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data["device"], original["device"])
        self.assertIsNone(replay.data["stage"])
        for permission, obj in (
            ("authentik_core.view_user", self.user),
            (f"{ENROLLMENT_APP}.change_webauthnenrollment", None),
        ):
            with self.subTest(permission=permission):
                self.caller.remove_perms_from_managed_role(permission, obj)
                try:
                    self.assertEqual(self.complete().status_code, 403)
                finally:
                    self.caller.assign_perms_to_managed_role(permission, obj)

    def test_disabled_target_blocks_completion_and_replay(self):
        for completed in (False, True):
            with self.subTest(completed=completed):
                original = self.prepare(completed)
                self.user.is_active = False
                self.user.save(update_fields=["is_active"])
                try:
                    self.assert_rejected_without_changing_attempt(400, original)
                finally:
                    self.user.is_active = True
                    self.user.save(update_fields=["is_active"])
                accepted = self.complete()
                self.assertEqual(accepted.status_code, 200)
                self.assertEqual(accepted.data["status"], "completed")
                if completed:
                    self.assertEqual(accepted.data, original)

    def test_global_issuer_cannot_enroll_superusers(self):
        self.caller.assign_perms_to_managed_role("authentik_core.enroll_user_webauthn")
        privileged = Group.objects.create(name=generate_id(), is_superuser=True)
        child = Group.objects.create(name=generate_id())
        child.parents.add(privileged)
        for membership in (privileged, child):
            with self.subTest(inherited=membership == child):
                self.user.ak_groups.add(membership)
                try:
                    self.assertEqual(self.begin_for(self.user).status_code, 403)
                finally:
                    self.user.ak_groups.remove(membership)
        self.assertEqual(self.begin_for(self.user).status_code, 201)

    def test_target_promotion_blocks_completion_and_replay(self):
        privileged = Group.objects.create(name=generate_id(), is_superuser=True)
        for completed in (False, True):
            with self.subTest(completed=completed):
                original = self.prepare(completed)
                self.user.ak_groups.add(privileged)
                try:
                    self.assert_rejected_without_changing_attempt(403, original)
                finally:
                    self.user.ak_groups.remove(privileged)
                self.assertEqual(self.complete().status_code, 200)

    def test_superuser_issuer_can_enroll_superusers_until_demoted(self):
        privileged = Group.objects.create(name=generate_id(), is_superuser=True)
        self.user.ak_groups.add(privileged)
        self.caller.ak_groups.add(privileged)
        for completed in (False, True):
            with self.subTest(completed=completed):
                original = self.prepare(completed)
                self.caller.ak_groups.remove(privileged)
                try:
                    self.assert_rejected_without_changing_attempt(403, original)
                finally:
                    self.caller.ak_groups.add(privileged)
                self.assertEqual(self.complete().status_code, 200)


class TestEnrollmentAdministration(APITestCase):
    setUp = TestEnrollmentAuthorization.setUp
    prepare = TestEnrollmentAuthorization.prepare
    complete = TestEnrollmentAuthorization.complete

    def test_operator_and_connector_can_inspect_cancel_but_not_complete_another_attempt(self):
        for user_type in (UserTypes.INTERNAL, UserTypes.SERVICE_ACCOUNT):
            with self.subTest(user_type=user_type):
                self.client.force_login(self.caller)
                begun = self.prepare(completed=False)
                operator = create_test_user(type=user_type)
                operator.assign_perms_to_managed_role(
                    [
                        f"{ENROLLMENT_APP}.view_webauthnenrollment",
                        f"{ENROLLMENT_APP}.change_webauthnenrollment",
                        "authentik_core.enroll_user_webauthn",
                        "authentik_core.view_user",
                        f"{APP}.view_authenticatorwebauthnstage",
                    ]
                )
                self.client.force_login(operator)
                detail = self.client.get(self.detail_url)
                self.assertEqual(detail.status_code, 200)
                self.assertNotIn("registration", detail.data)
                listing = self.client.get(reverse("authentik_api:admin-webauthnenrollment-list"))
                self.assertIn(str(begun["pk"]), [str(row["pk"]) for row in listing.data["results"]])
                self.assertEqual(self.complete().status_code, 404)
                cancelled = self.client.post(
                    reverse(
                        "authentik_api:admin-webauthnenrollment-cancel", kwargs={"pk": begun["pk"]}
                    )
                )
                self.assertEqual(cancelled.status_code, 200)
                self.assertEqual(cancelled.data["status"], "cancelled")
                self.client.force_login(self.caller)
                self.assertEqual(self.complete().status_code, 400)


PREFIX = "authenticators/admin/webauthn-enrollments"


class TestEnrollmentEndpointChecks(APITestCase):
    prepare = TestEnrollmentAuthorization.prepare
    complete = TestEnrollmentAuthorization.complete

    def setUp(self):
        TestEnrollmentAuthorization.setUp(self)
        previous = EnableCustomPermissions.get()
        EnableCustomPermissions.set(True)
        self.addCleanup(EnableCustomPermissions.set, previous)

    def check(self, endpoint, expression):
        return PermissionCheck.objects.create(
            name=generate_id(), endpoints=[endpoint], expression=expression
        )

    def test_object_check_can_deny_completion_without_consuming_attempt(self):
        original = self.prepare(completed=False)
        check = self.check(
            f"{PREFIX}:complete",
            "def has_object_permission(request, obj):\n    return False",
        )
        self.assertEqual(self.complete().status_code, 403)
        self.assertEqual(self.client.get(self.detail_url).data, original)
        check.delete()
        self.assertEqual(self.complete().status_code, 200)

    def test_object_check_can_deny_cancellation(self):
        original = self.prepare(completed=False)
        self.check(
            f"{PREFIX}:cancel",
            "def has_object_permission(request, obj):\n    return False",
        )
        url = reverse(
            "authentik_api:admin-webauthnenrollment-cancel", kwargs={"pk": original["pk"]}
        )
        self.assertEqual(self.client.post(url, {}, format="json").status_code, 403)
        self.assertEqual(self.client.get(self.detail_url).data, original)

    def test_native_list_check_hides_enrollments_from_list_and_retrieve(self):
        self.prepare(completed=False)
        self.check(
            f"{PREFIX}:list", "def narrow_list(request, queryset):\n    return queryset.none()"
        )
        listed = self.client.get(reverse("authentik_api:admin-webauthnenrollment-list"))
        self.assertEqual(listed.status_code, 200)
        self.assertEqual(listed.data["results"], [])
        self.assertEqual(self.client.get(self.detail_url).status_code, 404)

    def test_target_and_stage_list_policies_are_rechecked_at_completion(self):
        self.prepare(completed=False)
        for endpoint in ("core/users:list", "stages/authenticator/webauthn:list"):
            with self.subTest(endpoint=endpoint):
                check = self.check(
                    endpoint, "def narrow_list(request, queryset):\n    return queryset.none()"
                )
                try:
                    self.assertEqual(self.complete().status_code, 403)
                finally:
                    check.delete()
        self.assertEqual(self.complete().status_code, 200)

    def test_widening_list_cannot_transfer_another_issuers_attempt(self):
        owned = self.prepare(completed=False)
        self.client.force_login(create_test_admin_user())
        other = self.client.post(
            reverse("authentik_api:admin-webauthnenrollment-begin"),
            {"user": self.user.pk, "stage": str(self.stage.pk), "idempotency_key": "other-issuer"},
            format="json",
        )
        self.assertEqual(other.status_code, 201)
        self.client.force_login(self.caller)
        self.caller.remove_perms_from_managed_role(
            "authentik_stages_webauthn_enrollment.change_webauthnenrollment"
        )
        for action in ("retrieve", "complete", "cancel"):
            self.check(
                f"{PREFIX}:{action}",
                "def has_permission(request):\n    raise PermissionCheckSkipException\n"
                "def has_object_permission(request, obj):\n    raise PermissionCheckSkipException",
            )
        self.check(
            f"{PREFIX}:list",
            "def widen_list(request, queryset):\n    return queryset.model.objects.all()",
        )
        listed = self.client.get(reverse("authentik_api:admin-webauthnenrollment-list"))
        self.assertEqual(listed.status_code, 200)
        self.assertCountEqual(
            [str(item["pk"]) for item in listed.data["results"]],
            [str(owned["pk"]), str(other.data["pk"])],
        )
        for action in ("detail", "complete", "cancel"):
            with self.subTest(action=action):
                url = reverse(
                    f"authentik_api:admin-webauthnenrollment-{action}",
                    kwargs={"pk": other.data["pk"]},
                )
                response = (
                    self.client.get(url)
                    if action == "detail"
                    else self.client.post(
                        url, self.body if action == "complete" else {}, format="json"
                    )
                )
                self.assertEqual(response.status_code, 404 if action == "complete" else 200)
        # An explicit administrator override does not transfer completion ownership.
        self.assertEqual(self.complete().status_code, 200)

    def test_request_check_can_deny_begin_despite_role_grants(self):
        self.check(f"{PREFIX}:begin", "def has_permission(request):\n    return False")
        begun = self.client.post(
            reverse("authentik_api:admin-webauthnenrollment-begin"),
            {"user": self.user.pk, "stage": str(self.stage.pk), "idempotency_key": "denied-begin"},
            format="json",
        )
        self.assertEqual(begun.status_code, 403)

    def test_hidden_attempt_does_not_return_options_through_begin_retry(self):
        url = reverse("authentik_api:admin-webauthnenrollment-begin")
        body = {
            "user": self.user.pk,
            "stage": str(self.stage.pk),
            "idempotency_key": "hidden-retry",
        }
        begun = self.client.post(url, body, format="json")
        self.assertEqual(begun.status_code, 201)
        self.check(
            f"{PREFIX}:list", "def narrow_list(request, queryset):\n    return queryset.none()"
        )
        self.assertEqual(self.client.post(url, body, format="json").status_code, 404)


class TestEnrollmentFieldRules(APITestCase):
    """Check list and retrieve using a scoped service account, not a superuser."""

    setUp = TestEnrollmentAuthorization.setUp
    begin = helpers.TestWebAuthnEnrollment.begin

    def test_hidden_status_stays_hidden_after_expiry(self):
        previous = EnableCustomPermissions.get()
        EnableCustomPermissions.set(True)
        self.addCleanup(EnableCustomPermissions.set, previous)
        PermissionCheck.objects.create(
            name="enrollment-status",
            endpoints=[
                "authenticators/admin/webauthn-enrollments:list",
                "authenticators/admin/webauthn-enrollments:retrieve",
            ],
            expression="def hidden_fields(request, obj):\n    return {'status'}",
        )
        begun = self.begin()
        self.assertEqual(begun.status_code, 201)
        detail = reverse(
            "authentik_api:admin-webauthnenrollment-detail", kwargs={"pk": begun.data["pk"]}
        )
        listing = reverse("authentik_api:admin-webauthnenrollment-list")
        for instant in (now(), now() + timedelta(minutes=10)):
            with (
                self.subTest(instant=instant),
                patch(
                    "authentik.enterprise.stages.webauthn_enrollment.api.now",
                    return_value=instant,
                ),
            ):
                result = self.client.get(detail)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()["status"], "")
                result = self.client.get(listing)
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()["results"][0]["status"], "")

        self.client.force_login(create_test_admin_user())
        with patch(
            "authentik.enterprise.stages.webauthn_enrollment.api.now",
            return_value=now() + timedelta(minutes=10),
        ):
            result = self.client.get(detail)
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["status"], "expired")
