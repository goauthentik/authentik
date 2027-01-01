"""WebAuthn stage"""

from dataclasses import dataclass
from typing import cast
from uuid import UUID

from cryptography.hazmat.primitives.serialization import Encoding
from cryptography.x509 import load_der_x509_certificate
from django.http import HttpRequest, HttpResponse
from django.http.request import QueryDict
from django.utils.translation import gettext_lazy as _
from rest_framework.fields import CharField
from rest_framework.serializers import ValidationError
from webauthn.helpers.base64url_to_bytes import base64url_to_bytes
from webauthn.helpers.bytes_to_base64url import bytes_to_base64url
from webauthn.helpers.exceptions import WebAuthnException
from webauthn.helpers.options_to_json_dict import options_to_json_dict
from webauthn.helpers.parse_attestation_object import parse_attestation_object
from webauthn.helpers.structs import (
    AttestationConveyancePreference,
    AuthenticatorAttachment,
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialCreationOptions,
    PublicKeyCredentialDescriptor,
    PublicKeyCredentialHint,
    ResidentKeyRequirement,
    UserVerificationRequirement,
)
from webauthn.registration.generate_registration_options import generate_registration_options
from webauthn.registration.verify_registration_response import (
    VerifiedRegistration,
    verify_registration_response,
)

from authentik.core.api.utils import JSONDictField
from authentik.core.models import User
from authentik.crypto.models import fingerprint_sha256
from authentik.flows.challenge import (
    Challenge,
    ChallengeResponse,
    WithUserInfoChallenge,
)
from authentik.flows.planner import FlowPlan
from authentik.flows.stage import ChallengeStageView
from authentik.stages.authenticator_webauthn.algorithms import PREFERRED_PUB_KEY_ALGS
from authentik.stages.authenticator_webauthn.models import (
    UNKNOWN_DEVICE_TYPE_AAGUID,
    AuthenticatorWebAuthnStage,
    UserVerification,
    WebAuthnDevice,
    WebAuthnDeviceType,
)
from authentik.stages.authenticator_webauthn.utils import get_expected_origins, get_rp_id

PLAN_CONTEXT_WEBAUTHN_CHALLENGE = "goauthentik.io/stages/authenticator_webauthn/challenge"
PLAN_CONTEXT_WEBAUTHN_ATTEMPT = "goauthentik.io/stages/authenticator_webauthn/attempt"


@dataclass
class VerifiedRegistrationData:
    registration: VerifiedRegistration
    attest_cert: str | None = None
    attest_cert_fingerprint: str | None = None


class AuthenticatorWebAuthnChallenge(WithUserInfoChallenge):
    """WebAuthn Challenge"""

    registration = JSONDictField()
    component = CharField(default="ak-stage-authenticator-webauthn")


