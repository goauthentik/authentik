from copy import copy
from datetime import timedelta
from uuid import UUID

from django.db import transaction
from django.utils.translation import gettext as _
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.fields import (
    BooleanField,
    CharField,
    ChoiceField,
    DateTimeField,
    IntegerField,
    UUIDField,
)
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import ModelSerializer, PassiveSerializer
from authentik.core.models import UserTypes
from authentik.enterprise.api import EnterpriseRequiredMixin
from authentik.enterprise.lifecycle.expiration.models import PendingChange, UserExpirationRule
from authentik.enterprise.lifecycle.offboarding.models import OffboardingAction
from authentik.lib.utils.time import timedelta_from_string
from authentik.rbac.decorators import permission_required

PREVIEW_LIMIT = 20


class UserExpirationRuleUserSerializer(PassiveSerializer):
    pk = IntegerField(read_only=True)
    username = CharField(read_only=True)
    name = CharField(read_only=True)


class UserExpirationRuleGroupSerializer(PassiveSerializer):
    pk = UUIDField(read_only=True)
    name = CharField(read_only=True)


class UserExpirationRuleSerializer(EnterpriseRequiredMixin, ModelSerializer):
    group_obj = UserExpirationRuleGroupSerializer(source="group", read_only=True, allow_null=True)

    class Meta:
        model = UserExpirationRule
        fields = [
            "pk",
            "pbm_uuid",
            "name",
            "enabled",
            "activity_basis",
            "group",
            "group_obj",
            "user_types",
            "inactivity_duration",
            "action",
            "revoke_sessions",
            "revoke_tokens",
            "warn_before",
            "notification_transports",
            "exclude_superusers",
            "policy_engine_mode",
        ]

    def validate_user_types(self, value: list[str]) -> list[str]:
        if not value:
            raise ValidationError(_("Select at least one user type."))
        if UserTypes.INTERNAL_SERVICE_ACCOUNT in value:
            raise ValidationError(_("Internal service accounts cannot be expired."))
        return value

    def validate_inactivity_duration(self, value: str) -> str:
        if timedelta_from_string(value) <= timedelta():
            raise ValidationError(_("Inactivity duration must be positive."))
        return value

    def validate_warn_before(self, value: str | None) -> str | None:
        if value and timedelta_from_string(value) <= timedelta():
            raise ValidationError(_("Warning period must be positive."))
        return value or None

    def validate(self, attrs: dict) -> dict:
        attrs = super().validate(attrs)
        duration = attrs.get(
            "inactivity_duration",
            getattr(
                self.instance,
                "inactivity_duration",
                UserExpirationRule._meta.get_field("inactivity_duration").get_default(),
            ),
        )
        warn_before = attrs.get("warn_before", getattr(self.instance, "warn_before", None))
        transports = attrs.get("notification_transports")
        if transports is None and self.instance is not None:
            transports = self.instance.notification_transports.exists()
        if not warn_before and transports:
            raise ValidationError(
                {"notification_transports": _("A warning period is required for notifications.")}
            )
        if (
            duration
            and warn_before
            and timedelta_from_string(warn_before) >= timedelta_from_string(duration)
        ):
            raise ValidationError(
                {"warn_before": _("Warning period must be shorter than the inactivity duration.")}
            )
        return attrs

    # Save the rule and its transports in one transaction, so the sweep queued on
    # commit sees both.
    def create(self, validated_data: dict) -> UserExpirationRule:
        with transaction.atomic():
            return super().create(validated_data)

    def update(self, instance: UserExpirationRule, validated_data: dict) -> UserExpirationRule:
        with transaction.atomic():
            return super().update(instance, validated_data)


