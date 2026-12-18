"""Authenticator Validation"""

from datetime import datetime
from hashlib import sha256

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.utils.timezone import now
from django.utils.translation import gettext_lazy as _
from jwt import PyJWTError, decode, encode
from rest_framework.fields import CharField, IntegerField, ListField, UUIDField
from rest_framework.serializers import ValidationError

from authentik.core.api.utils import JSONDictField, PassiveSerializer
from authentik.core.models import User
from authentik.events.middleware import audit_ignore
from authentik.events.models import Event, EventAction
from authentik.flows.challenge import ChallengeResponse, WithUserInfoChallenge
from authentik.flows.models import FlowDesignation, NotConfiguredAction, Stage
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER
from authentik.flows.stage import ChallengeStageView
from authentik.lib.utils.time import timedelta_from_string
from authentik.policies.reputation.signals import update_score
from authentik.root.install_id import get_install_id
from authentik.stages.authenticator import devices_for_user
from authentik.stages.authenticator.models import Device
from authentik.stages.authenticator_email.models import EmailDevice
from authentik.stages.authenticator_sms.models import SMSDevice
from authentik.stages.authenticator_validate.challenge import (
    DeviceChallenge,
    get_challenge_for_device,
    get_webauthn_challenge_without_user,
    select_challenge,
    validate_challenge_code,
    validate_challenge_duo,
    validate_challenge_webauthn,
)
from authentik.stages.authenticator_validate.models import AuthenticatorValidateStage, DeviceClasses
from authentik.stages.authenticator_webauthn.models import WebAuthnDevice
from authentik.stages.authenticator_webauthn.stage import PLAN_CONTEXT_WEBAUTHN_CHALLENGE
from authentik.stages.password.stage import PLAN_CONTEXT_METHOD, PLAN_CONTEXT_METHOD_ARGS

COOKIE_NAME_MFA = "authentik_mfa"

PLAN_CONTEXT_STAGES = "goauthentik.io/stages/authenticator_validate/stages"
PLAN_CONTEXT_DEVICE_CHALLENGES = "goauthentik.io/stages/authenticator_validate/device_challenges"


class SelectableStageSerializer(PassiveSerializer):
    """Serializer for stages which can be selected by users"""

    pk = UUIDField()
    name = CharField()
    verbose_name = CharField()
    meta_model_name = CharField()


class AuthenticatorValidationChallenge(WithUserInfoChallenge):
    """Authenticator challenge"""

    device_challenges = ListField(child=DeviceChallenge())
    component = CharField(default="ak-stage-authenticator-validate")
    configuration_stages = ListField(child=SelectableStageSerializer())


