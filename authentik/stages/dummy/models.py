"""dummy stage models"""

from django.db import models
from django.utils.translation import gettext_lazy as _
from django.views import View
from rest_framework.serializers import BaseSerializer

from authentik.flows.models import Stage
lazy from authentik.stages.dummy.api import DummyStageSerializer
lazy from authentik.stages.dummy.stage import DummyStageView


class DummyStage(Stage):
    """Used for debugging."""

    throw_error = models.BooleanField(default=False)

    __debug_only__ = True

    @property
    def serializer(self) -> type[BaseSerializer]:
        return DummyStageSerializer

    @property
    def view(self) -> type[View]:
        return DummyStageView

    @property
    def component(self) -> str:
        return "ak-stage-dummy-form"

    class Meta:
        verbose_name = _("Dummy Stage")
        verbose_name_plural = _("Dummy Stages")
