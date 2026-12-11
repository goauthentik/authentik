"""SAMLProvider API Views"""

from collections import OrderedDict
from copy import copy
from hashlib import sha256
from http import HTTPStatus
from json import dumps
from threading import Lock
from xml.etree.ElementTree import ParseError  # nosec

from defusedxml.ElementTree import fromstring
from django.http import HttpRequest
from django.http.response import Http404, HttpResponse, HttpResponseBase, HttpResponseNotModified
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils.http import parse_etags, quote_etag
from django.utils.translation import gettext_lazy as _
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from guardian.shortcuts import get_objects_for_user
from rest_framework.decorators import action
from rest_framework.fields import CharField, FileField, SerializerMethodField
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.renderers import BaseRenderer, JSONRenderer
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import PrimaryKeyRelatedField, ValidationError
from rest_framework.viewsets import ModelViewSet
from structlog.stdlib import get_logger

from authentik import authentik_build_hash, authentik_version
from authentik.api.validation import validate
from authentik.common.saml.constants import (
    DEFAULT_ISSUER,
    SAML_BINDING_REDIRECT,
    SAML_BINDINGS_SUPPORTED,
)
from authentik.common.saml.metadata import MetadataFetchError, fetch_metadata
from authentik.core.api.providers import ProviderSerializer
from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import PassiveSerializer, PropertyMappingPreviewSerializer
from authentik.core.models import Provider
from authentik.crypto.validators import XML_SIGNING_KEY_TYPES, KeyTypeValidator
from authentik.flows.models import Flow, FlowDesignation
from authentik.providers.saml.models import SAMLLogoutMethods, SAMLProvider
from authentik.providers.saml.processors.assertion import AssertionProcessor
from authentik.providers.saml.processors.authn_request_parser import AuthNRequest
from authentik.providers.saml.processors.metadata import MetadataProcessor
from authentik.providers.saml.processors.metadata_parser import (
    ServiceProviderMetadata,
    ServiceProviderMetadataParser,
)
from authentik.providers.saml.tasks import update_saml_provider_metadata
from authentik.rbac.decorators import permission_required

LOGGER = get_logger()

METADATA_CACHE_MAXSIZE = 256
_METADATA_CACHE: OrderedDict[str, str] = OrderedDict()
_METADATA_CACHE_LOCK = Lock()


def _get_cached_metadata(digest: str) -> str | None:
    with _METADATA_CACHE_LOCK:
        metadata = _METADATA_CACHE.get(digest)
        if metadata is not None:
            _METADATA_CACHE.move_to_end(digest)
        return metadata


def _set_cached_metadata(digest: str, metadata: str) -> None:
    with _METADATA_CACHE_LOCK:
        _METADATA_CACHE[digest] = metadata
        _METADATA_CACHE.move_to_end(digest)
        while len(_METADATA_CACHE) > METADATA_CACHE_MAXSIZE:
            _METADATA_CACHE.popitem(last=False)


def metadata_cache_digest(
    provider: SAMLProvider,
    request: HttpRequest,
    *,
    force_binding: str | None = None,
    generator_class: type[MetadataProcessor] = MetadataProcessor,
) -> str:
    """Compute a deterministic digest of every input that affects generated SAML metadata."""
    normalized_binding = (
        ""
        if not force_binding
        else force_binding if force_binding in SAML_BINDINGS_SUPPORTED else "__other__"
    )
    signing_kp = provider.signing_kp
    signing_fields = (
        [
            str(signing_kp.pk),
            signing_kp.kid or "",
            bool(signing_kp.key_data),
            signing_kp.certificate_data,
        ]
        if signing_kp
        else None
    )
    base_url = request.build_absolute_uri(
        reverse(
            "authentik_providers_saml:base",
            kwargs={"application_slug": provider.application.slug},
        )
    )
    payload = dumps(
        [
            authentik_version(),
            authentik_build_hash(),
            f"{generator_class.__module__}.{generator_class.__qualname__}",
            provider.pk,
            provider.name,
            provider.issuer_override,
            bool(provider.verification_kp_id),
            provider.signature_algorithm,
            provider.digest_algorithm,
            signing_fields,
            base_url,
            normalized_binding,
        ],
        separators=(",", ":"),
    )
    return sha256(payload.encode("utf-8")).hexdigest()


class RawXMLDataRenderer(BaseRenderer):
    """Renderer to allow application/xml as value for 'Accept' in the metadata endpoint."""

    media_type = "application/xml"
    format = "xml"

    def render(self, data, accepted_media_type=None, renderer_context=None):
        return data