class AuthenticatorValidationChallengeResponse(ChallengeResponse):
    """Challenge used for Code-based and WebAuthn authenticators"""

    stage: AuthenticatorValidateStageView

    device: Device | None = None
    selected_device: SMSDevice | EmailDevice | None = None
    selected_stage_obj: Stage | None = None

    selected_challenge = DeviceChallenge(required=False)
    selected_stage = CharField(required=False)

    code = CharField(required=False)
    webauthn = JSONDictField(required=False)
    duo = IntegerField(required=False)
    component = CharField(default="ak-stage-authenticator-validate")

    def _challenge_allowed(self, classes: list[DeviceClasses], field: str):
        device_challenges: list[dict] = self.stage.executor.plan.context.get(
            PLAN_CONTEXT_DEVICE_CHALLENGES, []
        )
        if not any(x["device_class"] in classes for x in device_challenges):
            raise ValidationError({field: "No compatible device class allowed"})

    def _validate_selected_challenge(self, challenge: dict, *, resolve_delivery: bool):
        device_class = challenge.get("device_class", "")
        device_uid = str(challenge.get("device_uid", ""))
        device_challenges: list[dict] = self.stage.executor.plan.context.get(
            PLAN_CONTEXT_DEVICE_CHALLENGES, []
        )
        if not any(
            dc.get("device_class", "") == device_class
            and str(dc.get("device_uid", "")) == device_uid
            for dc in device_challenges
        ):
            raise ValidationError({"selected_challenge": "invalid challenge selected"})

        if not resolve_delivery:
            return
        if device_class == DeviceClasses.SMS:
            self.selected_device = self._resolve_delivery_device(SMSDevice, device_uid)
        elif device_class == DeviceClasses.EMAIL:
            self.selected_device = self._resolve_delivery_device(EmailDevice, device_uid)

    def _resolve_delivery_device(
        self, model: type[SMSDevice] | type[EmailDevice], device_uid: str
    ) -> SMSDevice | EmailDevice:
        pending_user = self.stage.get_pending_user()
        if not pending_user.pk:
            raise ValidationError({"selected_challenge": "invalid challenge selected"})
        try:
            device = model.objects.filter(pk=int(device_uid), user=pending_user).first()
        except ValueError:
            device = None
        if not device:
            raise ValidationError({"selected_challenge": "invalid challenge selected"})
        return device

    def _validate_selected_stage(self, stage_pk: str):
        current_stage: AuthenticatorValidateStage = self.stage.executor.current_stage
        if current_stage.not_configured_action != NotConfiguredAction.CONFIGURE:
            raise ValidationError({"selected_stage": "Selected stage is invalid"})
        if self.stage.executor.plan.context.get(PLAN_CONTEXT_DEVICE_CHALLENGES):
            raise ValidationError({"selected_stage": "Selected stage is invalid"})
        pending_user = self.stage.get_pending_user()
        if (
            pending_user
            and not pending_user.is_anonymous
            and self.stage.get_allowed_devices(pending_user)
        ):
            raise ValidationError({"selected_stage": "Selected stage is invalid"})
        stages: list[Stage] = self.stage.executor.plan.context.get(PLAN_CONTEXT_STAGES, [])
        selected = next((stage for stage in stages if str(stage.pk) == stage_pk), None)
        if (
            selected is None
            or not current_stage.configuration_stages.filter(pk=selected.pk).exists()
        ):
            raise ValidationError({"selected_stage": "Selected stage is invalid"})
        self.selected_stage_obj = selected

    def _verify_credential(self, field: str, attrs: dict):
        pending_user = self.stage.get_pending_user()
        try:
            if field == "code":
                self._challenge_allowed(
                    [
                        DeviceClasses.TOTP,
                        DeviceClasses.STATIC,
                        DeviceClasses.SMS,
                        DeviceClasses.EMAIL,
                    ],
                    field,
                )
                challenges = self.stage.executor.plan.context.get(
                    PLAN_CONTEXT_DEVICE_CHALLENGES, []
                )
                self.device = validate_challenge_code(
                    attrs["code"], self.stage, pending_user, challenges
                )
            elif field == "webauthn":
                self._challenge_allowed([DeviceClasses.WEBAUTHN], field)
                self.device = validate_challenge_webauthn(
                    attrs["webauthn"], self.stage, pending_user
                )
            else:
                self._challenge_allowed([DeviceClasses.DUO], field)
                self.device = validate_challenge_duo(attrs["duo"], self.stage, pending_user)
        except ValidationError as exc:
            if isinstance(exc.detail, dict):
                raise
            raise ValidationError({field: exc.detail}) from exc

    def validate(self, attrs: dict):
        credentials = [k for k in ("code", "webauthn", "duo") if k in attrs]
        has_stage = "selected_stage" in attrs
        has_challenge = "selected_challenge" in attrs
        if len(credentials) > 1:
            raise ValidationError("Multiple authentication methods provided")
        if has_stage and (credentials or has_challenge):
            raise ValidationError("Cannot combine selected_stage with device validation")
        if not (credentials or has_stage or has_challenge):
            raise ValidationError("Empty response")

        if has_stage:
            self._validate_selected_stage(attrs["selected_stage"])
            return attrs
        if has_challenge:
            self._validate_selected_challenge(
                attrs["selected_challenge"], resolve_delivery=not credentials
            )
        if credentials:
            self._verify_credential(credentials[0], attrs)
        return attrs


