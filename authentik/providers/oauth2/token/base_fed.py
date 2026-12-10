from dataclasses import dataclass, field
from typing import Any

from django.db import IntegrityError
from django.db.models import Q
from django.http import HttpRequest
from django.utils import timezone
from guardian.utils import get_anonymous_user
from jwt import PyJWT, PyJWTError, decode

from authentik.core.apps import AppAccessWithoutBindings
from authentik.core.models import (
    USER_ATTRIBUTE_EXPIRES,
    USER_ATTRIBUTE_GENERATED,
    USERNAME_MAX_LENGTH,
    Actor,
    Application,
    User,
    UserTypes,
)
from authentik.core.sources.mapper import SourceMapper
from authentik.events.middleware import audit_ignore
from authentik.lib.jwt_mldsa import key_from_jwk
from authentik.lib.tracing import active_tracer
from authentik.policies.engine import PolicyEngine
from authentik.providers.oauth2.errors import TokenError
from authentik.providers.oauth2.models import (
    AccessToken,
    OAuth2Provider,
)
from authentik.providers.oauth2.token.base import TokenRequest
from authentik.providers.saml.models import SAMLProvider
from authentik.sources.oauth.models import OAuthSource


@dataclass(frozen=True)
class FederatedParty:
    """Details about a _verified_ federation party"""

    parsed_token: dict[str, Any]
    party: OAuth2Provider | OAuthSource
    user: User | None = field(default=None)

    @property
    def type(self) -> str:
        if isinstance(self.party, OAuth2Provider):
            return "provider"
        if isinstance(self.party, OAuthSource):
            return "source"
        raise ValueError(f"Invalid party type {self.party}")


