"""Validation stage challenge checking"""

from typing import TYPE_CHECKING, cast
from urllib.parse import urlencode

from cryptography.exceptions import InternalError, UnsupportedAlgorithm
from cryptography.hazmat.backends.openssl.backend import backend
from django.db import transaction
from django.http import HttpRequest
from django.http.response import Http404
from django.shortcuts import get_object_or_404
from django.utils.translation import gettext_lazy as _
from rest_framework.fields import CharField, ChoiceField, DateTimeField
from rest_framework.serializers import ValidationError
from structlog.stdlib import get_logger
from webauthn.authentication.generate_authentication_options import generate_authentication_options
from webauthn.authentication.verify_authentication_response import verify_authentication_response
from webauthn.helpers import parse_authentication_credential_json
from webauthn.helpers.base64url_to_bytes import base64url_to_bytes
from webauthn.helpers.exceptions import UnsupportedAlgorithm as WebAuthnUnsupportedAlgorithm
from webauthn.helpers.exceptions import UnsupportedPublicKey, WebAuthnException
from webauthn.helpers.options_to_json_dict import options_to_json_dict
from webauthn.helpers.structs import PublicKeyCredentialType, UserVerificationRequirement

from authentik.core.api.utils import JSONDictField, PassiveSerializer
from authentik.core.models import Application, User
from authentik.core.signals import login_failed
from authentik.events.middleware import audit_ignore
from authentik.events.models import Event, EventAction
from authentik.flows.planner import PLAN_CONTEXT_APPLICATION, FlowPlan
from authentik.flows.stage import StageView
from authentik.lib.utils.email import mask_email
from authentik.lib.utils.time import timedelta_from_string
from authentik.root.middleware import ClientIPMiddleware
from authentik.stages.authenticator import devices_for_user
from authentik.stages.authenticator.models import Device, ThrottlingMixin
from authentik.stages.authenticator_duo.models import AuthenticatorDuoStage, DuoDevice
from authentik.stages.authenticator_email.models import EmailDevice
from authentik.stages.authenticator_sms.models import SMSDevice
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage, DeviceClasses
from authentik.stages.authenticator_webauthn.algorithms import credential_key_type
from authentik.stages.authenticator_webauthn.models import UserVerification, WebAuthnDevice
from authentik.stages.authenticator_webauthn.stage import PLAN_CONTEXT_WEBAUTHN_CHALLENGE
from authentik.stages.authenticator_webauthn.utils import get_expected_origins, get_rp_id
from authentik.stages.password.stage import PLAN_CONTEXT_METHOD_ARGS

if TYPE_CHECKING:
    from authentik.stages.authenticator_validate.stage import AuthenticatorValidateStageView

LOGGER = get_logger()


class DeviceChallenge(PassiveSerializer):
    """Single device challenge"""

    device_class = ChoiceField(choices=DeviceClasses.choices)
    device_uid = CharField()
    challenge = JSONDictField()
    last_used = DateTimeField(allow_null=True)


def get_challenge_for_device(
    stage_view: AuthenticatorValidateStageView, stage: AuthenticatorValidateStage, device: Device
) -> dict:
    """Generate challenge for a single device"""
    if isinstance(device, WebAuthnDevice):
        return get_webauthn_challenge(stage_view, stage, device)
    if isinstance(device, EmailDevice):
        return {"email": mask_email(device.email)}
    # Code-based challenges have no hints
    return {}


def get_webauthn_challenge_without_user(
    stage_view: AuthenticatorValidateStageView, stage: AuthenticatorValidateStage
) -> dict:
    """Same as `get_webauthn_challenge`, but allows any client device. We can then later check
    who the device belongs to."""
    plan = cast(FlowPlan, stage_view.executor.plan)
    authentication_options = generate_authentication_options(
        rp_id=get_rp_id(stage_view.request),
        challenge=plan.context.get(PLAN_CONTEXT_WEBAUTHN_CHALLENGE),
        allow_credentials=[],
        user_verification=UserVerificationRequirement(stage.webauthn_user_verification),
    )
    plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = authentication_options.challenge

    options_dict = options_to_json_dict(authentication_options)
    if stage.webauthn_hints:
        options_dict["hints"] = list(stage.webauthn_hints)
    return options_dict