class AuthenticatorValidateStageView(ChallengeStageView):
    """Authenticator Validation"""

    response_class = AuthenticatorValidationChallengeResponse

    def get_allowed_devices(self, pending_user: User) -> list[Device]:
        """Return devices for `pending_user` that satisfy this stage's filters."""
        # When `pretend_user_exists` is enabled in the identification stage,
        # `pending_user` is an unsaved User instance without a PK.
        if not pending_user.pk:
            return []
        stage: AuthenticatorValidateStage = self.executor.current_stage
        user_devices = list(devices_for_user(pending_user))
        self.logger.debug("Got devices for user", devices=user_devices)
        allowed_webauthn_types = (
            set(stage.webauthn_allowed_device_types.values_list("pk", flat=True))
            if any(isinstance(device, WebAuthnDevice) for device in user_devices)
            else set()
        )
        allowed: list[Device] = []
        for device in user_devices:
            device_class = DeviceClasses.from_model_label(device.model_label())
            if device_class not in stage.device_classes:
                self.logger.debug("device class not allowed", device_class=device_class)
                continue
            if isinstance(device, SMSDevice) and device.is_hashed:
                self.logger.debug("Hashed SMS device, skipping", device=device)
                continue
            if (
                isinstance(device, WebAuthnDevice)
                and device.device_type_id
                and allowed_webauthn_types
                and device.device_type_id not in allowed_webauthn_types
            ):
                self.logger.debug(
                    "WebAuthn device type not allowed", device=device, type=device.device_type_id
                )
                continue
            allowed.append(device)
        return allowed

    def get_device_challenges(self, allowed_devices: list[Device]) -> list[dict]:
        """Get one challenge per allowed device class."""
        stage: AuthenticatorValidateStage = self.executor.current_stage
        challenges: list[dict] = []
        # Ensure only one challenge per device class; WebAuthn loops all WebAuthn devices itself.
        seen_classes: set[DeviceClasses] = set()
        for device in allowed_devices:
            device_class = DeviceClasses.from_model_label(device.model_label())
            if device_class in seen_classes:
                continue
            seen_classes.add(device_class)
            challenge = DeviceChallenge(
                data={
                    "device_class": device_class,
                    "device_uid": device.pk,
                    "challenge": get_challenge_for_device(self, stage, device),
                    "last_used": device.last_used,
                }
            )
            challenge.is_valid()
            challenges.append(challenge.data)
            self.logger.debug("adding challenge for device", challenge=challenge)
        return challenges

    def get_webauthn_challenge_without_user(self) -> list[dict]:
        """Get a WebAuthn challenge when no pending user is set."""
        challenge = DeviceChallenge(
            data={
                "device_class": DeviceClasses.WEBAUTHN,
                "device_uid": -1,
                "challenge": get_webauthn_challenge_without_user(
                    self,
                    self.executor.current_stage,
                ),
                "last_used": None,
            }
        )
        challenge.is_valid()
        return [challenge.data]

    def get(self, request: HttpRequest, *args, **kwargs) -> HttpResponse:  # noqa: PLR0911
        """Check if a user is set, and check if the user has any devices
        if not, we can skip this entire stage"""
        user = self.get_pending_user()
        stage: AuthenticatorValidateStage = self.executor.current_stage
        self.executor.plan.context.pop(PLAN_CONTEXT_STAGES, None)
        if user and not user.is_anonymous:
            allowed_devices = self.get_allowed_devices(user)
            if self.has_valid_mfa_cookie(allowed_devices):
                return self.executor.stage_ok()
            challenges = self.get_device_challenges(allowed_devices)
        else:
            if self.executor.flow.designation != FlowDesignation.AUTHENTICATION:
                self.logger.debug("Refusing passwordless flow in non-authentication flow")
                return self.executor.stage_ok()
            # Passwordless auth, with just webauthn
            if DeviceClasses.WEBAUTHN not in stage.device_classes:
                self.logger.debug("No pending user, continuing")
                return self.executor.stage_ok()
            self.logger.debug("Flow without user, getting generic webauthn challenge")
            challenges = self.get_webauthn_challenge_without_user()
        self.executor.plan.context[PLAN_CONTEXT_DEVICE_CHALLENGES] = challenges

        if challenges:
            return self.render_challenge(*args, **kwargs)

        # No allowed devices
        if stage.not_configured_action == NotConfiguredAction.SKIP:
            self.logger.debug("Authenticator not configured, skipping stage")
            return self.executor.stage_ok()
        if stage.not_configured_action == NotConfiguredAction.DENY:
            self.logger.debug("Authenticator not configured, denying")
            return self.executor.stage_invalid(_("No (allowed) MFA authenticator configured."))
        if stage.not_configured_action == NotConfiguredAction.CONFIGURE:
            self.logger.debug("Authenticator not configured, forcing configure")
            return self.prepare_stages(user)
        return self.render_challenge(*args, **kwargs)

    def prepare_stages(self, user: User) -> HttpResponse:
        """Check how the user can configure themselves. If no stages are set, return an error.
        If a single stage is set, insert that stage directly. If multiple are selected, include
        them in the challenge."""
        stage: AuthenticatorValidateStage = self.executor.current_stage
        stages = list(
            Stage.objects.filter(pk__in=stage.configuration_stages.all()).select_subclasses()
        )
        if not stages:
            Event.new(
                EventAction.CONFIGURATION_ERROR,
                message=(
                    "Authenticator validation stage is set to configure user "
                    "but no configuration flow is set."
                ),
                stage=self,
            ).from_http(self.request).set_user(user).save()
            return self.executor.stage_invalid()
        if len(stages) == 1:
            self.logger.debug("Single stage configured, auto-selecting", stage=stages[0])
            self.executor.plan.insert_stage(stages[0])
            return self.executor.stage_ok()
        self.executor.plan.context[PLAN_CONTEXT_STAGES] = stages
        return self.render_challenge()

    def cleanup(self):
        self.executor.plan.context.pop(PLAN_CONTEXT_DEVICE_CHALLENGES, None)
        self.executor.plan.context.pop(PLAN_CONTEXT_STAGES, None)
        self.executor.plan.context.pop(PLAN_CONTEXT_WEBAUTHN_CHALLENGE, None)

    def get_challenge(self) -> AuthenticatorValidationChallenge:
        challenges = self.executor.plan.context.get(PLAN_CONTEXT_DEVICE_CHALLENGES, [])
        stages = self.executor.plan.context.get(PLAN_CONTEXT_STAGES, [])
        stage_challenges = []
        for stage in stages:
            serializer = SelectableStageSerializer(
                data={
                    "pk": stage.pk,
                    "name": getattr(stage, "friendly_name", stage.name) or stage.name,
                    "verbose_name": str(stage._meta.verbose_name)
                    .replace("Setup Stage", "")
                    .strip(),
                    "meta_model_name": f"{stage._meta.app_label}.{stage._meta.model_name}",
                }
            )
            serializer.is_valid()
            stage_challenges.append(serializer.data)
        return AuthenticatorValidationChallenge(
            data={
                "component": "ak-stage-authenticator-validate",
                "device_challenges": challenges,
                "configuration_stages": stage_challenges,
            }
        )

    @property
    def cookie_jwt_key(self) -> str:
        """Signing key for MFA Cookie for this stage"""
        return sha256(
            f"{get_install_id()}:{self.executor.current_stage.pk.hex}".encode("ascii")
        ).hexdigest()

    def has_valid_mfa_cookie(self, allowed_devices: list[Device]) -> bool:
        """Check if an MFA cookie is set, valid, and matches an allowed device for this stage.

        `allowed_devices` must only contain devices for the current user that satisfy this
        stage's filters."""
        stage: AuthenticatorValidateStage = self.executor.current_stage
        threshold = timedelta_from_string(stage.last_auth_threshold)
        if threshold.total_seconds() <= 0 or COOKIE_NAME_MFA not in self.request.COOKIES:
            return False
        latest_allowed = datetime.now() + threshold
        try:
            payload = decode(self.request.COOKIES[COOKIE_NAME_MFA], self.cookie_jwt_key, ["HS256"])
            if payload["stage"] != stage.pk.hex:
                self.logger.warning("Invalid stage PK")
                return False
            if datetime.fromtimestamp(payload["exp"]) > latest_allowed:
                self.logger.warning("Expired MFA cookie")
                return False
            if not any(device.pk == payload["device"] for device in allowed_devices):
                self.logger.warning("Invalid device PK")
                return False
            self.logger.info("MFA has been used within threshold")
            return True
        except (PyJWTError, ValueError, TypeError) as exc:
            self.logger.info("Invalid mfa cookie for device", exc=exc)
            return False

    def set_valid_mfa_cookie(self, device: Device) -> HttpResponse:
        """Set an MFA cookie to allow users to skip MFA validation in this context (browser)

        The cookie is JWT which is signed with a hash of the secret key and the UID of the stage"""
        stage: AuthenticatorValidateStage = self.executor.current_stage
        delta = timedelta_from_string(stage.last_auth_threshold)
        if delta.total_seconds() < 1:
            self.logger.info("Not setting MFA cookie since threshold is not set.")
            return self.executor.stage_ok()
        expiry = datetime.now() + delta
        cookie_payload = {
            "device": device.pk,
            "stage": stage.pk.hex,
            "exp": expiry.timestamp(),
        }
        response = self.executor.stage_ok()
        cookie = encode(cookie_payload, self.cookie_jwt_key)
        response.set_cookie(
            COOKIE_NAME_MFA,
            cookie,
            expires=expiry,
            path=settings.SESSION_COOKIE_PATH,
            domain=settings.SESSION_COOKIE_DOMAIN,
            samesite=settings.SESSION_COOKIE_SAMESITE,
        )
        return response

    def challenge_invalid(self, response: AuthenticatorValidationChallengeResponse) -> HttpResponse:
        update_score(self.request, self.get_pending_user().username, -1)
        return super().challenge_invalid(response)

    def challenge_valid(self, response: AuthenticatorValidationChallengeResponse) -> HttpResponse:
        if response.selected_stage_obj is not None:
            self.logger.debug("Got selected stage, running that", stage=response.selected_stage_obj)
            # plan.insert_stage inserts at index 1, so when stage_ok pops 0,
            # the configuration stage is next
            self.executor.plan.insert_stage(response.selected_stage_obj)
            return self.executor.stage_ok()

        if response.device is None:
            if response.selected_device is not None:
                try:
                    select_challenge(self.request, response.selected_device)
                except ValidationError as exc:
                    errors = (
                        exc.detail
                        if isinstance(exc.detail, dict)
                        else {"selected_challenge": exc.detail}
                    )
                    return self.render_challenge(errors=errors)
            return self.render_challenge()

        self.executor.plan.context.setdefault(PLAN_CONTEXT_METHOD, "auth_mfa")
        self.executor.plan.context.setdefault(PLAN_CONTEXT_METHOD_ARGS, {})
        self.executor.plan.context[PLAN_CONTEXT_METHOD_ARGS].setdefault("mfa_devices", [])
        self.executor.plan.context[PLAN_CONTEXT_METHOD_ARGS]["mfa_devices"].append(response.device)
        with audit_ignore():
            response.device.last_used = now()
            response.device.save()

        user = self.executor.plan.context.get(PLAN_CONTEXT_PENDING_USER)
        if (
            not user
            and "webauthn" in response.validated_data
            and isinstance(response.device, WebAuthnDevice)
        ):
            self.logger.debug("Set user from user-less flow", user=response.device.user)
            self.executor.plan.context[PLAN_CONTEXT_PENDING_USER] = response.device.user
            # We already set a default method above so this needs to have higher priority
            self.executor.plan.context[PLAN_CONTEXT_METHOD] = "auth_webauthn_pwl"
            self.executor.plan.context[PLAN_CONTEXT_METHOD_ARGS].update(
                {
                    "device": response.device,
                    "device_type": response.device.device_type,
                }
            )
        return self.set_valid_mfa_cookie(response.device)