class AuthenticatorWebAuthnChallengeResponse(ChallengeResponse):
    """WebAuthn Challenge response"""

    response = JSONDictField()
    component = CharField(default="ak-stage-authenticator-webauthn")

    request: HttpRequest
    user: User

    def validate_response(self, response: dict) -> VerifiedRegistrationData:
        """Validate webauthn challenge response"""
        # Set by get_response_instance(), the plan exists while a stage is executing
        stage_view = cast(AuthenticatorWebAuthnStageView, self.stage)
        challenge = cast(FlowPlan, stage_view.executor.plan).context[
            PLAN_CONTEXT_WEBAUTHN_CHALLENGE
        ]
        stage = cast(AuthenticatorWebAuthnStage, stage_view.executor.current_stage)

        try:
            registration: VerifiedRegistration = verify_registration_response(
                credential=response,
                expected_challenge=challenge,
                expected_rp_id=get_rp_id(self.request),
                expected_origin=get_expected_origins(
                    self.request, stage.additional_accepted_origins
                ),
                supported_pub_key_algs=PREFERRED_PUB_KEY_ALGS,
                require_user_verification=stage.user_verification == UserVerification.REQUIRED,
            )
        # py_webauthn does not wrap cryptography's ValueError when an attestation certificate
        # fails to parse, which happens with authenticators that ship non-DER certificates
        except (WebAuthnException, ValueError) as exc:
            stage_view.logger.warning("registration failed", exc=exc)
            raise ValidationError(
                "Registration failed. Please contact your administrator."
            ) from None

        registration_data = VerifiedRegistrationData(registration)

        att_obj = parse_attestation_object(registration.attestation_object)
        if (
            att_obj
            and att_obj.att_stmt
            and att_obj.att_stmt.x5c is not None
            and len(att_obj.att_stmt.x5c) > 0
        ):
            # android-key attestation verifies with OpenSSL, which accepts certificates that
            # cryptography rejects. The registration is valid, so only skip storing the certificate
            try:
                cert = load_der_x509_certificate(att_obj.att_stmt.x5c[0])
            except ValueError as exc:
                stage_view.logger.warning("failed to parse attestation certificate", exc=exc)
            else:
                registration_data.attest_cert = cert.public_bytes(
                    encoding=Encoding.PEM,
                ).decode("utf-8")
                registration_data.attest_cert_fingerprint = fingerprint_sha256(cert)

        if WebAuthnDevice.objects.filter(
            credential_id=bytes_to_base64url(registration.credential_id)
        ).exists():
            raise ValidationError("Credential ID already exists.")

        aaguid = registration.aaguid
        allowed_aaguids = stage.device_type_restrictions.values_list("aaguid", flat=True)
        if allowed_aaguids.exists():
            invalid_error = ValidationError(
                _("Invalid device type. Contact your {brand} administrator for help.").format(
                    # `brand` is set by BrandMiddleware
                    brand=stage_view.request.brand.branding_title  # ty: ignore[missing-attribute]
                )
            )
            # If there are any restrictions set and we didn't get an aaguid, invalid
            if not aaguid:
                raise invalid_error
            # If one of the restrictions is the "special" unknown device type UUID
            # but we do have a device type for the given aaguid, invalid
            if (
                UUID(UNKNOWN_DEVICE_TYPE_AAGUID) in allowed_aaguids
                and not WebAuthnDeviceType.objects.filter(aaguid=aaguid).exists()
            ):
                return registration_data
            # Otherwise just check if the given aaguid is in the allowed aaguids
            if UUID(aaguid) not in allowed_aaguids:
                raise invalid_error
        return registration_data


