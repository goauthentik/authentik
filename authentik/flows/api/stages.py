"""Flow Stage API Views"""

from uuid import uuid4

from django.urls.base import reverse
from drf_spectacular.utils import extend_schema
from rest_framework import mixins
from rest_framework.decorators import action
from rest_framework.fields import SerializerMethodField
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet
from structlog.stdlib import get_logger

from authentik.core.api.object_types import TypesMixin
from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import MetaNameSerializer, ModelSerializer
from authentik.core.types import UserSettingSerializer
from authentik.flows.api.flows import FlowSetSerializer
from authentik.flows.exceptions import FlowNonApplicableException
from authentik.flows.models import ConfigurableStage, Flow, Stage
from authentik.flows.planner import PLAN_CONTEXT_PENDING_USER, FlowPlanner
from authentik.lib.utils.reflection import all_subclasses
from authentik.policies.engine import ListPolicyEngine

LOGGER = get_logger()


class StageSerializer(ModelSerializer, MetaNameSerializer):
    """Stage Serializer"""

    component = SerializerMethodField()
    flow_set = FlowSetSerializer(many=True, required=False, read_only=True)

    def to_representation(self, instance: Stage):
        if isinstance(instance, Stage) and instance.is_in_memory:
            instance.stage_uuid = uuid4()
        return super().to_representation(instance)

    def get_component(self, obj: Stage) -> str:
        """Get object type so that we know how to edit the object"""
        if obj.__class__ == Stage:
            return ""
        return obj.component

    class Meta:
        model = Stage
        fields = [
            "pk",
            "name",
            "component",
            "verbose_name",
            "verbose_name_plural",
            "meta_model_name",
            "flow_set",
        ]


class StageViewSet(
    TypesMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    UsedByMixin,
    mixins.ListModelMixin,
    GenericViewSet,
):
    """Stage Viewset"""

    queryset = Stage.objects.none()
    serializer_class = StageSerializer
    search_fields = ["name"]
    filterset_fields = ["name"]

    def get_queryset(self):  # pragma: no cover
        return Stage.objects.select_subclasses().prefetch_related("flow_set")

    @extend_schema(responses={200: UserSettingSerializer(many=True)})
    @action(detail=False, pagination_class=None, filter_backends=[])
    def user_settings(self, request: Request) -> Response:
        """Get all stages the user can configure"""
        stages = []
        for configurable_stage in all_subclasses(ConfigurableStage):
            stages += list(
                configurable_stage.objects.select_related("configure_flow").order_by("name")
            )

        raw_request = getattr(request, "_request", request)
        context = {PLAN_CONTEXT_PENDING_USER: request.user}
        stage_settings = []
        candidate_flows: dict = {}
        for stage in stages:
            user_settings = stage.ui_user_settings()
            if not user_settings:
                continue
            stage_settings.append((stage, user_settings))
            if stage.configure_flow_id and stage.configure_flow_id not in candidate_flows:
                candidate_flows[stage.configure_flow_id] = stage.configure_flow

        auth_passing_flow_pks = []
        for flow_pk, flow in candidate_flows.items():
            try:
                FlowPlanner(flow)._check_authentication(raw_request, context)
            except FlowNonApplicableException:
                continue
            auth_passing_flow_pks.append(flow_pk)

        allowed_flow_pks: set = set()
        if auth_passing_flow_pks:
            engine = ListPolicyEngine(
                Flow.objects.filter(pk__in=auth_passing_flow_pks),
                request.user,
                raw_request,
                context=context,
            )
            engine.build()
            allowed_flow_pks = set(engine.result.values_list("pk", flat=True))

        matching_stages: list[dict] = []
        for stage, user_settings in stage_settings:
            if stage.configure_flow_id:
                if stage.configure_flow_id not in allowed_flow_pks:
                    continue
                user_settings.initial_data["configure_url"] = reverse(
                    "authentik_flows:configure",
                    kwargs={"stage_uuid": stage.pk},
                )
            user_settings.initial_data["object_uid"] = str(stage.pk)
            if not user_settings.is_valid():
                LOGGER.warning(user_settings.errors)
            matching_stages.append(user_settings.initial_data)
        return Response(matching_stages)
