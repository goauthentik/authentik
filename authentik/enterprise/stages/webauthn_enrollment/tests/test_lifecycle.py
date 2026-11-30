"""Delegated WebAuthn enrollment: deletion, retention and record cleanup."""

from contextlib import contextmanager
from datetime import datetime, timedelta
from unittest.mock import patch

from django.urls import reverse
from rest_framework.test import APITestCase

from authentik.core.tasks import clean_expired_models
from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.enterprise.stages.webauthn_enrollment.models import WebAuthnEnrollment
from authentik.enterprise.stages.webauthn_enrollment.tests import license_patch
from authentik.enterprise.stages.webauthn_enrollment.tests import test_api as helpers
from authentik.stages.authenticator_webauthn.models import (
    AuthenticatorWebAuthnStage,
)

_license = license_patch()


def setUpModule():
    _license.start()


def tearDownModule():
    _license.stop()


class TestEnrollmentLifecycle(APITestCase):
    setUp = helpers.TestWebAuthnEnrollment.setUp
    begin = helpers.TestWebAuthnEnrollment.begin
    complete = helpers.TestWebAuthnEnrollment.complete
    credential_response = helpers.TestWebAuthnEnrollment.credential_response

    def delete_stage(self):
        return self.client.delete(
            reverse("authentik_api:authenticatorwebauthnstage-detail", kwargs={"pk": self.stage.pk})
        )

    def test_deleted_stage_preserves_completed_result_and_retry(self):
        begun = self.begin()
        _, response = self.credential_response(begun)
        completed = self.complete(begun.data["pk"], response)
        self.assertEqual(completed.status_code, 200)
        self.assertEqual(self.delete_stage().status_code, 204)
        replay = self.complete(begun.data["pk"], response)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data["device"], completed.data["device"])
        self.assertIsNone(replay.data["stage"])

    def test_deleted_stage_blocks_pending_completion_but_allows_cancellation(self):
        begun = self.begin()
        _, response = self.credential_response(begun)
        self.assertEqual(self.delete_stage().status_code, 204)
        rejected = self.complete(begun.data["pk"], response)
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(rejected.data["code"], "enrollment_policy_unavailable")
        cancelled = self.client.post(
            reverse(
                "authentik_api:admin-webauthnenrollment-cancel", kwargs={"pk": begun.data["pk"]}
            ),
            {},
            format="json",
        )
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.data["status"], "cancelled")
        self.assertIsNone(cancelled.data["device"])

    def test_deleted_stage_cannot_be_replaced_on_the_same_attempt(self):
        begun = self.begin()
        self.assertEqual(self.delete_stage().status_code, 204)
        replacement = AuthenticatorWebAuthnStage.objects.create(name="replacement-policy")
        rejected = self.begin(stage=replacement)
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(rejected.data["code"], "idempotency_conflict")
        fresh = self.begin(stage=replacement, key="replacement-attempt")
        self.assertEqual(fresh.status_code, 201)
        self.assertNotEqual(fresh.data["pk"], begun.data["pk"])

    def test_revoked_device_is_not_restored_after_stage_deletion(self):
        begun = self.begin()
        _, response = self.credential_response(begun)
        completed = self.complete(begun.data["pk"], response)
        self.assertEqual(self.delete_stage().status_code, 204)
        device_url = reverse(
            "authentik_api:admin-webauthndevice-detail", kwargs={"pk": completed.data["device"]}
        )
        self.assertEqual(self.client.delete(device_url).status_code, 204)
        rejected = self.complete(begun.data["pk"], response)
        self.assertEqual(rejected.status_code, 400)
        self.assertEqual(rejected.data["code"], "credential_revoked")
        self.assertEqual(self.client.get(device_url).status_code, 404)

    def test_deleting_issuer_preserves_completed_result_and_credential(self):
        begun = self.begin()
        _, response = self.credential_response(begun)
        completed = self.complete(begun.data["pk"], response)
        self.client.force_login(create_test_admin_user())
        deleted = self.client.delete(
            reverse("authentik_api:user-detail", kwargs={"pk": self.admin.pk})
        )
        self.assertEqual(deleted.status_code, 204)
        replay = self.complete(begun.data["pk"], response)
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.data["device"], completed.data["device"])
        device = self.client.get(
            reverse(
                "authentik_api:admin-webauthndevice-detail", kwargs={"pk": completed.data["device"]}
            )
        )
        self.assertEqual(device.status_code, 200)

    def test_deleting_target_removes_enrollment_and_credential(self):
        begun = self.begin()
        _, response = self.credential_response(begun)
        completed = self.complete(begun.data["pk"], response)
        deleted = self.client.delete(
            reverse("authentik_api:user-detail", kwargs={"pk": self.user.pk})
        )
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.complete(begun.data["pk"], response).status_code, 404)
        device = self.client.get(
            reverse(
                "authentik_api:admin-webauthndevice-detail", kwargs={"pk": completed.data["device"]}
            )
        )
        self.assertEqual(device.status_code, 404)

    def test_deleting_issuer_preserves_pending_attempt_without_transferring_ownership(self):
        begun = self.begin()
        _, response = self.credential_response(begun)
        administrator = create_test_admin_user()
        self.client.force_login(administrator)
        deleted = self.client.delete(
            reverse("authentik_api:user-detail", kwargs={"pk": self.admin.pk})
        )
        self.assertEqual(deleted.status_code, 204)
        detail = reverse(
            "authentik_api:admin-webauthnenrollment-detail", kwargs={"pk": begun.data["pk"]}
        )
        retained = self.client.get(detail)
        self.assertEqual(retained.status_code, 200)
        self.assertEqual(retained.data["status"], "pending")

        replacement = create_test_user()
        replacement.assign_perms_to_managed_role(
            [
                "authentik_stages_webauthn_enrollment.view_webauthnenrollment",
                "authentik_stages_webauthn_enrollment.change_webauthnenrollment",
                "authentik_stages_authenticator_webauthn.view_authenticatorwebauthnstage",
                "authentik_core.view_user",
                "authentik_core.enroll_user_webauthn",
            ]
        )
        self.client.force_login(replacement)
        self.assertEqual(self.client.get(detail).status_code, 200)
        self.assertEqual(self.complete(begun.data["pk"], response).status_code, 404)

        self.client.force_login(administrator)
        self.assertEqual(self.complete(begun.data["pk"], response).status_code, 200)


