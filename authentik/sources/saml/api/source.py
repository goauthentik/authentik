"""SAMLSource API Views"""

from xml.etree.ElementTree import ParseError  # nosec

from defusedxml.ElementTree import fromstring
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.fields import SerializerMethodField
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import (
    CharField,
    FileField,
    PrimaryKeyRelatedField,
    ValidationError,
)
from rest_framework.viewsets import ModelViewSet
from structlog.stdlib import get_logger

from authentik.api.validation import validate
from authentik.common.saml.metadata import MetadataFetchError, fetch_metadata
from authentik.core.api.sources import SourceSerializer
from authentik.core.api.used_by import UsedByMixin
from authentik.core.api.utils import PassiveSerializer
from authentik.crypto.models import CertificateKeyPair, delete_rings, detached_ring_pks
from authentik.crypto.validators import XML_SIGNING_KEY_TYPES, KeyTypeValidator
from authentik.flows.models import Flow
from authentik.providers.saml.api.providers import SAMLMetadataSerializer
from authentik.rbac.decorators import permission_required
from authentik.sources.saml.models import SAMLSource
from authentik.sources.saml.processors.metadata import MetadataProcessor
from authentik.sources.saml.processors.metadata_parser import (
    IdentityProviderMetadata,
    IdentityProviderMetadataParser,
)

LOGGER = get_logger()


KEYRING_FIELDS = ["verification_kp_ring", "signing_kp_ring", "encryption_kp_ring"]


class SAMLSourceSerializer(SourceSerializer):
    """SAMLSource Serializer."""

    url_issuer = SerializerMethodField()

    _metadata: IdentityProviderMetadata | None = None

    def get_url_issuer(self, instance: SAMLSource) -> str:
        """Get the resolved Issuer, falling back to the metadata URL when unset"""
        if "request" not in self._context:
            return instance.issuer_override or ""
        return instance.get_issuer(self._context["request"]._request)

    def _fetch_and_parse_metadata(
        self, url: str, trust_kp: CertificateKeyPair | None, accept_published_certs: bool
    ) -> IdentityProviderMetadata:
        """Download and parse IdP metadata from `url`, converting errors to validation errors.
        With a trust certificate, the metadata must be signed by it."""
        try:
            raw_metadata = fetch_metadata(url)
        except MetadataFetchError as exc:
            LOGGER.warning("Failed to download SAML metadata", url=url, exc=exc)
            raise ValidationError({"metadata_url": _("Failed to download metadata.")}) from None
        try:
            fromstring(raw_metadata)
        except ParseError:
            raise ValidationError({"metadata_url": _("Invalid XML Syntax")}) from None
        try:
            return IdentityProviderMetadataParser(
                signing_certificate=trust_kp, accept_published_certs=accept_published_certs
            ).parse(raw_metadata)
        except (ValueError, KeyError) as exc:
            LOGGER.warning("Failed to parse SAML metadata", url=url, exc=exc)
            raise ValidationError({"metadata_url": _("Failed to parse metadata.")}) from None

    def validate(self, attrs: dict):
        if attrs.get("verification_kp"):
            if not attrs.get("signed_assertion") and not attrs.get("signed_response"):
                raise ValidationError(
                    _(
                        "With a Verification Certificate selected, at least one of"
                        " 'Verify Assertion Signature' or 'Verify Response Signature' "
                        "must be selected."
                    )
                )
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
        has_sso_url = bool(attrs.get("sso_url") or (self.instance and self.instance.sso_url))
        if not has_sso_url and not metadata_url:
            raise ValidationError(
                {"sso_url": _("Either an SSO URL or a metadata URL is required.")}
            )
        return super().validate(attrs)

    def _apply_metadata(self, instance: SAMLSource) -> SAMLSource:
        if self._metadata and self._metadata.apply_to_source(instance):
            instance.save()
        return instance

    def create(self, validated_data: dict) -> SAMLSource:
        return self._apply_metadata(super().create(validated_data))

    def update(self, instance: SAMLSource, validated_data: dict) -> SAMLSource:
        # A ring unlinked by the update (switching a usage to a single keypair) is deleted;
        # its keys stay in the certificate list.
        detached = detached_ring_pks(instance, validated_data, KEYRING_FIELDS)
        result = self._apply_metadata(super().update(instance, validated_data))
        delete_rings(detached)
        return result

    class Meta:
        model = SAMLSource
        fields = SourceSerializer.Meta.fields + [
            "group_matching_mode",
            "pre_authentication_flow",
            "issuer_override",
            "url_issuer",
            "metadata_url",
            "metadata_trust_kp",
            "metadata_periodic_update",
            "metadata_accept_published_certs",
            "sso_url",
            "slo_url",
            "allow_idp_initiated",
            "force_authn",
            "name_id_policy",
            "binding_type",
            "verification_kp",
            "signing_kp",
            "verification_kp_ring",
            "signing_kp_ring",
            "encryption_kp",
            "encryption_kp_ring",
            "digest_algorithm",
            "signature_algorithm",
            "temporary_user_delete_after",
            "signed_assertion",
            "signed_response",
        ]
        extra_kwargs = {
            # Filled in from the metadata when a metadata URL is given
            "sso_url": {"required": False, "allow_blank": True},
            "signing_kp": {"validators": [KeyTypeValidator(*XML_SIGNING_KEY_TYPES)]},
            "verification_kp": {"validators": [KeyTypeValidator(*XML_SIGNING_KEY_TYPES)]},
            "encryption_kp": {"validators": [KeyTypeValidator(*XML_SIGNING_KEY_TYPES)]},
        }


