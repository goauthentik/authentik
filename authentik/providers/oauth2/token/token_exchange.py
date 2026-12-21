from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Q
from django.http import HttpRequest
from django.urls import reverse

from authentik.common.oauth.constants import (
    ACTOR_TOKEN_TYPES,
    SCOPE_BOUND_KEY,
    TOKEN_EXCHANGE_TOKEN_TYPES,
    TOKEN_TYPE_URI_ACCESS_TOKEN,
    TOKEN_TYPE_URI_AGENT_DEVICE_AUTH,
    TOKEN_TYPE_URI_AGENT_DEVICE_TOKEN,
    TOKEN_TYPE_URI_AUTHENTIK_TOKEN,
    TOKEN_TYPE_URI_SAML2,
)
from authentik.core.models import Actor, Application, Token, TokenIntents
from authentik.endpoints.connectors.agent.token_exchange import VerifiedDeviceAuth
from authentik.events.models import Event, EventAction
from authentik.flows.planner import PLAN_CONTEXT_APPLICATION, PLAN_CONTEXT_DEVICE
from authentik.providers.oauth2.dpop import DPoPError, DPoPValidator, jwk_thumbprint
from authentik.providers.oauth2.errors import TokenError, TokenExchangeError
from authentik.providers.oauth2.models import OAuth2Provider
from authentik.providers.oauth2.token.base_fed import FederatedTokenRequest
from authentik.providers.saml.models import SAMLProvider
from authentik.stages.password.stage import PLAN_CONTEXT_METHOD, PLAN_CONTEXT_METHOD_ARGS

# Upper bound on nested `act` claims, so repeated exchanges can't grow tokens unbounded
MAX_ACT_DEPTH = 10


