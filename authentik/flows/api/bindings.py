"""Flow Binding API Views"""

from typing import Any

from django.db.models import QuerySet
from rest_framework.exceptions import ValidationError
from rest_framework.viewsets import ModelViewSet

from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import ModelSerializer
from authentik.flows.api.stages import StageSerializer
from authentik.flows.models import FlowStageBinding


class FlowStageBindingSerializer(ModelSerializer):
    """FlowStageBinding Serializer"""

    stage_obj = StageSerializer(read_only=True, source="stage")

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        evaluate_on_plan = attrs.get("evaluate_on_plan", False)
        re_evaluate_policies = attrs.get("re_evaluate_policies", True)
        if not evaluate_on_plan and not re_evaluate_policies:
            raise ValidationError("Either evaluation on plan or evaluation on run must be enabled")
        return super().validate(attrs)

    class Meta:
        model = FlowStageBinding
        fields = [
            "pk",
            "policybindingmodel_ptr_id",
            "target",
            "stage",
            "stage_obj",
            "evaluate_on_plan",
            "re_evaluate_policies",
            "order",
            "policy_engine_mode",
            "invalid_response_action",
        ]


class FlowStageBindingViewSet(UsedByMixin, ModelViewSet):
    """FlowStageBinding Viewset"""

    queryset = FlowStageBinding.objects.prefetch_related("stage__flow_set")
    serializer_class = FlowStageBindingSerializer
    filterset_fields = "__all__"
    search_fields = ["stage__name"]
    ordering = ["order", "pk"]
    ordering_fields = ["order", "stage__name", "target__uuid", "pk"]

    def filter_queryset(self, queryset: QuerySet) -> QuerySet:
        queryset = super().filter_queryset(queryset)
        # Always tiebreak on pk so bindings with the same order are listed in planner order
        if "pk" in queryset.query.order_by:
            return queryset
        return queryset.order_by(*queryset.query.order_by, "pk")
