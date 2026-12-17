"""Kerberos ticket decisions: who may get tickets, computed from policy bindings"""

import re
from dataclasses import dataclass, field
from datetime import datetime
from hashlib import sha256
from json import dumps
from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import QuerySet
from django.utils.timezone import now
from structlog.stdlib import get_logger

from authentik.core.models import User, UserTypes
from authentik.enterprise.providers.kerberos.models import (
    KerberosPolicySnapshot,
    KerberosProvider,
    KerberosService,
    validate_service_principal,
)
from authentik.policies.engine import FilterPolicyEngine
from authentik.policies.models import PolicyBinding

LOGGER = get_logger()

# The outpost rejects the whole payload if any string is longer than this
PRINCIPAL_MAX_BYTES = 1024

# TEMPORARY: see principal_for_user
USERNAME_PRINCIPAL_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")


def principal_for_user(user: User, realm: str) -> str | None:
    """TEMPORARY user to principal mapping, until the immutable mapping exists.

    `name@REALM` maps to the user whose username is exactly `name` (case-sensitive). Usernames
    with any character outside `[A-Za-z0-9._-]` can't map and are skipped rather than escaped,
    so the string is exactly what krb5_unparse_name prints. The outpost only compares strings,
    so replacing this function is all the immutable mapping needs to change here."""
    if not USERNAME_PRINCIPAL_PATTERN.fullmatch(user.username):
        return None
    principal = f"{user.username}@{realm}"
    if len(principal.encode()) > PRINCIPAL_MAX_BYTES:
        return None
    return principal


def candidate_users() -> QuerySet[User]:
    """Users whose access is evaluated: active, not internal, with a mappable username"""
    return (
        User.objects.exclude_anonymous()
        .filter(is_active=True)
        .exclude(type=UserTypes.INTERNAL_SERVICE_ACCOUNT)
        # Narrowed in SQL so policies don't run for users that can't map,
        # principal_for_user() is still the authority
        .filter(username__regex=USERNAME_PRINCIPAL_PATTERN.pattern)
    )


class KerberosFilterPolicyEngine(FilterPolicyEngine[KerberosService]):
    """FilterPolicyEngine for Kerberos services.

    A policy that fails to evaluate always denies here, whatever the binding's
    `failure_result` says. The engine applies `failure_result` from the binding instance it
    evaluates, so this forces it to False on the bindings it loads. They're in-memory copies
    used only by this engine and never saved, and the policy cache is off, so no other
    caller sees the forced value. Nobody is allowed when a service has no bindings."""

    def __init__(self, service: KerberosService, users: QuerySet[User]):
        super().__init__(service, users)
        self.use_cache = False
        self.empty_result = False

    def bindings(self) -> list[PolicyBinding]:  # type: ignore[override]
        bindings = list(super().bindings())
        for binding in bindings:
            binding.failure_result = False
        return bindings


@dataclass
class PolicyComputeResult:
    """Outcome of one compute for a realm"""

    computed_at: datetime
    data: dict[str, Any]
    errors: list[dict[str, Any]] = field(default_factory=list)

    @property
    def version(self) -> str:
        return canonical_version(self.data)


def canonical_version(data: dict[str, Any]) -> str:
    """Lowercase hex sha256 of the canonical decision content. computed_at and max_age aren't
    decision content, so recomputing unchanged decisions keeps the version."""
    canonical = dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return sha256(canonical.encode()).hexdigest()


def compute_policy(provider: KerberosProvider) -> PolicyComputeResult:
    """Evaluate every registered service of a realm against every candidate user.

    An error while evaluating a service empties that service's allow list and is recorded,
    the other services are still computed."""
    computed_at = now()
    realm = provider.realm
    errors: list[dict[str, Any]] = []
    services = []
    for service in KerberosService.objects.filter(provider=provider).order_by("principal"):
        # The API validates principals, but direct writes don't, and the outpost rejects the
        # whole payload over one bad entry. A user principal never contains "/", so valid
        # service principals can't collide with users.
        try:
            validate_service_principal(service.principal)
        except ValidationError as exc:
            errors.append({"service": service.principal, "message": " ".join(exc.messages)})
            continue
        services.append(service)

    principal_by_pk: dict[int, str] = {}
    for user in candidate_users().only("pk", "username").order_by("pk"):
        principal = principal_for_user(user, realm)
        if principal is not None:
            principal_by_pk[user.pk] = principal

    # Usernames are unique, and so are principals per realm, so neither list has duplicates
    principals = sorted(principal_by_pk.values())
    index_of = {principal: idx for idx, principal in enumerate(principals)}
    index_by_pk = {pk: index_of[principal] for pk, principal in principal_by_pk.items()}
    # The same set in SQL, rather than a pk list the engine would repeat in every query.
    # Anything principal_for_user() dropped on top of this is ignored through index_by_pk.
    users = candidate_users()

    service_entries = []
    for service in services:
        allowed: list[int] = []
        try:
            engine = KerberosFilterPolicyEngine(service, users).build()
            # A set, since the outpost rejects the whole payload over a duplicate and the
            # engine's group joins only rely on DISTINCT
            allowed = sorted(
                {
                    index_by_pk[pk]
                    for pk in engine.result.values_list("pk", flat=True)
                    if pk in index_by_pk
                }
            )
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning(
                "Failed to evaluate Kerberos service policy",
                provider=provider.name,
                service=service.principal,
                exc=exc,
            )
            errors.append({"service": service.principal, "message": str(exc)})
            allowed = []
        service_entries.append({"principal": f"{service.principal}@{realm}", "allowed": allowed})

    data = {
        "principals": principals,
        # Every evaluated user may currently get initial tickets. The list is separate so the
        # immutable mapping can keep principals that exist in the KDC but aren't eligible.
        "eligible": list(range(len(principals))),
        "machines": sorted(entry["principal"] for entry in service_entries),
        "services": service_entries,
    }
    return PolicyComputeResult(computed_at=computed_at, data=data, errors=errors)


def save_snapshot(
    provider: KerberosProvider, result: PolicyComputeResult
) -> tuple[KerberosPolicySnapshot | None, bool]:
    """Store a compute result unless a newer compute already stored one.

    Returns the stored snapshot (None if this result was older than the stored one) and
    whether the decision version changed."""
    with transaction.atomic():
        # Serialise concurrent computes for the same realm on the provider row, so a slow
        # compute that started earlier can't overwrite a newer result.
        KerberosProvider.objects.select_for_update(of=("self",)).filter(pk=provider.pk).first()
        current = KerberosPolicySnapshot.objects.filter(provider=provider).first()
        if current and current.computed_at > result.computed_at:
            return None, False
        version = result.version
        changed = current is None or current.version != version
        snapshot, _ = KerberosPolicySnapshot.objects.update_or_create(
            provider=provider,
            defaults={
                "version": version,
                "computed_at": result.computed_at,
                "data": result.data,
                "errors": result.errors,
            },
        )
    return snapshot, changed


def policy_payload(provider: KerberosProvider, snapshot: KerberosPolicySnapshot) -> dict[str, Any]:
    """The outpost policy response for a snapshot"""
    return {
        "version": snapshot.version,
        "computed_at": snapshot.computed_at,
        "max_age": provider.policy_max_age_seconds,
        **snapshot.data,
    }
