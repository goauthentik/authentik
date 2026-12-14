"""PropertyMapping API Views"""

from json import dumps
from typing import Any

from django.db.models import Q
from django.utils.translation import gettext as _
from django_filters.filters import AllValuesMultipleFilter, BooleanFilter
from django_filters.filterset import FilterSet
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_field,
)
from guardian.shortcuts import get_objects_for_user
from rest_framework import mixins
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.fields import BooleanField, CharField, SerializerMethodField
from rest_framework.relations import PrimaryKeyRelatedField
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from authentik.api.validation import validate
from authentik.blueprints.api import ManagedSerializer
from authentik.core.api.object_types import TypesMixin
from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import (
    JSONDictField,
    MetaNameSerializer,
    ModelSerializer,
    PassiveSerializer,
)
from authentik.core.expression.evaluator import PropertyMappingEvaluator
from authentik.core.expression.exceptions import (
    PropertyMappingExpressionException,
    SkipObjectException,
)
from authentik.core.models import Group, PropertyMapping, Source, User
from authentik.events.utils import sanitize_item
from authentik.lib.utils.errors import exception_to_string
from authentik.lib.utils.reflection import all_subclasses
from authentik.policies.api.exec import PolicyTestSerializer
from authentik.rbac.decorators import permission_required


class PropertyMappingTestResultSerializer(PassiveSerializer):
    """Result of a Property-mapping test"""

    result = CharField(read_only=True)
    successful = BooleanField(read_only=True)


class PropertyMappingTestExampleSerializer(PassiveSerializer):
    """Example context for testing a property mapping"""

    name = CharField(read_only=True)
    context = JSONDictField(read_only=True)


# Keyword arguments of `PropertyMapping.evaluate` and the evaluator which a test context
# must not set
RESERVED_TEST_CONTEXT_KEYS = frozenset(["dry_run", "globals", "model", "self"])
# Variables the real source path always provides, see `SourceMapper.build_object_properties`
SOURCE_MAPPING_VARIABLES = frozenset(["source", "properties"])


def get_mapping_source_type(mapping: PropertyMapping) -> type[Source] | None:
    """Return the Source type which uses the type of `mapping` for its property mappings,
    or None when `mapping` is not a source property mapping"""
    mapping_type = type(mapping)
    if mapping_type is PropertyMapping:
        return None
    for source_type in all_subclasses(Source):
        if source_type._meta.abstract or source_type._meta.proxy:
            continue
        try:
            if source_type().property_mapping_type is mapping_type:
                return source_type
        except NotImplementedError:
            continue
    return None


class PropertyMappingSerializer(ManagedSerializer, ModelSerializer, MetaNameSerializer):
    """PropertyMapping Serializer"""

    component = SerializerMethodField()

    def get_component(self, obj: PropertyMapping) -> str:
        """Get object's component so that we know how to edit the object"""
        return obj.component

    def validate_expression(self, expression: str) -> str:
        """Test Syntax"""
        evaluator = PropertyMappingEvaluator(
            self.instance,
        )
        evaluator.validate(expression)
        return expression

    class Meta:
        model = PropertyMapping
        fields = [
            "pk",
            "managed",
            "name",
            "expression",
            "component",
            "verbose_name",
            "verbose_name_plural",
            "meta_model_name",
        ]


class PropertyMappingFilterSet(FilterSet):
    """Filter for PropertyMapping"""

    managed = extend_schema_field(OpenApiTypes.STR)(AllValuesMultipleFilter(field_name="managed"))

    managed__isnull = BooleanFilter(field_name="managed", lookup_expr="isnull")

    class Meta:
        model = PropertyMapping
        fields = ["name", "managed"]


