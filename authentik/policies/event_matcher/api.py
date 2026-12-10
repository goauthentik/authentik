"""Event Matcher Policy API"""

from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import ValidationError
from rest_framework.fields import ChoiceField
from rest_framework.viewsets import ModelViewSet

from authentik.core.api.used_by import UsedByMixin
from authentik.lib.api import app_choices, model_choices
from authentik.policies.api.policies import PolicySerializer
from authentik.policies.event_matcher.models import EventMatcherPolicy


class EventMatcherPolicySerializer(PolicySerializer):
    """Event Matcher Policy Serializer"""

    app = ChoiceField(
        choices=app_choices(),
        required=False,
        allow_null=True,
        help_text=_(
            "Match events created by selected application. When left empty, "
            "all applications are matched."
        ),
    )
    model = ChoiceField(
        choices=model_choices(),
        required=False,
        allow_null=True,
        help_text=_(
            "Match events created by selected model. "
            "When left empty, all models are matched. When an app is selected, "
            "all the application's models are matched."
        ),
    )

    def validate(self, attrs: dict) -> dict:
        criteria = ["action", "client_ip", "app", "model", "query"]
        # A partial update omits unchanged criteria, so fall back to the stored values
        if not any(attrs.get(field, getattr(self.instance, field, None)) for field in criteria):
            raise ValidationError(_("At least one criteria must be set."))
        return super().validate(attrs)

    class Meta:
        model = EventMatcherPolicy
        fields = PolicySerializer.Meta.fields + ["action", "client_ip", "app", "model", "query"]


class EventMatcherPolicyViewSet(UsedByMixin, ModelViewSet):
    """Event Matcher Policy Viewset"""

    queryset = EventMatcherPolicy.objects.all()
    serializer_class = EventMatcherPolicySerializer
    filterset_fields = "__all__"
    ordering = ["name"]
    search_fields = ["name"]
