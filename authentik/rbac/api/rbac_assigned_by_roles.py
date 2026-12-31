"""common RBAC serializers"""

from django.apps import apps
from django.contrib.contenttypes.models import ContentType
from django.db.models import Prefetch, Q, QuerySet
from django.db.transaction import atomic
from django_filters.filters import CharFilter, ChoiceFilter
from django_filters.filterset import FilterSet
from drf_spectacular.utils import OpenApiResponse, extend_schema
from guardian.models import RoleModelPermission, RoleObjectPermission
from guardian.shortcuts import assign_perm, remove_perm
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.fields import CharField, ChoiceField, ListField, ReadOnlyField
from rest_framework.mixins import ListModelMixin
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from authentik.core.api.utils import ModelSerializer, PassiveSerializer
from authentik.events.models import Event, EventAction
from authentik.events.utils import model_to_dict
from authentik.lib.api import model_choices
from authentik.lib.validators import RequiredTogetherValidator
from authentik.rbac.decorators import permission_required
from authentik.rbac.models import Role


class PermissionAssignResultSerializer(PassiveSerializer):
    """Result from assigning permissions to a user/role"""

    id = CharField()


class PermissionAssignSerializer(PassiveSerializer):
    """Request to assign a new permission"""

    permissions = ListField(child=CharField())
    model = ChoiceField(choices=model_choices(), required=False)
    object_pk = CharField(required=False)

    validators = [RequiredTogetherValidator(fields=["model", "object_pk"])]

    def validate(self, attrs: dict) -> dict:
        model_class = None
        model_instance = None
        # Check if we're setting an object-level perm or global
        model = attrs.get("model")
        object_pk = attrs.get("object_pk")
        if model and object_pk:
            model_class = apps.get_model(attrs["model"])
            model_instance = model_class.objects.filter(pk=attrs["object_pk"]).first()
        attrs["model_class"] = model_class
        attrs["model_instance"] = model_instance
        if attrs.get("model"):
            return attrs
        permissions = attrs.get("permissions", [])
        if not all("." in perm for perm in permissions):
            raise ValidationError(
                {
                    "permissions": (
                        "When assigning global permissions, codename must be given as "
                        "app_label.codename"
                    )
                }
            )
        return attrs


class RoleObjectPermissionSerializer(ModelSerializer):
    """Role-bound object level permission"""

    app_label = ReadOnlyField(source="content_type.app_label")
    model = ReadOnlyField(source="content_type.model")
    codename = ReadOnlyField(source="permission.codename")
    name = ReadOnlyField(source="permission.name")
    object_pk = CharField()

    class Meta:
        model = RoleObjectPermission
        fields = ["id", "codename", "model", "app_label", "object_pk", "name"]


class RoleModelPermissionSerializer(ModelSerializer):
    """Role-bound object level permission"""

    app_label = ReadOnlyField(source="content_type.app_label")
    model = ReadOnlyField(source="content_type.model")
    codename = ReadOnlyField(source="permission.codename")
    name = ReadOnlyField(source="permission.name")

    class Meta:
        model = RoleModelPermission
        fields = ["id", "codename", "model", "app_label", "name"]


class RoleAssignedObjectPermissionSerializer(PassiveSerializer):
    """Roles assigned object permission serializer"""

    role_pk = CharField(source="pk", read_only=True)
    name = CharField(read_only=True)
    object_permissions = RoleObjectPermissionSerializer(
        many=True, source="roleobjectpermission_set"
    )
    model_permissions = RoleModelPermissionSerializer(many=True, source="rolemodelpermission_set")

    class Meta:
        model = Role
        fields = ["role_pk", "name", "object_permissions", "model_permissions"]