class TestEnrollmentRetention(APITestCase):
    setUp = helpers.TestWebAuthnEnrollment.setUp
    begin = helpers.TestWebAuthnEnrollment.begin
    complete = helpers.TestWebAuthnEnrollment.complete
    credential_response = helpers.TestWebAuthnEnrollment.credential_response

    @contextmanager
    def clock(self, instant):
        with (
            patch("authentik.enterprise.stages.webauthn_enrollment.api.now", return_value=instant),
            patch("authentik.lib.models.now", return_value=instant),
            patch("authentik.core.tasks.now", return_value=instant),
        ):
            yield

    def detail(self, pk):
        return self.client.get(
            reverse("authentik_api:admin-webauthnenrollment-detail", kwargs={"pk": pk})
        )

    def test_completed_result_is_kept_after_retention_window(self):
        """Completed records are permanent provenance for the enrolled credential."""
        self.client.force_authenticate(self.admin)
        begun = self.begin()
        _, response = self.credential_response(begun)
        completed = self.complete(begun.data["pk"], response)
        self.assertEqual(completed.status_code, 200)
        record = WebAuthnEnrollment.objects.get(pk=begun.data["pk"])
        self.assertFalse(record.expiring)
        self.assertEqual(record.requested_by, self.admin)
        deadline = datetime.fromisoformat(begun.data["expires"].replace("Z", "+00:00"))
        with self.clock(deadline + timedelta(days=365)):
            clean_expired_models.send()
            detail = self.detail(begun.data["pk"])
            self.assertEqual(detail.status_code, 200)
            self.assertEqual(detail.data["status"], "completed")
            self.assertEqual(detail.data["device"], completed.data["device"])
            self.assertEqual(self.complete(begun.data["pk"], response).status_code, 200)
            listed = self.client.get(
                reverse("authentik_api:admin-webauthnenrollment-list"),
                {"device": completed.data["device"]},
            )
            self.assertEqual([row["pk"] for row in listed.data["results"]], [begun.data["pk"]])

    def test_retention_cutoff_hides_records_before_worker_cleanup(self):
        self.client.force_authenticate(self.admin)
        begun = self.begin()
        deadline = datetime.fromisoformat(begun.data["expires"].replace("Z", "+00:00"))
        with self.clock(deadline + timedelta(days=30, seconds=1)):
            self.assertEqual(self.detail(begun.data["pk"]).status_code, 404)
            listed = self.client.get(reverse("authentik_api:admin-webauthnenrollment-list"))
            self.assertEqual(listed.data["results"], [])

    def test_expired_idempotency_key_rejects_until_cleanup_without_affecting_other_callers(self):
        self.client.force_authenticate(self.admin)
        begun = self.begin()
        deadline = datetime.fromisoformat(begun.data["expires"].replace("Z", "+00:00"))
        with self.clock(deadline + timedelta(days=30, seconds=1)):
            rejected = self.begin()
            self.assertEqual(rejected.status_code, 400)
            self.assertEqual(rejected.data["code"], "enrollment_expired")
            self.assertEqual(self.begin(key="fresh-request").status_code, 201)
            self.client.force_authenticate(create_test_admin_user())
            other = self.begin()
            self.assertEqual(other.status_code, 201)
            self.assertNotEqual(other.data["pk"], begun.data["pk"])
            clean_expired_models.send()
            self.assertEqual(self.detail(other.data["pk"]).status_code, 200)
            self.client.force_authenticate(self.admin)
            replacement = self.begin()
            self.assertEqual(replacement.status_code, 201)
            self.assertNotEqual(replacement.data["pk"], begun.data["pk"])

    def test_pending_and_cancelled_records_remain_until_retention_ends(self):
        self.client.force_authenticate(self.admin)
        pending = self.begin(key="pending")
        cancelled = self.begin(key="cancelled")
        self.assertEqual(
            self.client.post(
                reverse(
                    "authentik_api:admin-webauthnenrollment-cancel",
                    kwargs={"pk": cancelled.data["pk"]},
                )
            ).status_code,
            200,
        )
        deadline = datetime.fromisoformat(cancelled.data["expires"].replace("Z", "+00:00"))
        with self.clock(deadline + timedelta(seconds=1)):
            clean_expired_models.send()
            self.assertEqual(self.detail(pending.data["pk"]).data["status"], "expired")
            self.assertEqual(self.detail(cancelled.data["pk"]).data["status"], "cancelled")
        with self.clock(deadline + timedelta(days=30, seconds=1)):
            clean_expired_models.send()
            self.assertEqual(self.detail(pending.data["pk"]).status_code, 404)
            self.assertEqual(self.detail(cancelled.data["pk"]).status_code, 404)
