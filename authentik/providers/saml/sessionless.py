"""Signed HTTP-Redirect logout for browsers which don't send the authentik cookie.

The SP's signature authorizes ending exactly one session, identified by its SessionIndex.
The provider's invalidation flow runs through the flow planner on a detached copy of the
request, so the browser which delivered the message is never logged in or changed."""

from base64 import b64decode
from datetime import datetime, timedelta
from hashlib import sha256
from urllib.parse import unquote_plus
from xml.etree.ElementTree import ParseError  # nosec

import xmlsec
from defusedxml import ElementTree
from django.db import transaction
from django.http import (
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    HttpResponseRedirect,
    QueryDict,
)
from django.utils.html import format_html
from django.utils.timezone import now

from authentik.common.saml.constants import (
    NS_SAML_ASSERTION,
    NS_SAML_PROTOCOL,
    RSA_SHA1,
    RSA_SHA256,
    RSA_SHA384,
    RSA_SHA512,
    SIGN_ALGORITHM_TRANSFORM_MAP,
)
from authentik.common.saml.exceptions import CannotHandleAssertion
from authentik.common.saml.parsers.logout_request import LogoutRequest
from authentik.core.models import AuthenticatedSession, Session
from authentik.crypto.models import KeyType
from authentik.events.models import Event, EventAction
from authentik.flows.exceptions import EmptyFlowException, FlowNonApplicableException
from authentik.flows.markers import StageMarker
from authentik.flows.models import Flow, FlowStageBinding
from authentik.flows.planner import PLAN_CONTEXT_APPLICATION, FlowPlan, FlowPlanner
from authentik.flows.views.executor import FlowExecutorView
from authentik.providers.oauth2.models import OAuth2LogoutMethod, OAuth2SessionLogin
from authentik.providers.saml.models import (
    SAMLBindings,
    SAMLLogoutMethods,
    SAMLLogoutReceipt,
    SAMLSession,
)
from authentik.providers.saml.processors.logout_response_processor import LogoutResponseProcessor
from authentik.providers.saml.utils.encoding import decode_base64_and_inflate
from authentik.stages.user_logout.models import UserLogoutStage
from authentik.stages.user_logout.stage import UserLogoutStageView

MAX_CERTS = 8
MAX_QUERY = 65536
MAX_ID = 256
WINDOW = timedelta(minutes=5)
SKEW = timedelta(seconds=60)


class Rejected(Exception):
    """Do not expose the reason or the existence of a session to the caller."""


def compatible_flow(flow: Flow | None) -> bool:
    """Only User Logout stages can run without a user interacting with them.
    Policies are allowed, and are evaluated by the flow planner for each request."""
    if not flow:
        return False
    stages = [binding.stage for binding in FlowStageBinding.objects.filter(target=flow)]
    return bool(stages) and all(
        UserLogoutStage.objects.filter(pk=stage.pk).exists() for stage in stages
    )


def verify_redirect(request, provider, at):
    """Verify the original percent-encoded octets in SAML Bindings 3.4.4.1 order."""
    raw = request.META["QUERY_STRING"]
    if len(raw) > MAX_QUERY or not raw.isascii():
        raise Rejected
    parts = {}
    for item in raw.split("&"):
        key, sep, value = item.partition("=")
        if (
            not sep
            or key in parts
            or key not in {"SAMLRequest", "Signature", "SigAlg", "RelayState"}
        ):
            raise Rejected
        parts[key] = value
    if not all(parts.get(key) for key in ("SAMLRequest", "Signature", "SigAlg")):
        raise Rejected
    alg = unquote_plus(parts["SigAlg"], errors="strict")
    if alg not in (RSA_SHA256, RSA_SHA384, RSA_SHA512) and not (
        alg == RSA_SHA1 and provider.slo_allow_rsa_sha1
    ):
        raise Rejected
    signed = "&".join(
        f"{key}={parts[key]}" for key in ("SAMLRequest", "RelayState", "SigAlg") if key in parts
    )
    signature = b64decode(unquote_plus(parts["Signature"]), validate=True)
    certificates = list(provider.slo_verification_certificates.all()[: MAX_CERTS + 1])
    if not 1 <= len(certificates) <= MAX_CERTS:
        raise Rejected
    for pair in certificates:
        try:
            if pair.key_type != KeyType.RSA:
                continue
            cert = pair.certificate
            if not cert.not_valid_before_utc <= at < cert.not_valid_after_utc:
                continue
            ctx = xmlsec.SignatureContext()
            ctx.key = xmlsec.Key.from_memory(
                pair.certificate_data, xmlsec.constants.KeyDataFormatCertPem, None
            )
            ctx.verify_binary(signed.encode("ascii"), SIGN_ALGORITHM_TRANSFORM_MAP[alg], signature)
        except xmlsec.Error, ValueError:
            continue
        return unquote_plus(parts["SAMLRequest"]), (
            unquote_plus(parts["RelayState"], errors="strict") if "RelayState" in parts else None
        )
    raise Rejected


