"""policy binding API Views"""

from collections import OrderedDict

from django.core.exceptions import ObjectDoesNotExist
from django.db.models import Prefetch, Subquery
from django.db.models.constants import LOOKUP_SEP
from django.db.models.functions import Coalesce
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


class PolicyBindingModelForeignKey(PrimaryKeyRelatedField):
    """rest_framework PrimaryKeyRelatedField which resolves
    model_manager's InheritanceQuerySet"""

    def use_pk_only_optimization(self):
        return False

    def to_internal_value(self, data):
        if self.pk_field is not None:
            data = self.pk_field.to_internal_value(data)
        queryset = self.get_queryset()
        try:
            # Some `PolicyBindingModel`s declare their own pk, others don't. This `Coalesce` makes
            # sure we can deal with either, essentially by trying them all. Don't worry, it's fast.
            pbm_uuid_lookups = [queryset.model._base_manager.filter(pk=data).values("pk")]
            for path in queryset.select_subclasses().subclasses:
                subclass = queryset.model
                for accessor in path.split(LOOKUP_SEP):
                    subclass = subclass._meta.get_field(accessor).related_model
                remote_field = subclass._meta.pk.remote_field
                if not (remote_field and remote_field.parent_link):
                    pbm_uuid_lookups.append(
                        subclass._base_manager.filter(pk=data).values("pbm_uuid")
                    )
            return queryset.get_subclass(
                pk=Coalesce(*(Subquery(lookup.order_by()) for lookup in pbm_uuid_lookups))
            )
        except ObjectDoesNotExist:
            self.fail("does_not_exist", pk_value=data)
        except TypeError, ValueError:
            self.fail("incorrect_type", data_type=type(data).__name__)

    def to_representation(self, value):
        # Other callers can still supply a base object via select_related("target").
        # Its primary key is not necessarily the concrete target's primary key.
        if type(value) is PolicyBindingModel:
            value = PolicyBindingModel.objects.get_subclass(pbm_uuid=value.pbm_uuid)
        return value.pk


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
        # A partial update only carries the changed fields, the others keep their current value
        instance = self.instance if self.partial else None
        target: PolicyBindingModel = attrs["target"] if "target" in attrs else instance.target
        supported = target.supported_policy_binding_targets()
        supported.sort()

        def is_set(name: str) -> bool:
            if name in attrs or instance is None:
                return bool(attrs.get(name, None))
            return getattr(instance, f"{name}_id") is not None

        count = sum([is_set(x) for x in supported])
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
        PolicyBinding.objects.all().select_related("group", "user").prefetch_related("policy")
    )  # Prefetch policy so we resolve its subclass.
    serializer_class = PolicyBindingSerializer
    search_fields = ["policy__name"]
    filterset_class = PolicyBindingFilter
    ordering = ["order", "pk"]
    ordering_fields = ["order", "target__uuid", "pk"]

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action in ("list", "retrieve"):
            return queryset.prefetch_related(
                Prefetch("target", queryset=PolicyBindingModel.objects.select_subclasses()),
            )
        return queryset.select_related("target")
