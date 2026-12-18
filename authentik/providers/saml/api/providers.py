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
from rest_framework.fields import BooleanField, CharField, FileField, SerializerMethodField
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
from authentik.crypto.models import CertificateKeyPair, delete_rings, detached_ring_pks
from authentik.crypto.validators import XML_SIGNING_KEY_TYPES, KeyTypeValidator
from authentik.flows.models import Flow, FlowDesignation
from authentik.lib.models import DomainlessURLValidator
from authentik.providers.saml.models import SAMLLogoutMethods, SAMLProvider
from authentik.providers.saml.processors.assertion import AssertionProcessor
from authentik.providers.saml.processors.authn_request_parser import AuthNRequest
from authentik.providers.saml.processors.metadata import MetadataProcessor
from authentik.providers.saml.processors.metadata_parser import (
    ServiceProviderMetadata,
    ServiceProviderMetadataParser,
)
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
        else force_binding
        if force_binding in SAML_BINDINGS_SUPPORTED
        else "__other__"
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


KEYRING_FIELDS = ["verification_kp_ring", "signing_kp_ring", "encryption_kp_ring"]


class SAMLProviderSerializer(ProviderSerializer):
    """SAMLProvider Serializer"""

    # Required only without a metadata URL, see validate(): with one, the ACS URL comes from the
    # metadata.
    acs_url = CharField(
        required=False,
        allow_blank=True,
        validators=[DomainlessURLValidator(schemes=("http", "https"))],
        label=_("ACS URL"),
    )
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

    _metadata: ServiceProviderMetadata | None = None

    def _fetch_and_parse_metadata(
        self, url: str, trust_kp: CertificateKeyPair | None, accept_published_certs: bool
    ) -> ServiceProviderMetadata:
        """Download and parse Service Provider metadata from `url`. With a trust certificate,
        the metadata must be signed by it. Errors are converted to validation errors."""
        try:
            raw_metadata = fetch_metadata(url)
        except MetadataFetchError as exc:
            LOGGER.warning("Failed to download SAML metadata", url=url, exc=exc)
            raise ValidationError({"metadata_url": _("Failed to download metadata.")}) from None
        try:
            return ServiceProviderMetadataParser(
                signing_certificate=trust_kp, accept_published_certs=accept_published_certs
            ).parse(raw_metadata)
        except (ValueError, KeyError) as exc:
            LOGGER.warning("Failed to parse SAML metadata", url=url, exc=exc)
            raise ValidationError({"metadata_url": _("Failed to parse metadata.")}) from None

    def validate(self, attrs: dict):
        effective_url = attrs.get(
            "metadata_url", self.instance.metadata_url if self.instance else ""
        )
        if (
            not effective_url
            and not attrs.get("acs_url")
            and not (self.instance and self.instance.acs_url)
        ):
            raise ValidationError({"acs_url": _("This field is required.")})

        metadata_url = attrs.get("metadata_url", "")
        previous_url = self.instance.metadata_url if self.instance else ""
        trust_kp = attrs.get(
            "metadata_trust_kp", self.instance.metadata_trust_kp if self.instance else None
        )
        accept_published_certs = attrs.get(
            "metadata_accept_published_certs",
            self.instance.metadata_accept_published_certs if self.instance else True,
        )
        # Fetch only when a setting that the metadata depends on actually changed, the form
        # sends every field on each save.
        previous_trust = self.instance.metadata_trust_kp_id if self.instance else None
        previous_accept = self.instance.metadata_accept_published_certs if self.instance else True
        trust_changed = getattr(trust_kp, "pk", None) != previous_trust
        accept_changed = accept_published_certs != previous_accept
        if metadata_url and (metadata_url != previous_url or trust_changed or accept_changed):
            self._metadata = self._fetch_and_parse_metadata(
                metadata_url, trust_kp, accept_published_certs
            )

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

        return super().validate(attrs)

    def _apply_metadata(self, instance: SAMLProvider) -> SAMLProvider:
        if self._metadata is not None:
            self._metadata.apply_to_provider(instance, create_missing_rings=True)
            instance.save()
        return instance

    def create(self, validated_data: dict) -> SAMLProvider:
        return self._apply_metadata(super().create(validated_data))

    def update(self, instance: SAMLProvider, validated_data: dict) -> SAMLProvider:
        # A ring unlinked by the update (switching a usage to a single keypair) is deleted;
        # its keys stay in the certificate list.
        detached = detached_ring_pks(instance, validated_data, KEYRING_FIELDS)
        result = self._apply_metadata(super().update(instance, validated_data))
        delete_rings(detached)
        return result

    class Meta:
        model = SAMLProvider
        fields = ProviderSerializer.Meta.fields + [
            "acs_url",
            "sls_url",
            "metadata_url",
            "metadata_trust_kp",
            "metadata_periodic_update",
            "metadata_accept_published_certs",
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
            "signing_kp_ring",
            "verification_kp_ring",
            "encryption_kp_ring",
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
            "verification_kp": {"validators": [KeyTypeValidator(*XML_SIGNING_KEY_TYPES)]},
            "encryption_kp": {"validators": [KeyTypeValidator(*XML_SIGNING_KEY_TYPES)]},
        }