class UserExpirationRulePendingPreviewSerializer(PassiveSerializer):
    id = UUIDField(read_only=True)
    user = UserExpirationRuleUserSerializer(read_only=True)
    previous_action = ChoiceField(choices=OffboardingAction.choices, read_only=True)
    action = ChoiceField(choices=OffboardingAction.choices, allow_null=True, read_only=True)
    previous_scheduled_at = DateTimeField(read_only=True)
    scheduled_at = DateTimeField(allow_null=True, read_only=True)
    previous_revoke_sessions = BooleanField(read_only=True)
    revoke_sessions = BooleanField(allow_null=True, read_only=True)
    previous_revoke_tokens = BooleanField(read_only=True)
    revoke_tokens = BooleanField(allow_null=True, read_only=True)


class UserExpirationRulePendingPreviewGroupSerializer(PassiveSerializer):
    count = IntegerField(read_only=True)
    offboardings = UserExpirationRulePendingPreviewSerializer(many=True, read_only=True)


class UserExpirationRulePreviewSerializer(PassiveSerializer):
    count = IntegerField(read_only=True)
    users = UserExpirationRuleUserSerializer(many=True, read_only=True)
    updated = UserExpirationRulePendingPreviewGroupSerializer(read_only=True)
    taken_over = UserExpirationRulePendingPreviewGroupSerializer(read_only=True)
    removed = UserExpirationRulePendingPreviewGroupSerializer(read_only=True)


class UserExpirationRuleViewSet(UsedByMixin, ModelViewSet):
    queryset = UserExpirationRule.objects.select_related("group").all()
    serializer_class = UserExpirationRuleSerializer
    search_fields = ["name"]
    ordering = ["name"]
    ordering_fields = ["name", "enabled", "action"]
    filterset_fields = ["enabled", "group", "action", "pbm_uuid"]

    @extend_schema(
        request=UserExpirationRuleSerializer,
        responses={200: UserExpirationRulePreviewSerializer},
    )
    @permission_required(
        "authentik_lifecycle.view_userexpirationrule", ["authentik_core.view_user"]
    )
    @action(
        detail=True,
        methods=["GET", "POST"],
        pagination_class=None,
        filter_backends=[],
        permission_classes=[IsAuthenticated],
    )
    def preview(self, request: Request, pk: str) -> Response:
        """Preview new offboardings and changes to pending rows if this rule is enabled.

        POST accepts unsaved edits to the rule. Neither method saves the rule, changes
        offboardings, or sends warnings. Existing policy bindings still apply.
        """
        rule: UserExpirationRule = copy(self.get_object())
        if request.method == "POST":
            serializer = self.get_serializer(rule, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)
            for field, value in serializer.validated_data.items():
                if field not in ("pk", "id", "pbm_uuid", "notification_transports"):
                    setattr(rule, field, value)
        rule.enabled = True
        counts = {change: 0 for change in PendingChange}
        offboardings: dict[PendingChange, list[dict]] = {change: [] for change in PendingChange}
        withdrawn: list[UUID] = []
        for change, row, due_at in rule.preview_pending():
            counts[change] += 1
            if change == PendingChange.REMOVED:
                withdrawn.append(row.pk)
            if len(offboardings[change]) >= PREVIEW_LIMIT:
                continue
            offboardings[change].append(
                {
                    "id": row.pk,
                    "user": row.user,
                    "previous_action": row.action,
                    "action": rule.action if due_at is not None else None,
                    "previous_scheduled_at": row.scheduled_at,
                    "scheduled_at": due_at,
                    "previous_revoke_sessions": row.revoke_sessions,
                    "revoke_sessions": rule.revoke_sessions if due_at is not None else None,
                    "previous_revoke_tokens": row.revoke_tokens,
                    "revoke_tokens": rule.revoke_tokens if due_at is not None else None,
                }
            )
        # Like the sweep, withdrawn users can be scheduled again.
        candidates = rule.candidates(withdrawn=withdrawn).order_by("username")
        data: dict[str, object] = {
            "count": candidates.count(),
            "users": UserExpirationRuleUserSerializer(candidates[:PREVIEW_LIMIT], many=True).data,
        }
        data.update(
            {
                change: {"count": count, "offboardings": offboardings[change]}
                for change, count in counts.items()
            }
        )
        return Response(UserExpirationRulePreviewSerializer(data).data)