class AuthenticatorWebAuthnStageView(ChallengeStageView):
    """WebAuthn stage"""

    response_class = AuthenticatorWebAuthnChallengeResponse

    def get_challenge(self, *args, **kwargs) -> Challenge:
        stage = cast(AuthenticatorWebAuthnStage, self.executor.current_stage)
        plan = cast(FlowPlan, self.executor.plan)
        plan.context.setdefault(PLAN_CONTEXT_WEBAUTHN_ATTEMPT, 0)
        # clear flow variables prior to starting a new registration
        plan.context.pop(PLAN_CONTEXT_WEBAUTHN_CHALLENGE, None)
        user = self.get_pending_user()

        # library accepts none so we store null in the database, but if there is a value
        # set, cast it to string to ensure it's not a django class
        authenticator_attachment: AuthenticatorAttachment | None = None
        if stage.authenticator_attachment:
            authenticator_attachment = AuthenticatorAttachment(str(stage.authenticator_attachment))

        hints = [PublicKeyCredentialHint(h) for h in stage.hints] or None

        # For compatibility with older user agents that don't support hints,
        # auto-infer authenticatorAttachment from hints when not explicitly set.
        # https://w3c.github.io/webauthn/#enum-hints
        if hints and not authenticator_attachment:
            hint_values = set(stage.hints)
            cross_platform = {"security-key", "hybrid"}
            platform = {"client-device"}
            if hint_values <= cross_platform:
                authenticator_attachment = AuthenticatorAttachment.CROSS_PLATFORM
            elif hint_values <= platform:
                authenticator_attachment = AuthenticatorAttachment.PLATFORM

        rp_id = get_rp_id(self.request)

        # Let the authenticator itself refuse to register a credential it already holds for this
        # user. Only confirmed devices count; an unconfirmed one is not usable and must not block
        # re-enrolling the same authenticator.
        exclude_credentials = [
            PublicKeyCredentialDescriptor(id=base64url_to_bytes(credential_id))
            for credential_id in WebAuthnDevice.objects.filter(
                user=user, rp_id=rp_id, confirmed=True
            )
            .order_by("pk")
            .values_list("credential_id", flat=True)
        ]

        registration_options: PublicKeyCredentialCreationOptions = generate_registration_options(
            rp_id=rp_id,
            rp_name=self.request.brand.branding_title,  # ty: ignore[missing-attribute]
            user_id=user.uid.encode("utf-8"),
            user_name=user.username,
            user_display_name=user.name,
            authenticator_selection=AuthenticatorSelectionCriteria(
                resident_key=ResidentKeyRequirement(str(stage.resident_key_requirement)),
                user_verification=UserVerificationRequirement(str(stage.user_verification)),
                authenticator_attachment=authenticator_attachment,
            ),
            attestation=AttestationConveyancePreference.DIRECT,
            exclude_credentials=exclude_credentials,
            hints=hints,
            supported_pub_key_algs=PREFERRED_PUB_KEY_ALGS,
        )

        plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = registration_options.challenge
        return AuthenticatorWebAuthnChallenge(
            data={
                "registration": options_to_json_dict(registration_options),
            }
        )

    def get_response_instance(self, data: QueryDict) -> AuthenticatorWebAuthnChallengeResponse:
        response = cast(AuthenticatorWebAuthnChallengeResponse, super().get_response_instance(data))
        response.request = self.request
        response.user = self.get_pending_user()
        return response

    def challenge_invalid(self, response):
        stage = cast(AuthenticatorWebAuthnStage, self.executor.current_stage)
        plan = cast(FlowPlan, self.executor.plan)
        plan.context.setdefault(PLAN_CONTEXT_WEBAUTHN_ATTEMPT, 0)
        plan.context[PLAN_CONTEXT_WEBAUTHN_ATTEMPT] += 1
        if (
            stage.max_attempts > 0
            and plan.context[PLAN_CONTEXT_WEBAUTHN_ATTEMPT] >= stage.max_attempts
        ):
            return self.executor.stage_invalid(
                _("Exceeded maximum attempts. Contact your {brand} administrator for help.").format(
                    # `brand` is set by BrandMiddleware
                    brand=self.request.brand.branding_title  # ty: ignore[missing-attribute]
                )
            )
        return super().challenge_invalid(response)

    def challenge_valid(self, response: ChallengeResponse) -> HttpResponse:
        # Webauthn Challenge has already been validated
        webauthn_credential: VerifiedRegistrationData = response.validated_data["response"]
        name = "WebAuthn Device"
        device_type = WebAuthnDeviceType.objects.filter(
            aaguid=webauthn_credential.registration.aaguid
        ).first()
        if device_type and device_type.description:
            name = device_type.description
        WebAuthnDevice.objects.create(
            name=name,
            user=self.get_pending_user(),
            public_key=bytes_to_base64url(webauthn_credential.registration.credential_public_key),
            credential_id=bytes_to_base64url(webauthn_credential.registration.credential_id),
            sign_count=webauthn_credential.registration.sign_count,
            rp_id=get_rp_id(self.request),
            device_type=device_type,
            aaguid=webauthn_credential.registration.aaguid,
            attestation_certificate_pem=webauthn_credential.attest_cert,
            attestation_certificate_fingerprint=webauthn_credential.attest_cert_fingerprint,
        )
        # The registration challenge has been answered. Remove it, as the authenticator validation
        # stage uses the same key and keeps a pending challenge until it's answered
        cast(FlowPlan, self.executor.plan).context.pop(PLAN_CONTEXT_WEBAUTHN_CHALLENGE, None)
        return self.executor.stage_ok()