class SAMLMetadataSerializer(PassiveSerializer):
    """SAML Provider Metadata serializer"""

    metadata = CharField()
    download_url = CharField(required=False, allow_null=True)


class SAMLProviderImportSerializer(PassiveSerializer):
    """Import saml provider from XML Metadata"""

    provider = PrimaryKeyRelatedField(
        queryset=SAMLProvider.objects.all(),
        required=False,
        allow_null=True,
    )
    name = CharField(required=True, allow_blank=False)
    authorization_flow = PrimaryKeyRelatedField(
        queryset=Flow.objects.filter(designation=FlowDesignation.AUTHORIZATION),
        required=False,
        allow_null=True,
    )
    invalidation_flow = PrimaryKeyRelatedField(
        queryset=Flow.objects.filter(designation=FlowDesignation.INVALIDATION),
        required=False,
        allow_null=True,
    )

    file = FileField(required=True)

    signing_certificate = PrimaryKeyRelatedField(
        queryset=CertificateKeyPair.objects.all(),
        required=False,
        allow_null=True,
    )

    create_missing_rings = BooleanField(required=False, default=True)

    def validate(self, attrs: dict):
        target = attrs.get("provider")
        # Apply to existing SAMLProvider.
        if target:
            return attrs

        # Create new SAMLProvider.
        missing = {}
        if not attrs.get("name"):
            missing["name"] = "This field is required when provider is not set."
        if not attrs.get("authorization_flow"):
            missing["authorization_flow"] = "This field is required when provider is not set."
        if not attrs.get("invalidation_flow"):
            missing["invalidation_flow"] = "This field is required when provider is not set."
        if missing:
            raise ValidationError(missing)
        return attrs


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
        """Create provider from SAML Metadata, or apply to an existing provider."""
        file = body.validated_data["file"]
        # Validate syntax first
        try:
            fromstring(file.read())
        except ParseError:
            raise ValidationError(_("Invalid XML Syntax")) from None
        file.seek(0)
        try:
            sig_cert = body.validated_data.get("signing_certificate")
            target: SAMLProvider | None = body.validated_data.get("provider")
            # Applying to an existing provider follows that provider's setting; a new provider
            # accepts the certificates in the metadata.
            accept = target.metadata_accept_published_certs if target is not None else True
            metadata = ServiceProviderMetadataParser(
                signing_certificate=sig_cert, accept_published_certs=accept
            ).parse(file.read().decode())
            name: str = body.validated_data["name"]
            create_missing_rings: bool = body.validated_data.get("create_missing_rings", True)

            if target is not None:
                if target.name != name:
                    target.name = name
                    target.save(update_fields=["name"])

                metadata.apply_to_provider(target, create_missing_rings=create_missing_rings)
                return Response(SAMLProviderSerializer(target).data, status=200)

            provider = metadata.to_provider(
                body.validated_data["name"],
                body.validated_data["authorization_flow"],
                body.validated_data["invalidation_flow"],
            )
            return Response(SAMLProviderSerializer(provider).data, status=201)
        except ValueError as exc:  # pragma: no cover
            LOGGER.warning(str(exc))
            raise ValidationError(
                _("Failed to import Metadata: {messages}").format(messages=str(exc)),
            ) from None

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