class TokenExchangeTokenRequest(FederatedTokenRequest):

    # Set when an agent's device authentication token was exchanged (OS login handoff)
    agent_device_auth: bool = False
    # JWK thumbprint the issued tokens are bound to, for a key-bound exchange
    dpop_jkt: str | None = None

    def resolve_saml_audience(self, audiences: list[str]) -> None:
        """A SAML Response is requested for the SAML provider whose application's `slug` or
        `pbm_uuid` is the `audience`, which must federate with the requesting provider."""
        if len(audiences) != 1 or not audiences[0]:
            self.logger.warning("SAML token exchange requires exactly one audience")
            raise TokenExchangeError("invalid_target").with_cause("saml_audience_required")
        audience = audiences[0]
        query = Q(application__slug=audience)
        try:
            query |= Q(application__pbm_uuid=UUID(audience))
        except ValueError:
            # Audience is not a UUID; keep slug-only lookup.
            pass
        target = SAMLProvider.objects.filter(query).first()
        if not target:
            self.logger.warning("Audience does not match any provider", audience=audience)
            raise TokenExchangeError("invalid_target").with_cause("unknown_target")
        if not target.jwt_federation_providers.filter(pk=self.provider.pk).exists():
            self.logger.warning("Audience does not federate with the requesting provider")
            raise TokenExchangeError("invalid_target").with_cause("target_not_federated")
        self.saml_provider = target

    def resolve_audience(self, request: HttpRequest) -> None:
        """RFC 8693 §2.1 `audience`: the provider the issued token is for, named by its
        `client_id` or by its application's `pbm_uuid`. Targets that cannot be honored are
        refused with invalid_target (§2.2.2) rather than ignored."""
        # RFC 8707 resource indicators are not implemented.
        if request.POST.getlist("resource"):
            self.logger.warning("Resource indicators are not supported")
            raise TokenExchangeError("invalid_target").with_cause("target_unsupported")
        audiences = request.POST.getlist("audience")
        if request.POST.get("requested_token_type") == TOKEN_TYPE_URI_SAML2:
            return self.resolve_saml_audience(audiences)
        if not audiences:
            return
        # Multi-provider tokens are not supported.
        if len(audiences) > 1:
            self.logger.warning("Multiple audiences are not supported")
            raise TokenExchangeError("invalid_target").with_cause("multiple_audiences")
        audience = audiences[0]
        target = OAuth2Provider.objects.filter(client_id=audience).first()
        if not target:
            try:
                pbm_uuid = UUID(audience)
            except ValueError:
                pbm_uuid = None
            if pbm_uuid:
                target = OAuth2Provider.objects.filter(application__pbm_uuid=pbm_uuid).first()
        if not target:
            self.logger.warning("Audience does not match any provider", audience=audience)
            raise TokenExchangeError("invalid_target").with_cause("unknown_target")
        # Targeting itself is the default behavior, nothing to switch to.
        if target.pk == self.provider.pk:
            return
        # The target must explicitly federate with the requesting provider.
        if not target.jwt_federation_providers.filter(pk=self.provider.pk).exists():
            self.logger.warning("Audience does not federate with the requesting provider")
            raise TokenExchangeError("invalid_target").with_cause("target_not_federated")
        self.audience_provider = target

    def parse(self, request: HttpRequest) -> None:
        """See https://datatracker.ietf.org/doc/html/rfc8693#section-2.1"""
        super().parse(request)
        subject_token = request.POST.get("subject_token", "")
        subject_token_type = request.POST.get("subject_token_type", "")
        if not subject_token or not subject_token_type:
            self.logger.warning("Missing subject_token or subject_token_type")
            raise TokenExchangeError("invalid_request").with_cause("missing_subject_token")
        if (
            subject_token_type not in TOKEN_EXCHANGE_TOKEN_TYPES
            and subject_token_type != TOKEN_TYPE_URI_AGENT_DEVICE_AUTH
        ):
            self.logger.warning("Unsupported subject token type", token_type=subject_token_type)
            raise TokenExchangeError("invalid_request").with_cause("unsupported_subject_token_type")
        if self.requested_token_type is None:
            self.requested_token_type = TOKEN_TYPE_URI_ACCESS_TOKEN
        if (
            self.requested_token_type not in TOKEN_EXCHANGE_TOKEN_TYPES
            and self.requested_token_type != TOKEN_TYPE_URI_SAML2
        ):
            self.logger.warning(
                "Unsupported requested token type", token_type=self.requested_token_type
            )
            raise TokenExchangeError("invalid_request").with_cause(
                "unsupported_requested_token_type"
            )

        if subject_token_type == TOKEN_TYPE_URI_AGENT_DEVICE_AUTH:
            return self.parse_agent_device_auth(request, subject_token)

        federated_party = self.validate_jwt(subject_token)

        if not federated_party:
            # Expiry is enforced by PyJWT during signature verification, so an expired
            # subject token also lands here.
            self.logger.warning("No subject token could be verified")
            raise TokenExchangeError("invalid_grant").with_cause("subject_token_not_verified")

        app = Application.objects.filter(provider=self.provider).first()
        if not app or not app.provider:
            self.logger.info("token_exchange grant for provider without application")
            raise TokenExchangeError("invalid_grant").with_cause("provider_without_application")

        if federated_party.user:
            self.user = federated_party.user
        self.check_policy_access(app, request, oauth_jwt=federated_party.parsed_token)
        if not federated_party.user:
            self.user = self.create_user_from_jwt(federated_party, app, request)

        if self.audience_provider:
            # An application is also required to give the issued token an `iss`
            target_app = Application.objects.filter(provider=self.audience_provider).first()
            if not target_app:
                self.logger.info("Audience provider has no application")
                raise TokenExchangeError("invalid_target").with_cause("target_without_application")
            self.check_policy_access(target_app, request, oauth_jwt=federated_party.parsed_token)
        if self.saml_provider:
            self.check_policy_access(
                self.saml_provider.application, request, oauth_jwt=federated_party.parsed_token
            )

        self.prior_act = self.validate_prior_act(federated_party.parsed_token.get("act"))
        self.post_init_token_exchange_actor(request)

        method_args = {
            "jwt": federated_party.parsed_token,
            "subject_token_type": subject_token_type,
            "requested_token_type": self.requested_token_type,
            federated_party.type: federated_party.party,
        }
        if self.audience_provider:
            method_args["audience"] = self.audience_provider.client_id
        if self.saml_provider:
            method_args["audience"] = str(self.saml_provider.application.pbm_uuid)
        # The validated delegation chain the subject token carried; the new actor (if any)
        # is recorded as the event's user.
        if self.prior_act:
            method_args["act"] = self.prior_act
        # A delegated exchange is performed by the actor, so attribute the event to it; the
        # audit log then records it as an agent acting on behalf of the verified subject,
        # matching how direct API calls by an actor are attributed.
        Event.new(
            action=EventAction.LOGIN,
            **{
                PLAN_CONTEXT_METHOD: "token_exchange",
                PLAN_CONTEXT_METHOD_ARGS: method_args,
                PLAN_CONTEXT_APPLICATION: app,
            },
        ).from_http(request, user=self.actor or self.user)

    def parse_agent_device_auth(self, request: HttpRequest, subject_token: str) -> None:
        """Exchange a device authentication token, issued to the authentik agent when a user
        signed in to a device, for the user's own tokens (OS login handoff to the desktop
        agent). The device proves itself with its device token as actor_token, which is
        not reflected in the issued token: it is not a delegation."""
        if self.audience_provider or self.saml_provider:
            self.logger.warning("Device authentication tokens can't target another provider")
            raise TokenExchangeError("invalid_target").with_cause("target_unsupported")
        actor_token = request.POST.get("actor_token", "")
        actor_token_type = request.POST.get("actor_token_type", "")
        if actor_token_type != TOKEN_TYPE_URI_AGENT_DEVICE_TOKEN or not actor_token:
            self.logger.warning("Device authentication token exchange without device token")
            raise TokenExchangeError("invalid_request").with_cause("missing_actor_token")

        app = Application.objects.filter(provider=self.provider).first()
        if not app or not app.provider:
            self.logger.info("token_exchange grant for provider without application")
            raise TokenExchangeError("invalid_grant").with_cause("provider_without_application")

        # Every check runs before the token is marked as exchanged, in the transaction that
        # holds its row, so a failed exchange can be retried and a token is never used twice.
        with transaction.atomic():
            verified = VerifiedDeviceAuth.verify_device_auth_token(
                subject_token, actor_token, self.provider, request
            )
            self.user = verified.user
            self.check_policy_access(app, request, oauth_jwt=verified.parsed_token)
            self.validate_exchange_dpop(request)
            verified.mark_exchanged()
        self.agent_device_auth = True

        Event.new(
            action=EventAction.LOGIN,
            **{
                PLAN_CONTEXT_METHOD: "token_exchange",
                PLAN_CONTEXT_METHOD_ARGS: {
                    "jwt": verified.parsed_token,
                    "subject_token_type": TOKEN_TYPE_URI_AGENT_DEVICE_AUTH,
                    "requested_token_type": self.requested_token_type,
                    "provider": self.provider,
                },
                PLAN_CONTEXT_APPLICATION: app,
                PLAN_CONTEXT_DEVICE: verified.auth_token.device,
            },
        ).from_http(request, user=self.user)

    def validate_exchange_dpop(self, request: HttpRequest) -> None:
        """RFC 9449 §5: bind the issued tokens to the key of the DPoP proof. As with the
        device code grant, the `bound_key` scope and a proof go together. Unlike there,
        there is no earlier request carrying the thumbprint, so the proof's key is taken."""
        if SCOPE_BOUND_KEY not in self.scope:
            if self.dpop_proof:
                self.logger.warning("DPoP proof without bound_key scope")
                raise TokenError("invalid_request")
            return
        if not self.dpop_proof:
            self.logger.warning("Missing DPoP proof for key-bound token exchange")
            raise TokenError("invalid_request")
        try:
            self.dpop_jwk = DPoPValidator().validate(
                self.dpop_proof,
                expected_htm="POST",
                expected_htu=request.build_absolute_uri(
                    reverse("authentik_providers_oauth2:token")
                ),
            )
        except DPoPError as exc:
            self.logger.warning("DPoP validation failed", flow_name="token exchange", exc=str(exc))
            raise TokenError("invalid_dpop_proof") from exc
        self.dpop_jkt = jwk_thumbprint(self.dpop_jwk)

    def validate_prior_act(self, act: Any, depth: int = 0) -> dict | None:
        """RFC 8693 §4.1: validate the delegation chain the verified subject_token carries
        in its `act` claim. Only `sub`, `iss` and a nested `act` are kept; other claims are
        not meaningful for delegation (§4.1) and are dropped."""
        if act is None:
            return None
        if depth >= MAX_ACT_DEPTH:
            self.logger.warning("Subject token delegation chain is too deep")
            raise TokenExchangeError("invalid_grant").with_cause("act_chain_too_deep")
        if not isinstance(act, dict) or not isinstance(act.get("sub"), str):
            self.logger.warning("Subject token has a malformed act claim")
            raise TokenExchangeError("invalid_grant").with_cause("invalid_act_claim")
        valid = {"sub": act["sub"]}
        if "iss" in act:
            if not isinstance(act["iss"], str):
                self.logger.warning("Subject token has a malformed act claim")
                raise TokenExchangeError("invalid_grant").with_cause("invalid_act_claim")
            valid["iss"] = act["iss"]
        if "act" in act:
            valid["act"] = self.validate_prior_act(act["act"], depth + 1)
        return valid

    def post_init_token_exchange_actor(self, request: HttpRequest):
        """RFC 8693 §4.1 delegation: validate an optional `actor_token`, identifying who
        is actually exercising the resulting token (e.g. an Actor acting for the
        verified subject_token's human).

        Actors without an owner (`parent=None`) may only be used via a JWT actor_token.
        Actors with an owner may be used via a JWT *or* an authentik built-in Token,
        but only by the human that owns them (`actor.parent_id == self.user.pk`)."""
        actor_token = request.POST.get("actor_token", "")
        actor_token_type = request.POST.get("actor_token_type", "")
        if not actor_token and not actor_token_type:
            return
        if not actor_token or not actor_token_type:
            self.logger.warning("Missing actor_token or actor_token_type")
            raise TokenExchangeError("invalid_request").with_cause("missing_actor_token")
        if actor_token_type not in ACTOR_TOKEN_TYPES:
            self.logger.warning("Unsupported actor token type", token_type=actor_token_type)
            raise TokenExchangeError("invalid_request").with_cause("unsupported_actor_token_type")

        if actor_token_type == TOKEN_TYPE_URI_AUTHENTIK_TOKEN:
            # Built-in tokens: only valid for actors with an owner -- same lookup idiom as
            # TokenAuthentication.auth_user_lookup (authentik/api/authentication.py).
            # Token.objects excludes expired tokens by default (ExpiringManager).
            key_token = Token.objects.filter(
                key=actor_token, intent=TokenIntents.INTENT_API
            ).first()
            if not key_token:
                self.logger.warning("Actor token not found")
                raise TokenExchangeError("invalid_grant").with_cause("actor_token_not_verified")
            # Actor.objects excludes expired actors by default (ExpiringManager), so an
            # expired actor_token's user simply won't resolve here.
            actor = Actor.objects.filter(pk=key_token.user_id).first()
            if not actor or actor.parent_id != self.user.pk:
                self.logger.warning("Actor is not controlled by the verified subject")
                raise TokenExchangeError("invalid_grant").with_cause("actor_not_controlled")
        else:
            # TOKEN_TYPE_URI_JWT: verified via the same federation-provider trust used
            # for subject_token.
            # Only the provider-federation path applies -- Actors are authentik-internal
            # service accounts, never externally-sourced identities, so the source/JWKS
            # path (validate_jwt_from_source) does not apply here.
            federated_party = self.validate_jwt_from_provider(actor_token)
            if not federated_party:
                self.logger.warning("Actor token not found")
                raise TokenExchangeError("invalid_grant").with_cause("actor_token_not_verified")
            actor = Actor.objects.filter(pk=federated_party.user.pk).first()
            if not actor:
                self.logger.warning("Actor is not controlled by the verified subject")
                raise TokenExchangeError("invalid_grant").with_cause("actor_not_controlled")
            # Ownerless actors (parent=None) are allowed via JWT with no ownership check;
            # owned actors must still belong to the verified subject.
            if actor.parent_id is not None and actor.parent_id != self.user.pk:
                self.logger.warning("Actor is not controlled by the verified subject")
                raise TokenExchangeError("invalid_grant").with_cause("actor_not_controlled")

        self.actor = actor
