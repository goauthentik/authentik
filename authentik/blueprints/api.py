"""Serializer mixin for managed models"""

from json import JSONDecodeError, dumps, loads
from typing import cast

from django.conf import settings
from django.core.files.uploadedfile import InMemoryUploadedFile
from django.utils.translation import gettext_lazy as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.fields import (
    BooleanField,
    CharField,
    DateTimeField,
    FileField,
)
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import ListSerializer
from rest_framework.viewsets import ModelViewSet

from authentik.api.validation import validate
from authentik.blueprints.models import BlueprintInstance
from authentik.blueprints.v1.common import (
    Blueprint,
    BlueprintEntryDesiredState,
    EntryInvalidError,
)
from authentik.blueprints.v1.importer import Importer
from authentik.blueprints.v1.oci import OCI_PREFIX
from authentik.blueprints.v1.tasks import apply_blueprint, blueprints_find_dict
from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import JSONDictField, ModelSerializer, PassiveSerializer
from authentik.core.models import User
from authentik.events.logs import LogEventSerializer
from authentik.rbac.decorators import permission_required


def get_blueprints():
    if settings.DEBUG:
        return blueprints_find_dict()
    return blueprints_find_dict.send().get_result(block=True)


class BlueprintUploadSerializer(PassiveSerializer):
    """Serializer to upload file"""

    file = FileField(required=False)
    path = CharField(required=False)
    context = CharField(required=False, allow_blank=True)

    def validate_path(self, path: str) -> str:
        """Ensure the path (if set) specified is retrievable"""
        if path == "":
            return path
        files: list[dict] = get_blueprints()
        if path not in [file["path"] for file in files]:
            raise ValidationError(_("Blueprint file does not exist"))
        return path

    def validate_context(self, context: str) -> dict:
        """Parse context as a JSON object"""
        if not context:
            return {}
        try:
            parsed = loads(context)
        except JSONDecodeError as exc:
            raise ValidationError(_("Context must be valid JSON")) from exc
        if not isinstance(parsed, dict):
            raise ValidationError(_("Context must be a JSON object"))
        return parsed


class ManagedSerializer:
    """Managed Serializer"""

    managed = CharField(read_only=True, allow_null=True)


class MetadataSerializer(PassiveSerializer):
    """Serializer for blueprint metadata"""

    name = CharField()
    labels = JSONDictField()


class BlueprintInstanceSerializer(ModelSerializer):
    """Info about a single blueprint instance file"""

    def validate_path(self, path: str) -> str:
        """Ensure the path (if set) specified is retrievable"""
        if path == "" or path.startswith(OCI_PREFIX):
            return path
        files: list[dict] = get_blueprints()
        if path not in [file["path"] for file in files]:
            raise ValidationError(_("Blueprint file does not exist"))
        return path

    def validate_content(self, content: str) -> str:
        """Ensure content (if set) is a valid blueprint"""
        if content == "":
            return content
        context = self.instance.context if self.instance else {}
        valid, logs = Importer.from_string(content, context).validate()
        if not valid:
            raise ValidationError(
                [
                    _("Failed to validate blueprint"),
                    *[f"- {x.event}" for x in logs],
                ]
            )
        return content

    def validate(self, attrs: dict) -> dict:
        if attrs.get("path", "") == "" and attrs.get("content", "") == "":
            raise ValidationError(_("Either path or content must be set."))
        return super().validate(attrs)

    class Meta:
        model = BlueprintInstance
        fields = [
            "pk",
            "name",
            "path",
            "context",
            "last_applied",
            "last_applied_hash",
            "status",
            "enabled",
            "managed_models",
            "metadata",
            "content",
        ]
        extra_kwargs = {
            "status": {"read_only": True},
            "last_applied": {"read_only": True},
            "last_applied_hash": {"read_only": True},
            "managed_models": {"read_only": True},
            "metadata": {"read_only": True},
        }


def check_blueprint_perms(blueprint: Blueprint, user: User, explicit_action: str | None = None):
    """Check for individual permissions for each model in a blueprint"""
    for entry in blueprint.iter_entries():
        full_model = entry.get_model(blueprint)
        app, __, model = full_model.partition(".")
        perms = [
            f"{app}.add_{model}",
            f"{app}.change_{model}",
            f"{app}.delete_{model}",
        ]
        if explicit_action:
            perms = [f"{app}.{explicit_action}_{model}"]
        for perm in perms:
            if not user.has_perm(perm):
                raise PermissionDenied(
                    {
                        entry.id: _("User lacks permission to create {model}").format(
                            model=full_model
                        )
                    }
                )


