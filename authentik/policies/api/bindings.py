"""policy binding API Views"""

from collections import OrderedDict
from collections.abc import Iterator

from django.core.exceptions import ObjectDoesNotExist
from django_filters.filters import BooleanFilter, ModelMultipleChoiceFilter
from django_filters.filterset import FilterSet
from rest_framework.exceptions import ValidationError
from rest_framework.serializers import PrimaryKeyRelatedField
from rest_framework.viewsets import ModelViewSet

from authentik.core.api.groups import PartialUserSerializer
from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.users import PartialGroupSerializer
from authentik.core.api.utils import ModelSerializer
from authentik.policies.api.policies import PolicySerializer
from authentik.policies.models import PolicyBinding, PolicyBindingModel


def subclasses_with_own_pk(model: type[PolicyBindingModel]) -> Iterator[type[PolicyBindingModel]]:
    """Concrete subclasses whose primary key is not the parent link to PolicyBindingModel"""
    for subclass in model.__subclasses__():
        meta = subclass._meta
        if not meta.abstract and not meta.proxy and meta.pk.remote_field is None:
            yield subclass
        yield from subclasses_with_own_pk(subclass)


class PolicyBindingModelForeignKey(PrimaryKeyRelatedField):
    """rest_framework PrimaryKeyRelatedField which resolves
    model_manager's InheritanceQuerySet"""

    def use_pk_only_optimization(self):
        return False

    def to_internal_value(self, data):
        if self.pk_field is not None:
            data = self.pk_field.to_internal_value(data)
        try:
            # pbm_uuid is shared across the inheritance chain, so filtering the base
            # table by pk resolves straight to the concrete subclass row.
            return self.get_queryset().get_subclass(pk=data)
        except ObjectDoesNotExist:
            pass
        except TypeError, ValueError:
            self.fail("incorrect_type", data_type=type(data).__name__)
        # Subclasses with a primary key of their own (Flow, FlowStageBinding, ...) are also
        # addressed by it, and to_representation returns that key.
        for model in subclasses_with_own_pk(PolicyBindingModel):
            pbm_uuid = model.objects.filter(pk=data).values_list("pbm_uuid", flat=True).first()
            if pbm_uuid is not None:
                try:
                    return self.get_queryset().get_subclass(pk=pbm_uuid)
                except ObjectDoesNotExist:
                    break
        self.fail("does_not_exist", pk_value=data)

    def to_representation(self, value):
        correct_model = PolicyBindingModel.objects.get_subclass(pbm_uuid=value.pbm_uuid)
        return correct_model.pk


class PolicyBindingSerializer(ModelSerializer):
    """PolicyBinding Serializer"""

    # Because we're not interested in the PolicyBindingModel's PK but rather the subclasses PK,
    # we have to manually declare this field
    target = PolicyBindingModelForeignKey(
        queryset=PolicyBindingModel.objects.select_subclasses(),
        required=True,
    )

    policy_obj = PolicySerializer(required=False, allow_null=True, read_only=True, source="policy")
    group_obj = PartialGroupSerializer(
        required=False, allow_null=True, read_only=True, source="group"
    )
    user_obj = PartialUserSerializer(required=False, allow_null=True, read_only=True, source="user")

    class Meta:
        model = PolicyBinding
        fields = [
            "pk",
            "policy",
            "group",
            "user",
            "policy_obj",
            "group_obj",
            "user_obj",
            "target",
            "negate",
            "enabled",
            "dry_run",
            "order",
            "timeout",
            "failure_result",
            "expires",
            "expiring",
        ]
        extra_kwargs = {
            "expires": {"read_only": True},
            "expiring": {"read_only": True},
        }

    def validate(self, attrs: OrderedDict) -> OrderedDict:
        """Check that either policy, group or user is set."""
        target: PolicyBindingModel = attrs.get("target")
        supported = target.supported_policy_binding_targets()
        supported.sort()
        count = sum([bool(attrs.get(x, None)) for x in supported])
        invalid = count > 1
        empty = count < 1
        warning = ", ".join(f"'{x}'" for x in supported)
        if invalid:
            raise ValidationError(f"Only one of {warning} can be set.")
        if empty:
            raise ValidationError(f"One of {warning} must be set.")
        return attrs


class PolicyBindingFilter(FilterSet):
    """Filter for PolicyBindings"""

    target_in = ModelMultipleChoiceFilter(
        field_name="target__pbm_uuid",
        to_field_name="pbm_uuid",
        queryset=PolicyBindingModel.objects.select_subclasses(),
    )
    policy__isnull = BooleanFilter("policy", "isnull")

    class Meta:
        model = PolicyBinding
        fields = ["policy", "policy__isnull", "target", "target_in", "enabled", "order", "timeout"]


class PolicyBindingViewSet(UsedByMixin, ModelViewSet):
    """PolicyBinding Viewset"""

    queryset = (
        PolicyBinding.objects.all()
        .select_related("target", "group", "user")
        .prefetch_related("policy")
    )  # prefetching policy so we resolve the subclass
    serializer_class = PolicyBindingSerializer
    search_fields = ["policy__name"]
    filterset_class = PolicyBindingFilter
    ordering = ["order", "pk"]
    ordering_fields = ["order", "target__uuid", "pk"]
