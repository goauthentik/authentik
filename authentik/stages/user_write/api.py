"""User Write Stage API Views"""

from rest_framework.viewsets import ModelViewSet

from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.users import PartialGroupSerializer
from authentik.flows.api.stages import StageSerializer
from authentik.stages.user_write.models import UserWriteStage


class UserWriteStageSerializer(StageSerializer):
    """UserWriteStage Serializer"""

    create_users_group_obj = PartialGroupSerializer(
        required=False, allow_null=True, read_only=True, source="create_users_group"
    )

    class Meta:
        model = UserWriteStage
        fields = StageSerializer.Meta.fields + [
            "user_creation_mode",
            "create_users_as_inactive",
            "create_users_group",
            "create_users_group_obj",
            "user_type",
            "user_path_template",
        ]


class UserWriteStageViewSet(UsedByMixin, ModelViewSet):
    """UserWriteStage Viewset"""

    queryset = UserWriteStage.objects.all().select_related("create_users_group")
    serializer_class = UserWriteStageSerializer
    filterset_fields = "__all__"
    search_fields = ["name"]
    ordering = ["name"]