class SAMLProviderSerializer(ProviderSerializer):
    """SAMLProvider Serializer"""

    url_download_metadata = SerializerMethodField()
    url_issuer = SerializerMethodField()

    # Unified SAML endpoint (primary)
    url_unified = SerializerMethodField()
    url_unified_init = SerializerMethodField()

    # Legacy endpoints (for backward compatibility)
    url_sso_post = SerializerMethodField()
    url_sso_redirect = SerializerMethodField()
    url_sso_init = SerializerMethodField()
    url_slo_post = SerializerMethodField()
    url_slo_redirect = SerializerMethodField()

    metadata = CharField(
        write_only=True,
        required=False,
        allow_blank=True,
        help_text=_(
            "Service Provider metadata XML. When given, the provider's settings are filled "
            "in from it once."
        ),
    )

    _metadata: ServiceProviderMetadata | None = None
    # Metadata uploaded as a file, which is applied once when the provider is saved
    _metadata_file: ServiceProviderMetadata | None = None

    def validate_metadata(self, metadata: str) -> str:
        """Ensure uploaded metadata is parseable Service Provider metadata"""
        if metadata:
            self._metadata_file = parse_metadata(metadata)
        return metadata

    def validate_metadata_url(self, metadata_url: str) -> str:
        """Ensure a newly set metadata URL points at parseable Service Provider metadata"""
        if not metadata_url:
            return metadata_url
        if self.instance and self.instance.metadata_url == metadata_url:
            return metadata_url
        self._metadata = parse_metadata(fetch_metadata_or_raise(metadata_url))
        return metadata_url

    def _apply_metadata_file(self, instance: SAMLProvider) -> SAMLProvider:
        if self._metadata_file and self._metadata_file.apply_to_provider(instance):
            instance.save()
        return instance

    def create(self, validated_data: dict) -> SAMLProvider:
        instance: SAMLProvider = super().create(validated_data)
        if instance.metadata_url:
            update_saml_provider_metadata.send(instance.pk)
        return self._apply_metadata_file(instance)

    def update(self, instance: SAMLProvider, validated_data: dict) -> SAMLProvider:
        previous_url = instance.metadata_url
        instance = super().update(instance, validated_data)
        if instance.metadata_url and instance.metadata_url != previous_url:
            update_saml_provider_metadata.send(instance.pk)
        return self._apply_metadata_file(instance)

    def get_url_download_metadata(self, instance: SAMLProvider) -> str:
        """Get metadata download URL"""
        if "request" not in self._context:
            return ""
        request: HttpRequest = self._context["request"]._request
        try:
            return request.build_absolute_uri(
                reverse(
                    "authentik_providers_saml:metadata-download",
                    kwargs={"application_slug": instance.application.slug},
                )
            )
        except Provider.application.RelatedObjectDoesNotExist:
            return request.build_absolute_uri(
                reverse(
                    "authentik_api:samlprovider-metadata",
                    kwargs={
                        "pk": instance.pk,
                    },
                )
                + "?download"
            )

    def get_url_issuer(self, instance: SAMLProvider) -> str:
        """Get Issuer/EntityID URL"""
        if instance.issuer_override:
            return instance.issuer_override
        if "request" not in self._context:
            return DEFAULT_ISSUER
        request: HttpRequest = self._context["request"]._request
        try:
            return request.build_absolute_uri(
                reverse(
                    "authentik_providers_saml:metadata-download",
                    kwargs={"application_slug": instance.application.slug},
                )
            )
        except Provider.application.RelatedObjectDoesNotExist:
            return DEFAULT_ISSUER

    def get_url_unified(self, instance: SAMLProvider) -> str:
        """Get unified SAML endpoint URL (handles SSO and SLO)"""
        if "request" not in self._context:
            return ""
        request: HttpRequest = self._context["request"]._request
        try:
            return request.build_absolute_uri(
                reverse(
                    "authentik_providers_saml:base",
                    kwargs={"application_slug": instance.application.slug},
                )
            )
        except Provider.application.RelatedObjectDoesNotExist:
            return "-"

    def get_url_unified_init(self, instance: SAMLProvider) -> str:
        """Get IdP-initiated SAML URL"""
        if "request" not in self._context:
            return ""
        request: HttpRequest = self._context["request"]._request
        try:
            return request.build_absolute_uri(
                reverse(
                    "authentik_providers_saml:init",
                    kwargs={"application_slug": instance.application.slug},
                )
            )
        except Provider.application.RelatedObjectDoesNotExist:
            return "-"

    def get_url_sso_post(self, instance: SAMLProvider) -> str:
        """Get SSO Post URL"""
        if "request" not in self._context:
            return ""
        request: HttpRequest = self._context["request"]._request
        try:
            return request.build_absolute_uri(
                reverse(
                    "authentik_providers_saml:sso-post",
                    kwargs={"application_slug": instance.application.slug},
                )
            )
        except Provider.application.RelatedObjectDoesNotExist:
            return "-"

    def get_url_sso_redirect(self, instance: SAMLProvider) -> str:
        """Get SSO Redirect URL"""
        if "request" not in self._context:
            return ""
        request: HttpRequest = self._context["request"]._request
        try:
            return request.build_absolute_uri(
                reverse(
                    "authentik_providers_saml:sso-redirect",
                    kwargs={"application_slug": instance.application.slug},
                )
            )
        except Provider.application.RelatedObjectDoesNotExist:
            return "-"

    def get_url_sso_init(self, instance: SAMLProvider) -> str:
        """Get SSO IDP-Initiated URL"""
        if "request" not in self._context:
            return ""
        request: HttpRequest = self._context["request"]._request
        try:
            return request.build_absolute_uri(
                reverse(
                    "authentik_providers_saml:sso-init",
                    kwargs={"application_slug": instance.application.slug},
                )
            )
        except Provider.application.RelatedObjectDoesNotExist:
            return "-"

    def get_url_slo_post(self, instance: SAMLProvider) -> str:
        """Get SLO POST URL"""
        if "request" not in self._context:
            return ""
        request: HttpRequest = self._context["request"]._request
        try:
            return request.build_absolute_uri(
                reverse(
                    "authentik_providers_saml:slo-post",
                    kwargs={"application_slug": instance.application.slug},
                )
            )
        except Provider.application.RelatedObjectDoesNotExist:
            return "-"

    def get_url_slo_redirect(self, instance: SAMLProvider) -> str:
        """Get SLO redirect URL"""
        if "request" not in self._context:
            return ""
        request: HttpRequest = self._context["request"]._request
        try:
            return request.build_absolute_uri(
                reverse(
                    "authentik_providers_saml:slo-redirect",
                    kwargs={"application_slug": instance.application.slug},
                )
            )
        except Provider.application.RelatedObjectDoesNotExist:
            return "-"

    def validate(self, attrs: dict):
        signing_kp = attrs.get("signing_kp")
        if signing_kp:
            if not attrs.get("sign_assertion") and not attrs.get("sign_response"):
                raise ValidationError(
                    _(
                        "With a signing keypair selected, at least one of 'Sign assertion' "
                        "and 'Sign Response' must be selected."
                    )
                )

        # Validate logout_method - backchannel is only available with POST SLS binding
        if (
            attrs.get("logout_method") == SAMLLogoutMethods.BACKCHANNEL
            and attrs.get("sls_binding") == SAML_BINDING_REDIRECT
        ):
            # Auto-correct to frontchannel_iframe
            attrs["logout_method"] = SAMLLogoutMethods.FRONTCHANNEL_IFRAME

        previous_url = self.instance.metadata_url if self.instance else ""
        if attrs.pop("metadata", "") and attrs.get("metadata_url", previous_url):
            # An uploaded file is applied once, while a metadata URL keeps overwriting the
            # same settings, so the two can't be combined.
            raise ValidationError(
                {"metadata": _("A metadata file can't be combined with a metadata URL.")}
            )

        has_acs_url = bool(attrs.get("acs_url") or (self.instance and self.instance.acs_url))
        if not has_acs_url:
            metadata = self._metadata_file or self._metadata
            if metadata:
                # The remaining settings are applied when the provider is saved, for a
                # metadata URL by `update_saml_provider_metadata`
                attrs["acs_url"] = metadata.acs_location
            elif not (self.instance and self.instance.metadata_url):
                raise ValidationError(
                    {
                        "acs_url": _(
                            "Either an ACS URL, a metadata URL or a metadata file is required."
                        )
                    }
                )

        return super().validate(attrs)

    class Meta:
        model = SAMLProvider
        fields = ProviderSerializer.Meta.fields + [
            "acs_url",
            "sls_url",
            "audience",
            "issuer_override",
            "assertion_valid_not_before",
            "assertion_valid_not_on_or_after",
            "session_valid_not_on_or_after",
            "property_mappings",
            "name_id_mapping",
            "authn_context_class_ref_mapping",
            "digest_algorithm",
            "signature_algorithm",
            "signing_kp",
            "verification_kp",
            "encryption_kp",
            "encryption_algorithm",
            "sign_assertion",
            "sign_response",
            "sign_logout_request",
            "sign_logout_response",
            "ignore_force_authn",
            "sp_binding",
            "sls_binding",
            "logout_method",
            "default_relay_state",
            "default_name_id_policy",
            "jwt_federation_providers",
            "url_download_metadata",
            "metadata_url",
            "metadata",
            "url_issuer",
            "url_unified",
            "url_unified_init",
            "url_sso_post",
            "url_sso_redirect",
            "url_sso_init",
            "url_slo_post",
            "url_slo_redirect",
        ]
        extra_kwargs = {
            **ProviderSerializer.Meta.extra_write_kwargs,
            "signing_kp": {"validators": [KeyTypeValidator(*XML_SIGNING_KEY_TYPES)]},
            # Filled in from the metadata when a metadata URL or file is given
            "acs_url": {"required": False, "allow_blank": True},
            "verification_kp": {"validators": [KeyTypeValidator(*XML_SIGNING_KEY_TYPES)]},
            "encryption_kp": {"validators": [KeyTypeValidator(*XML_SIGNING_KEY_TYPES)]},
        }