class FederatedTokenRequest(TokenRequest):
    """Base class for token requests which involve federation, such as
    client_credentials or token exchange"""

    # Set by the grants that resolve an identity; read by check_policy_access and the
    # response builders, so it must exist on every federated request type.
    user: User | None = None
    actor: Actor | None = None
    # RFC 8693 §4.1 delegation chain carried by the subject_token's own `act` claim
    prior_act: dict[str, Any] | None = None
    requested_token_type: str | None = None
    # Token exchange for a SAML Response: the SAML provider issuing it
    saml_provider: SAMLProvider | None = None

    def check_policy_access(self, app: Application, request: HttpRequest, **kwargs: Any) -> None:
        with active_tracer().start_span(
            op="authentik.providers.oauth2.token.policy",
        ):
            user = self.user if self.user else get_anonymous_user()
            engine = PolicyEngine(app, user, request)
            engine.empty_result = bool(AppAccessWithoutBindings.get())
            # Don't cache as for client_credentials flows the user will not be set
            # so we'll get generic cache results
            engine.use_cache = False
            engine.request.context["oauth_scopes"] = self.scope
            engine.request.context["oauth_grant_type"] = self.grant_type
            engine.request.context["oauth_code_verifier"] = self.code_verifier
            engine.request.context.update(kwargs)
            engine.build()
            result = engine.result
            if not result.passing:
                self.logger.info(
                    "User not authenticated for application", user=self.user, app_slug=app.slug
                )
                raise TokenError("invalid_grant")

    def validate_jwt(self, assertion: str) -> FederatedParty | None:
        if party := self.validate_jwt_from_source(assertion):
            return party
        elif party := self.validate_jwt_from_provider(assertion):
            return party
        return None

    def validate_jwt_from_source(self, assertion: str) -> FederatedParty | None:
        # Fully decode the JWT without verifying the signature, so we can get access to
        # the header.
        # Get the Key ID from the header, and use that to optimize our source query to only find
        # sources that have a JWK for that Key ID
        # The Key ID doesn't have a fixed format, but must match between an issued JWT
        # and whatever is returned by the JWKS endpoint
        try:
            decode_unvalidated = PyJWT().decode_complete(
                assertion, options={"verify_signature": False}
            )
        except (PyJWTError, ValueError, TypeError, AttributeError) as exc:
            self.logger.warning("failed to parse JWT for kid lookup", exc=exc)
            raise TokenError("invalid_grant") from None
        expected_kid = decode_unvalidated["header"].get("kid")
        fallback_alg = decode_unvalidated["header"].get("alg")
        if not expected_kid or not fallback_alg:
            return None
        for source in self.provider.jwt_federation_sources.filter(
            oidc_jwks__keys__contains=[{"kid": expected_kid}]
        ):
            self.logger.debug("verifying JWT with source", source=source.slug)
            keys = source.oidc_jwks.get("keys", [])
            for key in keys:
                if key.get("kid") and key.get("kid") != expected_kid:
                    continue
                self.logger.debug("verifying JWT with key", source=source.slug, key=key.get("kid"))
                try:
                    parsed_key, _ = key_from_jwk(key)
                    token = decode(
                        assertion,
                        parsed_key,
                        algorithms=[key.get("alg")] if "alg" in key else [fallback_alg],
                        options={
                            "verify_aud": False,
                        },
                    )
                # AttributeError is raised when the configured JWK is a private key
                # and not a public key
                except (PyJWTError, ValueError, TypeError, AttributeError) as exc:
                    self.logger.warning("failed to verify JWT", exc=exc, source=source.slug)
                    continue
                # Return on the first key that verifies, so the source reported back is the
                # one that actually validated the JWT rather than the last one iterated.
                # The caller feeds this source into create_user_from_jwt, where it selects
                # the user path and property mappings.
                self.logger.info("successfully verified JWT with source", source=source.slug)
                return FederatedParty(parsed_token=token, party=source)
        return None

    def validate_jwt_from_provider(self, assertion: str) -> FederatedParty | None:
        providers = Q(provider__in=self.provider.jwt_federation_providers.all())
        if self.audience_provider or self.saml_provider:
            # For token exchange with actor, the given token may likely be a token
            # of the provider this request is for. A targeted provider has opted into
            # the requesting provider, so its own tokens are accepted too.
            providers |= Q(provider=self.provider)
        federated_token = (
            AccessToken.objects.select_related("provider__signing_key", "user")
            .filter(providers, token=assertion)
            .first()
        )
        if not federated_token:
            return None
        try:
            verification_key, alg = federated_token.provider.jwt_verification_key
            token = decode(
                assertion,
                verification_key,
                algorithms=[alg],
                options={
                    "verify_aud": False,
                },
            )
        except (PyJWTError, ValueError, TypeError, AttributeError) as exc:
            self.logger.warning(
                "failed to verify JWT", exc=exc, provider=federated_token.provider.name
            )
            return None
        if not token:
            return None
        provider = federated_token.provider
        self.logger.info("successfully verified JWT with provider", provider=provider.name)
        return FederatedParty(parsed_token=token, party=provider, user=federated_token.user)

    def create_user_from_jwt(
        self, party: FederatedParty, app: Application, request: HttpRequest
    ) -> User:
        """Create user from JWT"""
        if not isinstance(party.party, OAuthSource):
            raise ValueError("create_user_from_jwt can only be called with source as party")
        with audit_ignore():
            # Run the JWT payload through the core mapping engine
            mapped: dict[str, Any] = SourceMapper(party.party).build_object_properties(
                User, request=request, info=party.parsed_token, oauth_userinfo=party.parsed_token
            )

            username = mapped.get(
                "username", f"{self.provider.name}-{party.parsed_token.get('sub')}"
            )[:USERNAME_MAX_LENGTH]
            user: User
            try:
                user, created = User.objects.filter(
                    type=UserTypes.SERVICE_ACCOUNT,
                    **{f"attributes__{USER_ATTRIBUTE_GENERATED}": True},
                ).update_or_create(
                    username=username,
                    defaults={
                        "last_login": timezone.now(),
                        "name": mapped.get(
                            "name",
                            f"Autogenerated user from application {app.name} "
                            "(client credentials JWT)",
                        ),
                        "email": mapped.get("email", ""),
                        "path": party.party.get_user_path(),
                        "type": UserTypes.SERVICE_ACCOUNT,
                        "attributes": mapped.get("attributes", {})
                        | {USER_ATTRIBUTE_GENERATED: True},
                    },
                )
            except IntegrityError:
                self.logger.warning(
                    "User for JWT is not a generated service account", user=username
                )
                raise TokenError("invalid_grant").with_cause("conflicting_user_exists") from None
            user.attributes[USER_ATTRIBUTE_GENERATED] = True
            user.save()
            exp = party.parsed_token.get("exp")
            if created and exp:
                user.attributes[USER_ATTRIBUTE_EXPIRES] = exp
                user.save()
            return user