class RoleAssignedPermissionFilter(FilterSet):
    """Assigned permission filter"""

    model = ChoiceFilter(choices=model_choices(), method="filter_model", required=True)
    object_pk = CharFilter(method="filter_object_pk")

    def filter_queryset(self, queryset):
        queryset = super().filter_queryset(queryset)
        data = self.form.cleaned_data
        app, _, model = data["model"].partition(".")
        object_pk: str | None = data.get("object_pk") or None

        try:
            content_type = ContentType.objects.get_by_natural_key(app, model)
        except ContentType.DoesNotExist:
            return queryset.none()

        model_perms = RoleModelPermission.objects.filter(content_type=content_type)
        role_filter = Q(pk__in=model_perms.values("role_id"))

        if object_pk:
            object_perms = RoleObjectPermission.objects.filter(
                content_type=content_type,
                object_pk=object_pk,
            )
            role_filter |= Q(pk__in=object_perms.values("role_id"))
            object_perms_prefetch = object_perms.select_related("permission", "content_type")
        else:
            object_perms_prefetch = RoleObjectPermission.objects.none()

        return queryset.filter(role_filter).prefetch_related(
            Prefetch(
                "rolemodelpermission_set",
                queryset=model_perms.select_related("permission", "content_type"),
            ),
            Prefetch(
                "roleobjectpermission_set",
                queryset=object_perms_prefetch,
            ),
        )

    def filter_model(self, queryset: QuerySet, name, value: str) -> QuerySet:
        """Filter by object type"""
        # Actual filtering is handled by the above method where both `model` and `object_pk` are
        # available. Don't do anything here, this method is only left here to avoid overriding too
        # much of filter_queryset.
        return queryset

    def filter_object_pk(self, queryset: QuerySet, name, value: str) -> QuerySet:
        """Filter by object primary key"""
        # Actual filtering is handled by the above method where both `model` and `object_pk` are
        # available. Don't do anything here, this method is only left here to avoid overriding too
        # much of filter_queryset.
        return queryset


class RoleAssignedPermissionViewSet(ListModelMixin, GenericViewSet):
    """Get assigned object permissions for a single object"""

    serializer_class = RoleAssignedObjectPermissionSerializer
    ordering = ["name"]
    # The filtering is done in the filterset,
    # which has a required filter that does the heavy lifting
    queryset = Role.objects.all()
    filterset_class = RoleAssignedPermissionFilter
    search_fields = ["name"]

    def log_permission_change(self, request: Request, role: Role, data: dict, change: str):
        instance = data["model_instance"]
        Event.new(
            EventAction.MODEL_UPDATED,
            model=model_to_dict(role),
            object=model_to_dict(instance) if instance else None,
            **{change: data["permissions"]},
        ).from_http(request)

    @permission_required("authentik_rbac.assign_role_permissions")
    @extend_schema(
        request=PermissionAssignSerializer(),
        responses={
            200: PermissionAssignResultSerializer(many=True),
        },
        operation_id="rbac_permissions_assigned_by_roles_assign",
    )
    @action(methods=["POST"], detail=True, pagination_class=None, filter_backends=[])
    def assign(self, request: Request, *args, **kwargs) -> Response:
        """Assign permission(s) to role. When `object_pk` is set, the permissions
        are only assigned to the specific object, otherwise they are assigned globally."""
        role: Role = self.get_object()
        data = PermissionAssignSerializer(data=request.data)
        data.is_valid(raise_exception=True)

        if data.validated_data["model_class"] and not data.validated_data["model_instance"]:
            raise ValidationError({"object_pk": "Object does not exist."})

        ids = []
        with atomic():
            for perm in data.validated_data["permissions"]:
                assigned_perm = assign_perm(perm, role, data.validated_data["model_instance"])
                ids.append(PermissionAssignResultSerializer(instance={"id": assigned_perm.pk}).data)
        self.log_permission_change(request, role, data.validated_data, "permissions_assigned")
        return Response(ids, status=200)

    @permission_required("authentik_rbac.unassign_role_permissions")
    @extend_schema(
        request=PermissionAssignSerializer(),
        responses={
            204: OpenApiResponse(description="Successfully unassigned"),
        },
    )
    @action(methods=["PATCH"], detail=True, pagination_class=None, filter_backends=[])
    def unassign(self, request: Request, *args, **kwargs) -> Response:
        """Unassign permission(s) to role. When `object_pk` is set, the permissions
        are only assigned to the specific object, otherwise they are assigned globally."""
        role: Role = self.get_object()
        data = PermissionAssignSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        with atomic():
            for perm in data.validated_data["permissions"]:
                # Temporary™ fix for orphaned permissions.
                if data.validated_data["model_class"] and not data.validated_data["model_instance"]:
                    content_type = ContentType.objects.get_for_model(
                        data.validated_data["model_class"]
                    )
                    _, codename = perm.split(".", 1)
                    RoleObjectPermission.objects.filter(
                        role=role,
                        content_type=content_type,
                        object_pk=data.validated_data["object_pk"],
                        permission__codename=codename,
                    ).delete()
                else:
                    remove_perm(perm, role, data.validated_data["model_instance"])
        self.log_permission_change(request, role, data.validated_data, "permissions_unassigned")
        return Response(status=204)