def instant(value):
    timestamp = datetime.fromisoformat(value)
    if timestamp.tzinfo is None or "T" not in value:
        raise Rejected
    return timestamp


def validated_request(request, provider, at):
    if request.method != "GET" or not request.is_secure():
        raise Rejected
    # The signed Destination has to be the endpoint which actually received the message
    destination = request.build_absolute_uri(request.path)
    payload, relay = verify_redirect(request, provider, at)
    root = ElementTree.fromstring(decode_base64_and_inflate(payload), forbid_dtd=True)
    protocol = f"{{{NS_SAML_PROTOCOL}}}"
    assertion = f"{{{NS_SAML_ASSERTION}}}"
    if (
        root.tag != protocol + "LogoutRequest"
        or root.get("Version") != "2.0"
        or root.get("Destination") != destination
        or not root.get("ID", "").strip()
        or len(root.get("ID")) > MAX_ID
        or [child.tag for child in root]
        != [assertion + "Issuer", assertion + "NameID", protocol + "SessionIndex"]
        or any(len(child) or not (child.text or "").strip() for child in root)
    ):
        raise Rejected
    issuer, name, index = root
    if (
        not provider.sp_issuer
        or issuer.text != provider.sp_issuer
        or set(name.attrib) - {"Format"}
        or not name.get("Format")
    ):
        raise Rejected
    issued = instant(root.get("IssueInstant", ""))
    if not at - WINDOW <= issued <= at + SKEW:
        raise Rejected
    if "NotOnOrAfter" in root.attrib and at >= instant(root.get("NotOnOrAfter")):
        raise Rejected
    return LogoutRequest(
        id=root.get("ID"),
        issuer=issuer.text,
        name_id=name.text,
        name_id_format=name.get("Format"),
        session_index=index.text,
        relay_state=relay,
    )


def logout_response(provider, message, issuer, partial):
    if not provider.sls_url:
        return HttpResponse(status=204)
    if not provider.sls_url.startswith("https://"):
        raise Rejected
    processor = LogoutResponseProcessor(
        provider, message, destination=provider.sls_url, issuer=issuer, partial=partial
    )
    if provider.sls_binding == SAMLBindings.REDIRECT:
        return HttpResponseRedirect(processor.get_redirect_url())
    relay = (
        format_html('<input type="hidden" name="RelayState" value="{}">', message.relay_state)
        if message.relay_state is not None
        else ""
    )
    return HttpResponse(
        format_html(
            '<form method="post" action="{}">'
            '<input type="hidden" name="SAMLResponse" value="{}">{}</form>'
            "<script>document.forms[0].submit()</script>",
            provider.sls_url,
            processor.encode_post(),
            relay,
        )
    )


class _DiscardMessages:
    """Stage policies may emit messages, but there is no browser to show them to"""

    def add(self, *args, **kwargs):
        pass


def detached_request(request: HttpRequest, target: AuthenticatedSession) -> HttpRequest:
    """Copy of `request` acting as the target session. It is never returned to the client,
    so no cookie for the target session can reach the browser."""
    # Same class as the original, so scheme and host are still derived the same way
    detached = request.__class__.__new__(request.__class__)
    detached.__dict__.update(request.__dict__)
    detached.GET = QueryDict()
    detached.COOKIES = {}
    detached.session = request.session.__class__(
        target.session.session_key,
        last_ip=target.session.last_ip,
        last_user_agent=target.session.last_user_agent,
    )
    detached.user = target.user
    detached.user_switching_token = None
    detached.user_switching_token_needs_update = False
    detached._messages = _DiscardMessages()
    return detached