def get_webauthn_challenge(
    stage_view: AuthenticatorValidateStageView,
    stage: AuthenticatorValidateStage,
    device: WebAuthnDevice | None = None,
) -> dict:
    """Send the client a challenge that we'll check later"""
    allowed_credentials = []

    if device:
        # We want all the user's WebAuthn devices and merge their challenges
        for user_device in WebAuthnDevice.objects.filter(user=device.user).order_by("name"):
            user_device: WebAuthnDevice
            allowed_credentials.append(user_device.descriptor)

    plan = cast(FlowPlan, stage_view.executor.plan)
    authentication_options = generate_authentication_options(
        rp_id=get_rp_id(stage_view.request),
        challenge=plan.context.get(PLAN_CONTEXT_WEBAUTHN_CHALLENGE),
        allow_credentials=allowed_credentials,
        user_verification=UserVerificationRequirement(stage.webauthn_user_verification),
    )

    plan.context[PLAN_CONTEXT_WEBAUTHN_CHALLENGE] = authentication_options.challenge

    options_dict = options_to_json_dict(authentication_options)
    if stage.webauthn_hints:
        options_dict["hints"] = list(stage.webauthn_hints)
    return options_dict


def select_challenge(request: HttpRequest, device: Device | None):
    """Callback when the user selected a challenge in the frontend."""
    if isinstance(device, SMSDevice):
        select_challenge_sms(request, device)
    elif isinstance(device, EmailDevice):
        select_challenge_email(request, device)


def select_challenge_sms(request: HttpRequest, device: SMSDevice):
    """Send SMS"""
    device.generate_token()
    # generate_token() always sets a token
    device.stage.send(request, cast(str, device.token), device)


def select_challenge_email(request: HttpRequest, device: EmailDevice):
    """Send Email"""
    valid_secs: float = timedelta_from_string(device.stage.token_expiry).total_seconds()
    device.generate_token(valid_secs=valid_secs)
    device.stage.send(request, device)


def validate_challenge_code(
    code: str, stage_view: StageView, user: User, challenges: list[dict]
) -> Device:
    """Validate code-based challenges against eligible devices.

    TOTP and static challenges represent all of the user's devices of that class,
    while email and SMS challenges are bound to a specific device.
    """
    stage = cast(AuthenticatorValidateStage, stage_view.executor.current_stage)
    class_wide_challenges = {
        challenge["device_class"]
        for challenge in challenges
        if challenge["device_class"] in (DeviceClasses.TOTP, DeviceClasses.STATIC)
    }
    device_specific_challenges = {
        (challenge["device_class"], challenge["device_uid"])
        for challenge in challenges
        if challenge["device_class"] in (DeviceClasses.EMAIL, DeviceClasses.SMS)
    }

    # audit_ignore decorator to prevent them being logged during authentication,
    # and to send them via SSF

    with transaction.atomic(), audit_ignore():
        for device in devices_for_user(user, for_verify=True):
            device_class = DeviceClasses.from_model_label(device.model_label())
            if device_class not in stage.device_classes:
                continue
            if device_class in (DeviceClasses.TOTP, DeviceClasses.STATIC):
                # One challenge covers all enrolled devices of this class.
                if device_class not in class_wide_challenges:
                    continue
            elif device_class in (DeviceClasses.EMAIL, DeviceClasses.SMS):
                # Delivery-based codes must belong to the challenged device.
                if (device_class, str(device.pk)) not in device_specific_challenges:
                    continue
            else:
                # Other device classes cannot authenticate through the code field.
                continue
            if isinstance(device, ThrottlingMixin):
                throttling_factor = stage.get_throttling_factor(device_class)
                if throttling_factor is not None:
                    device.set_throttle_factor(throttling_factor)
            if device.verify_token(code):
                break
        else:
            device = None

    if not device:
        login_failed.send(
            sender=__name__,
            credentials={"username": user.username},
            request=stage_view.request,
            stage=stage_view.executor.current_stage,
            context={
                PLAN_CONTEXT_METHOD_ARGS: {
                    "device_class": DeviceClasses.TOTP.value,
                }
            },
        )
        raise ValidationError(
            _("Invalid Token. Please ensure the time on your device is accurate and try again.")
        )
    return device