class BlueprintInstanceViewSet(UsedByMixin, ModelViewSet):
    """Blueprint instances"""

    serializer_class = BlueprintInstanceSerializer
    queryset = BlueprintInstance.objects.all()
    search_fields = ["name", "path"]
    filterset_fields = ["name", "path"]
    ordering = ["name"]

    class BlueprintImportResultSerializer(PassiveSerializer):
        """Logs of an attempted blueprint import"""

        logs = LogEventSerializer(many=True, read_only=True)
        success = BooleanField(read_only=True)
        imported = BooleanField(read_only=True)

    @extend_schema(
        responses={
            200: ListSerializer(
                child=inline_serializer(
                    "BlueprintFile",
                    fields={
                        "path": CharField(),
                        "last_m": DateTimeField(),
                        "hash": CharField(),
                        "meta": MetadataSerializer(required=False, read_only=True),
                    },
                )
            )
        }
    )
    @action(detail=False, pagination_class=None, filter_backends=[])
    def available(self, request: Request) -> Response:
        """Get blueprints"""
        files: list[dict] = get_blueprints()
        return Response(files)

    @permission_required("authentik_blueprints.view_blueprintinstance")
    @extend_schema(
        request=None,
        responses={
            200: BlueprintInstanceSerializer(),
        },
    )
    @action(detail=True, pagination_class=None, filter_backends=[], methods=["POST"])
    def apply(self, request: Request, *args, **kwargs) -> Response:
        """Apply a blueprint"""
        blueprint = self.get_object()
        apply_blueprint.send_with_options(args=(blueprint.pk,), rel_obj=blueprint)
        return self.retrieve(request, *args, **kwargs)

    def _blueprint_from_upload(self, body: BlueprintUploadSerializer) -> Importer:
        string_contents = ""
        if body.validated_data.get("file"):
            file = cast(InMemoryUploadedFile, body.validated_data["file"])
            string_contents = file.read().decode()
        elif body.validated_data.get("path"):
            string_contents = BlueprintInstance(
                path=body.validated_data.get("path")
            ).retrieve_file()
        else:
            raise ValidationError("Either path or file must be set")
        context = body.validated_data.get("context") or {}
        try:
            importer = Importer.from_string(string_contents, context)
        except EntryInvalidError as exc:
            raise ValidationError(_("Invalid blueprint file: {exc}").format(exc=str(exc))) from None

        check_blueprint_perms(importer.blueprint, self.request.user)
        return importer

    @extend_schema(
        request={"multipart/form-data": BlueprintUploadSerializer},
        responses={200: BlueprintImportResultSerializer},
    )
    @action(
        url_path="validate",
        url_name="validate",
        detail=False,
        methods=["POST"],
        parser_classes=(MultiPartParser,),
    )
    @validate(BlueprintUploadSerializer)
    def validate_(self, request: Request, body: BlueprintUploadSerializer) -> Response:
        """Validate blueprint from .yaml file and return any errors"""
        importer = self._blueprint_from_upload(body)
        valid, logs = importer.validate()

        import_response = self.BlueprintImportResultSerializer(
            data={
                "logs": [LogEventSerializer(log).data for log in logs],
                "success": valid,
                "imported": False,
            }
        )
        import_response.is_valid(raise_exception=True)
        return Response(data=import_response.initial_data, status=200)

    @extend_schema(
        request={"multipart/form-data": BlueprintUploadSerializer},
        responses={200: BlueprintImportResultSerializer},
    )
    @action(
        url_path="import",
        url_name="import",
        detail=False,
        methods=["POST"],
        parser_classes=(MultiPartParser,),
    )
    @validate(BlueprintUploadSerializer)
    def import_(self, request: Request, body: BlueprintUploadSerializer) -> Response:
        """Import blueprint from .yaml file and apply it once, without creating an instance"""
        return self._import(self._blueprint_from_upload(body))

    @extend_schema(
        request={"application/json": OpenApiTypes.OBJECT},
        responses={200: BlueprintImportResultSerializer},
    )
    @action(
        url_path="import_json",
        url_name="import-json",
        detail=False,
        methods=["POST"],
        parser_classes=(JSONParser,),
    )
    def import_json(self, request: Request) -> Response:
        """Import blueprint from a JSON body (see blueprints/schema.json) and apply it once,
        without creating an instance. References to other entries use
        `{"$type": "keyof", "ref": "<id>"}`. Validation errors are returned keyed by entry `id`."""
        try:
            importer = Importer.from_string(dumps(request.data))
        except EntryInvalidError as exc:
            raise ValidationError(_("Invalid blueprint: {exc}").format(exc=str(exc))) from None
        # A blueprint that only creates objects only needs `add` permissions
        only_creates = all(
            entry.state == BlueprintEntryDesiredState.MUST_CREATED
            for entry in importer.blueprint.iter_entries()
        )
        check_blueprint_perms(
            importer.blueprint, request.user, explicit_action="add" if only_creates else None
        )
        return self._import(importer, raise_validation_errors=True)

    def _import(self, importer: Importer, raise_validation_errors: bool = False) -> Response:
        try:
            valid, logs = importer.validate(raise_validation_errors=raise_validation_errors)
        except EntryInvalidError as exc:
            if not exc.validation_error:
                raise ValidationError(str(exc)) from None
            raise ValidationError({exc.entry_id: exc.validation_error.detail}) from None

        import_response = self.BlueprintImportResultSerializer(
            data={
                "logs": [LogEventSerializer(log).data for log in logs],
                "success": valid,
                "imported": False,
            }
        )
        import_response.is_valid(raise_exception=True)

        if valid:
            import_response.initial_data["imported"] = importer.apply()
            import_response.is_valid()
        return Response(data=import_response.initial_data, status=200)