def plan_logout(request: HttpRequest, provider) -> tuple[Flow, FlowPlan]:
    """Plan the invalidation flow for the target session, evaluating all policies"""
    flow = provider.invalidation_flow or request.brand.flow_invalidation
    if not flow:
        raise Rejected
    planner = FlowPlanner(flow)
    planner.use_cache = False
    plan = planner.plan(request, {PLAN_CONTEXT_APPLICATION: provider.application})
    bindings = [
        binding
        for binding, marker in zip(plan.bindings, plan.markers, strict=True)
        if marker.process(plan, binding, request)
    ]
    if not bindings or any(binding.stage.view != UserLogoutStageView for binding in bindings):
        raise Rejected
    # One logout ends the session, further User Logout stages would have nothing left to do
    plan.bindings = bindings[:1]
    plan.markers = [StageMarker()]
    return flow, plan


def run_logout(request: HttpRequest, flow: Flow, plan: FlowPlan):
    """Run the planned User Logout stage through the flow executor"""
    stage = plan.bindings[0].stage
    executor = FlowExecutorView(flow=flow, request=request, plan=plan)
    executor.direct_execution = True
    executor.current_stage = stage
    executor.current_stage_view = stage.view
    executor.setup(request, flow.slug)
    view = stage.view(executor, request=request)
    view.dispatch(request)


def find_session(provider, message):
    """Find the one session this message refers to, and check it is still valid"""
    try:
        link = SAMLSession.objects.get(
            provider=provider,
            session_index=message.session_index,
            name_id=message.name_id,
            name_id_format=message.name_id_format,
        )
        target = AuthenticatedSession.objects.select_related("session", "user").get(
            pk=link.session_id, user_id=link.user_id
        )
    except (
        SAMLSession.DoesNotExist,
        SAMLSession.MultipleObjectsReturned,
        AuthenticatedSession.DoesNotExist,
    ) as exc:
        raise Rejected from exc
    for record in (link, target.session):
        if record.expiring and (not record.expires or record.expires <= now()):
            raise Rejected
    return link, target


def revoke(request, provider, message, at):
    link, target = find_session(provider, message)
    detached = detached_request(request, target)
    # Policies run before the transaction, so no rows are locked while they execute
    flow, plan = plan_logout(detached, provider)
    digest = sha256(f"{provider.pk}:{message.id}".encode()).hexdigest()

    with transaction.atomic():
        _, fresh = SAMLLogoutReceipt.objects.get_or_create(
            digest=digest, defaults={"expires": at + WINDOW + SKEW + timedelta(minutes=1)}
        )
        if not fresh:
            raise Rejected
        if not Session.objects.select_for_update().filter(pk=target.pk).exists():
            raise Rejected
        # The requesting SP already knows about this logout, don't send one back to it
        link.delete()
        # SAML Core 3.7.3.2: only local termination is confirmed here
        saml_participants = SAMLSession.objects.filter(session=target)
        oidc_participants = OAuth2SessionLogin.objects.filter(session=target)
        unconfirmed = saml_participants.exists() or oidc_participants.exists()
        browser_logout_pending = (
            saml_participants.exclude(provider__sls_url="")
            .exclude(provider__logout_method=SAMLLogoutMethods.BACKCHANNEL)
            .exists()
            or oidc_participants.filter(provider__logout_method=OAuth2LogoutMethod.FRONTCHANNEL)
            .exclude(provider__logout_uri="")
            .exists()
        )
        response = logout_response(provider, message, link.issuer, unconfirmed)
        Event.new(
            EventAction.LOGOUT,
            provider=provider,
            initiator="saml_sp",
            session_uuid=str(target.uuid),
            browser_logout_pending=browser_logout_pending,
            downstream_logout_unconfirmed=unconfirmed,
        ).set_user(target.user).save()
        session_pk = target.pk
        run_logout(detached, flow, plan)
        # A session superseded by account switching can't be loaded, so django's logout
        # does not necessarily remove its row
        Session.objects.filter(pk=session_pk).delete()
    return response


def sessionless_logout(request, provider):
    """An opted-in request must never fall through to ambient cookie-based logout."""
    try:
        at = now()
        message = validated_request(request, provider, at)
        result = revoke(request, provider, message, at)
    except (
        Rejected,
        ValueError,
        ParseError,
        CannotHandleAssertion,
        EmptyFlowException,
        FlowNonApplicableException,
    ):
        Event.new(
            EventAction.SUSPICIOUS_REQUEST, provider=provider, message="Rejected signed SAML logout"
        ).save()
        result = HttpResponseBadRequest()
    result["Cache-Control"] = "no-store"
    result["Referrer-Policy"] = "no-referrer"
    return result