def validate_challenge_webauthn(
    data: dict,
    stage_view: StageView,
    user: User,
    stage: AuthenticatorValidateStage | None = None,
) -> Device:
    """Validate WebAuthn Challenge"""
    request = stage_view.request
    plan = cast(FlowPlan, stage_view.executor.plan)
    challenge = plan.context.get(PLAN_CONTEXT_WEBAUTHN_CHALLENGE)
    # TODO(ty): the fallback assumes the current stage is an AuthenticatorValidateStage. The
    # identification stage passes its `webauthn_stage`, which is None when not configured, so
    # a posted passkey there falls back to the IdentificationStage and raises AttributeError.
    stage = stage or cast(AuthenticatorValidateStage, stage_view.executor.current_stage)

    if "MinuteMaid" in request.META.get("HTTP_USER_AGENT", ""):
        # Workaround for Android sign-in, when signing into Google Workspace on android while
        # adding the account to the system (not in Chrome), for some reason `type` is not set
        # so in that case we fall back to `public-key`
        # since that's the only option we support anyways
        data.setdefault("type", PublicKeyCredentialType.PUBLIC_KEY)
    try:
        credential = parse_authentication_credential_json(data)
    # py_webauthn wraps most decoding errors in InvalidAuthenticationResponse, but not those of
    # userHandle, which raise ValueError
    except (WebAuthnException, ValueError) as exc:
        LOGGER.warning("Invalid WebAuthn challenge response", exc=exc)
        raise ValidationError("Invalid device", "invalid") from None

    device = WebAuthnDevice.objects.filter(credential_id=credential.id).first()
    if not device:
        raise ValidationError("Invalid device", "invalid")
    # We can only check the device's user if the user we're given isn't anonymous
    # as this validation is also used for password-less login where webauthn is the very first
    # step done by a user. Only if this validation happens at a later stage we can check
    # that the device belongs to the user
    if not user.is_anonymous and device.user != user:
        raise ValidationError("Invalid device", "invalid")
    # When a device_type was set when creating the device (2024.4+), and we have a limitation,
    # make sure the device type is allowed.
    if (
        device.device_type
        and stage.webauthn_allowed_device_types.exists()
        and not stage.webauthn_allowed_device_types.filter(pk=device.device_type.pk).exists()
    ):
        raise ValidationError(
            _("Invalid device type. Contact your {brand} administrator for help.").format(
                # `brand` is set by BrandMiddleware
                brand=stage_view.request.brand.branding_title  # ty: ignore[missing-attribute]
            ),
            "invalid",
        )
    try:
        authentication_verification = verify_authentication_response(
            credential=credential,
            # A missing challenge (None) fails closed: py_webauthn compares it to the client's
            # challenge bytes and raises InvalidAuthenticationResponse
            expected_challenge=challenge,  # ty: ignore[invalid-argument-type]
            expected_rp_id=get_rp_id(request),
            expected_origin=get_expected_origins(
                request, stage.webauthn_additional_accepted_origins
            ),
            credential_public_key=base64url_to_bytes(device.public_key),
            credential_current_sign_count=device.sign_count,
            require_user_verification=stage.webauthn_user_verification == UserVerification.REQUIRED,
        )
    except (WebAuthnException, ValueError, InternalError, UnsupportedAlgorithm) as exc:
        error = _("Assertion failed")
        event_context = {}
        if isinstance(
            exc,
            ValueError
            | InternalError
            | UnsupportedAlgorithm
            | UnsupportedPublicKey
            | WebAuthnUnsupportedAlgorithm,
        ):
            # TODO: Remove when OpenSSL/FIPS is updated
            # The credential's public key could not be loaded or used because its algorithm has
            # no implementation in the current OpenSSL configuration, for example an Ed25519 or
            # ML-DSA credential under the validated FIPS provider. cryptography reports a missing
            # Ed25519 implementation as a key-length ValueError; py_webauthn wraps the ML-DSA
            # failure in UnsupportedPublicKey.
            key_type = credential_key_type(base64url_to_bytes(device.public_key))
            fips_enabled = backend._fips_enabled
            if fips_enabled:
                detail = f"Cannot log in with {key_type} security key while FIPS mode is enabled"
            else:
                detail = (
                    f"Cannot log in with {key_type} security key: the key type is not available "
                    "in the current OpenSSL configuration"
                )
            LOGGER.warning(
                detail, key_type=key_type, fips_enabled=fips_enabled, device=device, exc=exc
            )
            # The user gets a generic error; the details are for administrators in the log and
            # event. Event context keys containing "key" are masked, hence "algorithm".
            error = _("Invalid security key. Please re-register or contact an administrator.")
            event_context = {"message": detail, "algorithm": key_type, "fips_enabled": fips_enabled}
        else:
            LOGGER.warning("Assertion failed", exc=exc)
        login_failed.send(
            sender=__name__,
            credentials={"username": user.username},
            request=stage_view.request,
            stage=stage_view.executor.current_stage,
            context={
                PLAN_CONTEXT_METHOD_ARGS: {
                    "device": device,
                    "device_class": DeviceClasses.WEBAUTHN.value,
                    "device_type": device.device_type,
                },
                **event_context,
            },
        )
        raise ValidationError(error) from exc

    # Challenges are single-use. The generators reuse a pending challenge until an assertion
    # verifies, so consume it here for every caller before accepting another assertion.
    plan.context.pop(PLAN_CONTEXT_WEBAUTHN_CHALLENGE, None)
    with audit_ignore():
        device.set_sign_count(authentication_verification.new_sign_count)
    return device


