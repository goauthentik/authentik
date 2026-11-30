"""API URLs"""

from authentik.enterprise.stages.webauthn_enrollment.api import WebAuthnEnrollmentViewSet

api_urlpatterns = [
    (
        "authenticators/admin/webauthn-enrollments",
        WebAuthnEnrollmentViewSet,
        "admin-webauthnenrollment",
    ),
]