class PropertyMappingViewSet(
    TypesMixin,
    mixins.RetrieveModelMixin,
    mixins.DestroyModelMixin,
    UsedByMixin,
    mixins.ListModelMixin,
    GenericViewSet,
):
    """PropertyMapping Viewset"""

    class PropertyMappingTestSerializer(PolicyTestSerializer):
        """Test property mapping execution for a user/group with context"""

        user = PrimaryKeyRelatedField(queryset=User.objects.all(), required=False, allow_null=True)
        group = PrimaryKeyRelatedField(
            queryset=Group.objects.all(), required=False, allow_null=True
        )

        def validate_context(self, context: dict[str, Any]) -> dict[str, Any]:
            reserved = sorted(RESERVED_TEST_CONTEXT_KEYS.intersection(context))
            if reserved:
                raise ValidationError(
                    _("Context must not contain reserved keys: {keys}").format(
                        keys=", ".join(reserved)
                    )
                )
            return context

    queryset = PropertyMapping.objects.select_subclasses()
    serializer_class = PropertyMappingSerializer
    filterset_class = PropertyMappingFilterSet
    ordering = ["name"]
    search_fields = ["name"]

    @permission_required("authentik_core.view_propertymapping")
    @extend_schema(
        responses={
            200: PropertyMappingTestExampleSerializer(many=True),
        },
    )
    @action(
        detail=True,
        pagination_class=None,
        filter_backends=[],
        methods=["GET"],
        url_path="test_examples",
    )
    def test_examples(self, request: Request, pk: str) -> Response:
        """Example contexts for testing this property mapping"""
        mapping: PropertyMapping = self.get_object()
        source = None
        if source_type := get_mapping_source_type(mapping):
            # Same source the test endpoint injects, so examples match its configuration
            source = self._get_test_source(mapping, source_type)
        return Response(
            PropertyMappingTestExampleSerializer(
                mapping.get_test_examples(source=source), many=True
            ).data
        )

    @permission_required("authentik_core.view_propertymapping")
    @extend_schema(
        request=PropertyMappingTestSerializer(),
        responses={
            200: PropertyMappingTestResultSerializer,
            400: OpenApiResponse(description="Invalid parameters"),
        },
        parameters=[
            OpenApiParameter(
                name="format_result",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.BOOL,
            )
        ],
    )
    @action(detail=True, pagination_class=None, filter_backends=[], methods=["POST"])
    @validate(PropertyMappingTestSerializer)
    def test(self, request: Request, pk: str, body: PropertyMappingTestSerializer) -> Response:
        """Test Property Mapping"""
        _mapping: PropertyMapping = self.get_object()
        # Use `get_subclass` to get correct class and correct `.evaluate` implementation
        mapping: PropertyMapping = PropertyMapping.objects.get_subclass(pk=_mapping.pk)
        # FIXME: when we separate policy mappings between ones for sources
        # and ones for providers, we need to make the user field optional for the source mapping
        format_result = str(request.GET.get("format_result", "false")).lower() == "true"

        user = body.validated_data.get("user")
        if user:
            # User permission check, only allow mapping testing for users that are readable
            users = get_objects_for_user(request.user, "authentik_core.view_user").filter(
                pk=user.pk
            )
            if not users.exists():
                raise PermissionDenied()
        group = body.validated_data.get("group")
        if group:
            # Group permission check, only allow mapping testing for groups that are readable
            groups = get_objects_for_user(request.user, "authentik_core.view_group").filter(
                pk=group.pk
            )
            if not groups.exists():
                raise PermissionDenied()

        context: dict[str, Any] = dict(body.validated_data.get("context", {}))
        source_type = get_mapping_source_type(mapping)
        if source_type:
            # The real source path always provides these, see `SourceMapper`
            context.setdefault("properties", {"attributes": {}})
            if "source" not in context:
                context["source"] = self._get_test_source(mapping, source_type)

        response_data = {"successful": True, "result": ""}
        try:
            context = mapping.get_test_context(context)
            context.setdefault("user", None)
            if user:
                context["user"] = user
            if group:
                context["group"] = group
            context["request"] = self.request
            result = mapping.evaluate(dry_run=True, **context)
            response_data["result"] = dumps(
                sanitize_item(result), indent=(4 if format_result else None)
            )
        except SkipObjectException:
            response_data["result"] = _(
                "SkipObject raised: this object would be skipped during a real synchronization "
                "or login."
            )
        except PropertyMappingExpressionException as exc:
            response_data["result"] = exception_to_string(exc.exc)
            response_data["successful"] = False
            if hint := self._get_test_hint(mapping, source_type, exc.exc, context):
                response_data["result"] += f"\n\n{hint}"
        except Exception as exc:  # noqa
            response_data["result"] = exception_to_string(exc)
            response_data["successful"] = False
        response = PropertyMappingTestResultSerializer(response_data)
        return Response(response.data)

    def _get_test_source(self, mapping: PropertyMapping, source_type: type[Source]) -> Source:
        """Get the source a source property mapping is tested with: the first source
        using the mapping which the user can view, otherwise an unsaved default source"""
        sources = source_type._default_manager.filter(
            Q(user_property_mappings=mapping) | Q(group_property_mappings=mapping)
        ).distinct()
        perm = f"{source_type._meta.app_label}.view_{source_type._meta.model_name}"
        source = get_objects_for_user(self.request.user, perm, sources).order_by("name").first()
        return source or source_type()

    def _get_test_hint(
        self,
        mapping: PropertyMapping,
        source_type: type[Source] | None,
        exc: Exception,
        context: dict[str, Any],
    ) -> str | None:
        """Explain a NameError for a variable this mapping type expects"""
        if not isinstance(exc, NameError) or not exc.name:
            return None
        name = exc.name
        if name in mapping.test_context_unavailable:
            return _(
                "Hint: '{name}' is only available during a real synchronization or login and "
                "cannot be provided when testing."
            ).format(name=name)
        expected = {key for example in mapping.get_test_examples() for key in example.context}
        if source_type:
            expected.update(SOURCE_MAPPING_VARIABLES)
        if name in expected:
            return _(
                "Hint: '{name}' is provided by the source during a real synchronization or login "
                "and must be set in the context when testing. See the example contexts for this "
                "mapping type."
            ).format(name=name)
        if source_type and name in ("user", "group"):
            # The real source path never defines these, selecting one would hide the error
            return _(
                "Hint: '{name}' is not available to source property mappings during a real "
                "synchronization or login."
            ).format(name=name)
        if name == "user" and not context.get("user"):
            return _("Hint: 'user' is only defined when a user is selected. Select a user.")
        if name == "group" and not context.get("group"):
            return _("Hint: 'group' is only defined when a group is selected. Select a group.")
        return None