def validate_challenge_duo(device_pk: int, stage_view: StageView, user: User) -> Device:
    """Duo authentication"""
    device = get_object_or_404(DuoDevice, pk=device_pk)
    if device.user != user:
        LOGGER.warning("device mismatch")
        raise Http404
    stage: AuthenticatorDuoStage = device.stage

    # Get additional context for push
    pushinfo = {
        str(_("Domain")): stage_view.request.get_host(),
    }
    plan = cast(FlowPlan, stage_view.executor.plan)
    if PLAN_CONTEXT_APPLICATION in plan.context:
        pushinfo[str(_("Application"))] = plan.context.get(
            PLAN_CONTEXT_APPLICATION, Application()
        ).name

    try:
        response = stage.auth_client().auth(
            "auto",
            user_id=device.duo_user_id,
            ipaddr=ClientIPMiddleware.get_client_ip(stage_view.request),
            type=_("{brand_name} Login request").format(
                # `brand` is set by BrandMiddleware
                brand_name=stage_view.request.brand.branding_title  # ty: ignore[missing-attribute]
            ),
            display_username=user.username,
            device="auto",
            pushinfo=urlencode(pushinfo),
        )
        # {'result': 'allow', 'status': 'allow', 'status_msg': 'Success. Logging you in...'}
        if response["result"] == "deny":
            LOGGER.debug("duo push response", result=response["result"], msg=response["status_msg"])
            login_failed.send(
                sender=__name__,
                credentials={"username": user.username},
                request=stage_view.request,
                stage=stage_view.executor.current_stage,
                context={
                    PLAN_CONTEXT_METHOD_ARGS: {
                        "device_class": DeviceClasses.DUO.value,
                        "duo_response": response,
                    }
                },
            )
            raise ValidationError("Duo denied access", code="denied")
        return device
    except RuntimeError as exc:
        Event.new(
            EventAction.CONFIGURATION_ERROR,
            message=f"Failed to DUO authenticate user: {str(exc)}",
            user=user,
        ).from_http(stage_view.request, user)
        raise ValidationError("Duo denied access", code="denied") from exc
