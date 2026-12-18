from datetime import datetime
from typing import Any

from django.db.models import Model, Q
from django.http import HttpRequest
from django.utils.timezone import now
from jwt import PyJWTError, decode, encode
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import PermissionDenied
from rest_framework.request import Request
from structlog.stdlib import get_logger

from authentik.api.authentication import VirtualUser, validate_auth
from authentik.core.middleware import CTX_AUTH_VIA
from authentik.core.models import User
from authentik.crypto.apps import MANAGED_KEY
from authentik.crypto.models import CertificateKeyPair
from authentik.endpoints.connectors.agent.models import AgentConnector, DeviceToken, EnrollmentToken
from authentik.endpoints.models import Device
from authentik.lib.tracing import active_tracer
from authentik.lib.utils.time import timedelta_from_string
from authentik.policies.engine import PolicyEngine
from authentik.policies.models import PolicyBindingModel
from authentik.providers.oauth2.models import AccessToken, JWTAlgorithms, OAuth2Provider

LOGGER = get_logger()
PLATFORM_ISSUER = "goauthentik.io/platform"


class DeviceUser(VirtualUser):

    username = "authentik:endpoints:device"

    def has_perm(self, perm: str, obj: Model | None = None) -> bool:
        if perm in [
            "authentik_core.view_user",
            "authentik_core.view_group",
        ]:
            return True
        return False


class AgentEnrollmentAuth(BaseAuthentication):

    @active_tracer().instrument()
    def authenticate(self, request: Request) -> tuple[User, Any] | None:
        auth = get_authorization_header(request)
        key = validate_auth(auth)
        token = EnrollmentToken.objects.filter(key=key).first()
        if not token:
            raise PermissionDenied()
        if not token.connector.enabled:
            raise PermissionDenied()
        CTX_AUTH_VIA.set("endpoint_token_enrollment")
        return (DeviceUser(), token)


class AgentAuth(BaseAuthentication):

    @active_tracer().instrument()
    def authenticate(self, request: Request) -> tuple[User, Any] | None:
        auth = get_authorization_header(request)
        key = validate_auth(auth, format="bearer+agent")
        if not key:
            return None
        device_token = DeviceToken.objects.filter(key=key).first()
        if not device_token:
            raise PermissionDenied()
        if not device_token.device.connector.enabled:
            raise PermissionDenied()
        if device_token.device.device.is_expired:
            raise PermissionDenied()
        CTX_AUTH_VIA.set("endpoint_token")
        return (DeviceUser(), device_token)


def agent_auth_issue_token(
    device: Device, connector: AgentConnector, user: User, **kwargs
) -> tuple[str | None, datetime | None]:
    kp = CertificateKeyPair.objects.filter(managed=MANAGED_KEY).first()
    if not kp:
        return None, None
    exp = now() + timedelta_from_string(connector.auth_session_duration)
    token = encode(
        {
            "iss": PLATFORM_ISSUER,
            "aud": str(device.pk),
            "iat": int(now().timestamp()),
            "exp": int(exp.timestamp()),
            "preferred_username": user.username,
            **kwargs,
        },
        kp.private_key,
        headers={
            "kid": kp.kid,
        },
        algorithm=JWTAlgorithms.from_private_key(kp.private_key),
    )
    return token, exp


class DeviceAuthFedAuthentication(BaseAuthentication):

    @active_tracer().instrument()
    def authenticate(self, request):
        raw_token = validate_auth(get_authorization_header(request))
        if not raw_token:
            LOGGER.warning("Missing token")
            return None
        device = (
            Device.objects.filter(
                Q(
                    name=request.query_params.get("device"),
                )
                | Q(
                    **{
                        "deviceconnection__devicefactsnapshot__"
                        "data__vendor__goauthentik.io/platform__"
                        "ssh_host_keys__contains": request.query_params.get("device"),
                    }
                )
            )
            .distinct()
            .first()
        )
        if not device:
            LOGGER.warning("Couldn't find device")
            return None
        connectors_for_device = AgentConnector.objects.filter(device__in=[device])
        connector = connectors_for_device.first()
        providers = OAuth2Provider.objects.filter(agentconnector__in=connectors_for_device)
        federated_token = (
            AccessToken.objects.select_related(
                "provider__signing_key", "provider__secondary_signing_key", "user"
            )
            .filter(token=raw_token, provider__in=providers)
            .first()
        )
        if not federated_token:
            LOGGER.warning("Couldn't lookup provider")
            return None
        last_exc: Exception | None = None
        try:
            verification_keys = federated_token.provider.jwt_verification_keys
        except (ValueError, TypeError, AttributeError) as exc:
            last_exc = exc
            verification_keys = []
        for verification_key, alg in verification_keys:
            try:
                decode(
                    raw_token,
                    verification_key,
                    algorithms=[alg],
                    options={
                        "verify_aud": False,
                    },
                )
                LOGGER.info(
                    "successfully verified JWT with provider",
                    provider=federated_token.provider.name,
                )
                return (federated_token.user, (federated_token, device, connector))
            except (PyJWTError, ValueError, TypeError, AttributeError) as exc:
                last_exc = exc
        if last_exc is not None:
            LOGGER.warning(
                "failed to verify JWT", exc=last_exc, provider=federated_token.provider.name
            )
        return None


def check_device_policies(device: Device, user: User, request: HttpRequest):
    """Check policies bound to device group and device"""
    if device.access_group:
        result = check_pbm_policies(device.access_group, user, request)
        if result.passing:
            return result
    return check_pbm_policies(device, user, request)


def check_pbm_policies(pbm: PolicyBindingModel, user: User, request: HttpRequest):
    policy_engine = PolicyEngine(pbm, user, request)
    policy_engine.use_cache = False
    policy_engine.empty_result = False
    policy_engine.mode = pbm.policy_engine_mode
    policy_engine.build()
    result = policy_engine.result
    LOGGER.debug("PolicyAccessView user_has_access", user=user.username, result=result, pbm=pbm.pk)
    return result