class SAMLMetadataSerializer(PassiveSerializer):
    """SAML Provider Metadata serializer"""

    metadata = CharField()
    download_url = CharField(required=False, allow_null=True)


class SAMLProviderImportSerializer(PassiveSerializer):
    """Import saml provider from XML Metadata, either uploaded as a file or fetched from a URL"""

    name = CharField(required=True)
    authorization_flow = PrimaryKeyRelatedField(
        queryset=Flow.objects.filter(designation=FlowDesignation.AUTHORIZATION),
    )
    invalidation_flow = PrimaryKeyRelatedField(
        queryset=Flow.objects.filter(designation=FlowDesignation.INVALIDATION),
    )
    file = FileField(required=False)
    url = CharField(required=False, allow_blank=True)

    def validate(self, attrs: dict) -> dict:
        if bool(attrs.get("file")) == bool(attrs.get("url")):
            raise ValidationError(_("Either a metadata file or a metadata URL is required."))
        return attrs


def fetch_metadata_or_raise(url: str) -> str:
    """Download metadata from `url`, converting download errors to a validation error"""
    try:
        return fetch_metadata(url)
    except MetadataFetchError as exc:
        raise ValidationError({"url": str(exc)}) from None


def parse_metadata(raw_metadata: str | bytes) -> ServiceProviderMetadata:
    """Parse metadata, converting syntax and content errors to validation errors"""
    try:
        fromstring(raw_metadata)
    except ParseError:
        raise ValidationError(_("Invalid XML Syntax")) from None
    if isinstance(raw_metadata, bytes):
        raw_metadata = raw_metadata.decode()
    try:
        return ServiceProviderMetadataParser().parse(raw_metadata)
    except (ValueError, KeyError) as exc:
        LOGGER.warning(str(exc))
        raise ValidationError(
            _("Failed to import Metadata: {messages}".format_map({"messages": str(exc)})),
        ) from None