class SAMLSourceImportSerializer(PassiveSerializer):
    """Import SAML source from IdP XML Metadata"""

    source = PrimaryKeyRelatedField(
        queryset=SAMLSource.objects.all(),
        required=False,
        allow_null=True,
    )
    name = CharField(required=True, allow_blank=False)
    pre_authentication_flow = PrimaryKeyRelatedField(
        queryset=Flow.objects.all(),
        required=False,
        allow_null=True,
    )
    file = FileField(required=True)

    signing_certificate = PrimaryKeyRelatedField(
        queryset=CertificateKeyPair.objects.all(),
        required=False,
        allow_null=True,
    )

    def validate(self, attrs: dict):
        target = attrs.get("source")
        if target:
            return attrs

        missing = {}
        if not attrs.get("name"):
            missing["name"] = "This field is required when source is not set."
        if not attrs.get("pre_authentication_flow"):
            missing["pre_authentication_flow"] = "This field is required when source is not set."
        if missing:
            raise ValidationError(missing)
        return attrs


class SAMLSourceViewSet(UsedByMixin, ModelViewSet):
    """SAMLSource Viewset"""

    queryset = SAMLSource.objects.all()
    serializer_class = SAMLSourceSerializer
    lookup_field = "slug"
    filterset_fields = [
        "pbm_uuid",
        "name",
        "slug",
        "enabled",
        "authentication_flow",
        "enrollment_flow",
        "managed",
        "policy_engine_mode",
        "user_matching_mode",
        "pre_authentication_flow",
        "issuer_override",
        "metadata_url",
        "metadata_trust_kp",
        "metadata_periodic_update",
        "metadata_accept_published_certs",
        "sso_url",
        "slo_url",
        "allow_idp_initiated",
        "force_authn",
        "name_id_policy",
        "binding_type",
        "verification_kp",
        "verification_kp_ring",
        "signing_kp",
        "signing_kp_ring",
        "encryption_kp",
        "encryption_kp_ring",
        "digest_algorithm",
        "signature_algorithm",
        "temporary_user_delete_after",
        "signed_assertion",
        "signed_response",
    ]
    search_fields = ["name", "slug"]
    ordering = ["name"]

    @extend_schema(responses={200: SAMLMetadataSerializer(many=False)})
    @action(methods=["GET"], detail=True)
    def metadata(self, request: Request, slug: str) -> Response:
        """Return metadata as XML string"""
        source = self.get_object()
        metadata = MetadataProcessor(source, request).build_entity_descriptor()
        return Response(
            {
                "metadata": metadata,
                "download_url": reverse(
                    "authentik_sources_saml:metadata",
                    kwargs={
                        "source_slug": source.slug,
                    },
                ),
            }
        )

    @permission_required(
        None,
        [
            "authentik_sources_saml.add_samlsource",
            "authentik_crypto.add_certificatekeypair",
        ],
    )
    @extend_schema(
        request={
            "multipart/form-data": SAMLSourceImportSerializer,
        },
        responses={
            201: SAMLSourceSerializer,
            400: None,
        },
    )
    @action(detail=False, methods=["POST"], parser_classes=(MultiPartParser,))
    @validate(SAMLSourceImportSerializer)
    def import_metadata(self, request: Request, body: SAMLSourceImportSerializer) -> Response:
        """Create source from IdP SAML metadata, or apply to an existing source."""
        file = body.validated_data["file"]

        try:
            fromstring(file.read())
        except ParseError:
            raise ValidationError(_("Invalid XML Syntax")) from None
        file.seek(0)

        try:
            sig_cert = body.validated_data.get("signing_certificate")
            target: SAMLSource | None = body.validated_data.get("source")
            # Applying to an existing source follows that source's setting; a new source
            # accepts the certificates in the metadata.
            accept = target.metadata_accept_published_certs if target is not None else True
            metadata = IdentityProviderMetadataParser(
                signing_certificate=sig_cert, accept_published_certs=accept
            ).parse(file.read().decode())
            name: str = body.validated_data["name"]

            if target is not None:
                if not (
                    request.user.has_perm("authentik_sources_saml.change_samlsource")
                    or request.user.has_perm("authentik_sources_saml.change_samlsource", target)
                ):
                    raise PermissionDenied()
                if target.name != name:
                    target.name = name
                    target.save(update_fields=["name"])

                if metadata.apply_to_source(target):
                    target.save()
                return Response(
                    SAMLSourceSerializer(target, context={"request": request}).data,
                    status=200,
                )
            source = metadata.to_source(
                name=name,
                pre_authentication_flow=body.validated_data["pre_authentication_flow"],
            )
            return Response(
                SAMLSourceSerializer(source, context={"request": request}).data,
                status=201,
            )
        except ValueError as exc:
            raise ValidationError(
                _("Failed to import Metadata: {messages}".format_map({"messages": str(exc)}))
            ) from None