class SAMLProviderViewSet(UsedByMixin, ModelViewSet):
    """SAMLProvider Viewset"""

    queryset = SAMLProvider.objects.all()
    serializer_class = SAMLProviderSerializer
    filterset_fields = "__all__"
    ordering = ["name"]
    search_fields = ["name"]

    metadata_generator_class = MetadataProcessor

    @extend_schema(
        responses={
            200: SAMLMetadataSerializer(many=False),
            404: OpenApiResponse(description="Provider has no application assigned"),
        },
        parameters=[
            OpenApiParameter(
                name="download",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.BOOL,
            ),
            OpenApiParameter(
                name="force_binding",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.STR,
                enum=SAML_BINDINGS_SUPPORTED,
                description="Optionally force the metadata to only include one binding.",
            ),
            # Explicitly excluded, because otherwise spectacular automatically
            # add it when using multiple renderer_classes
            OpenApiParameter(
                name="format",
                exclude=True,
                required=False,
            ),
        ],
    )
    @action(
        methods=["GET"],
        detail=True,
        permission_classes=[AllowAny],
        renderer_classes=[JSONRenderer, RawXMLDataRenderer],
    )
    def metadata(self, request: Request, pk: int) -> HttpResponseBase:
        """Return metadata as XML string"""
        # We don't use self.get_object() on purpose as this view is un-authenticated
        try:
            provider = get_object_or_404(
                self.queryset.model.objects.select_related("application", "signing_kp"),
                pk=pk,
            )
        except ValueError:
            raise Http404 from None
        try:
            force_binding = request.query_params.get("force_binding", None)
            is_download = "download" in request.query_params
            digest = metadata_cache_digest(
                provider,
                request,
                force_binding=force_binding,
                generator_class=self.metadata_generator_class,
            )
            etag = quote_etag(f"{digest}:xml" if is_download else f"{digest}:json")
            # No Last-Modified exists, so If-Unmodified-Since must be ignored (RFC 9110 13.1.4);
            # get_conditional_response() treats it as failed instead, so check ETags directly.
            if_match = parse_etags(request.META.get("HTTP_IF_MATCH", ""))
            if if_match and "*" not in if_match and etag not in if_match:
                return HttpResponse(status=HTTPStatus.PRECONDITION_FAILED)
            if_none_match = parse_etags(request.META.get("HTTP_IF_NONE_MATCH", ""))
            if "*" in if_none_match or etag in {tag.removeprefix("W/") for tag in if_none_match}:
                not_modified = HttpResponseNotModified()
                not_modified["ETag"] = etag
                not_modified["Cache-Control"] = "private, no-cache"
                return not_modified
            metadata = _get_cached_metadata(digest)
            if metadata is None:
                proc = self.metadata_generator_class(provider, request)
                proc.force_binding = force_binding
                metadata = proc.build_entity_descriptor()
                _set_cached_metadata(digest, metadata)
            if is_download:
                response: HttpResponse = HttpResponse(metadata, content_type="application/xml")
                response["Content-Disposition"] = (
                    f'attachment; filename="{provider.name}_authentik_meta.xml"'
                )
            else:
                response = Response({"metadata": metadata}, content_type="application/json")
            response["ETag"] = etag
            response["Cache-Control"] = "private, no-cache"
            return response
        except Provider.application.RelatedObjectDoesNotExist:
            raise Http404 from None

    @permission_required(
        None,
        [
            "authentik_providers_saml.add_samlprovider",
            "authentik_crypto.add_certificatekeypair",
        ],
    )
    @extend_schema(
        request={
            "multipart/form-data": SAMLProviderImportSerializer,
        },
        responses={
            201: SAMLProviderSerializer,
            400: OpenApiResponse(description="Bad request"),
        },
    )
    @action(detail=False, methods=["POST"], parser_classes=(MultiPartParser,))
    @validate(SAMLProviderImportSerializer)
    def import_metadata(self, request: Request, body: SAMLProviderImportSerializer) -> Response:
        """Create provider from SAML Metadata"""
        url = body.validated_data.get("url")
        if url:
            raw_metadata = fetch_metadata_or_raise(url)
        else:
            raw_metadata = body.validated_data["file"].read()
        metadata = parse_metadata(raw_metadata)
        provider = metadata.to_provider(
            body.validated_data["name"],
            body.validated_data["authorization_flow"],
            body.validated_data["invalidation_flow"],
            metadata_url=url or "",
        )
        # Return the created provider for use in workflows like the application wizard
        return Response(SAMLProviderSerializer(provider).data, status=201)

    @permission_required(
        "authentik_providers_saml.view_samlprovider",
    )
    @extend_schema(
        responses={
            200: PropertyMappingPreviewSerializer(),
            400: OpenApiResponse(description="Bad request"),
        },
        parameters=[
            OpenApiParameter(
                name="for_user",
                location=OpenApiParameter.QUERY,
                type=OpenApiTypes.INT,
            )
        ],
    )
    @action(detail=True, methods=["GET"])
    def preview_user(self, request: Request, pk: int) -> Response:
        """Preview user data for provider"""
        provider: SAMLProvider = self.get_object()
        for_user = request.user
        if "for_user" in request.query_params:
            try:
                for_user = (
                    get_objects_for_user(request.user, "authentik_core.preview_user")
                    .filter(pk=request.query_params.get("for_user"))
                    .first()
                )
                if not for_user:
                    raise ValidationError({"for_user": "User not found"})
            except ValueError:
                raise ValidationError({"for_user": "input must be numerical"}) from None

        new_request = copy(request._request)
        new_request.user = for_user

        processor = AssertionProcessor(provider, new_request, AuthNRequest())
        attributes = processor.get_attributes()
        name_id = processor.get_name_id()
        data = []
        for attribute in attributes:
            item = {"Value": []}
            item.update(attribute.attrib)
            for value in attribute:
                item["Value"].append(value.text)
            data.append(item)
        serializer = PropertyMappingPreviewSerializer(
            instance={"preview": {"attributes": data, "nameID": name_id.text}}
        )
        return Response(serializer.data)
