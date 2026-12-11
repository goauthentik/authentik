"""saml sp models"""

from typing import Any

from django.db import models
from django.http import HttpRequest
from django.templatetags.static import static
from django.urls import reverse
from django.utils.translation import gettext_lazy as _
from lxml.etree import XMLSyntaxError, _Element  # nosec
from rest_framework.serializers import Serializer

from authentik.common.saml.constants import (
    DSA_SHA1,
    ECDSA_SHA1,
    ECDSA_SHA256,
    ECDSA_SHA384,
    ECDSA_SHA512,
    NS_SAML_ASSERTION,
    NS_SAML_PROTOCOL,
    RSA_SHA1,
    RSA_SHA256,
    RSA_SHA384,
    RSA_SHA512,
    SAML_ATTRIBUTES_GROUP,
    SAML_BINDING_POST,
    SAML_BINDING_REDIRECT,
    SAML_NAME_ID_FORMAT_EMAIL,
    SAML_NAME_ID_FORMAT_PERSISTENT,
    SAML_NAME_ID_FORMAT_TRANSIENT,
    SAML_NAME_ID_FORMAT_UNSPECIFIED,
    SAML_NAME_ID_FORMAT_WINDOWS,
    SAML_NAME_ID_FORMAT_X509,
    SHA1,
    SHA256,
    SHA384,
    SHA512,
)
from authentik.common.saml.utils import get_element_text
from authentik.core.models import (
    Group,
    GroupSourceConnection,
    PropertyMapping,
    PropertyMappingTestExample,
    Source,
    User,
    UserSourceConnection,
)
from authentik.core.types import UILoginButton, UserSettingSerializer
from authentik.crypto.models import CertificateKeyPair
from authentik.flows.challenge import RedirectChallenge
from authentik.flows.models import Flow
from authentik.lib.expression.evaluator import BaseEvaluator
from authentik.lib.models import DomainlessURLValidator
from authentik.lib.utils.time import timedelta_string_validator
from authentik.lib.xml import UnsafeXML, lxml_from_string

# Unsigned SAML Response used as the example `root` when testing SAML source property mappings
TEST_EXAMPLE_RESPONSE = (
    f'<samlp:Response xmlns:samlp="{NS_SAML_PROTOCOL}" xmlns:saml="{NS_SAML_ASSERTION}"'
    ' ID="_8e8dc5f69a98cc4c1ff3427e5ce34606fd672f91e6" Version="2.0"'
    ' IssueInstant="2026-01-01T12:00:00Z"'
    ' Destination="https://authentik.example.com/source/saml/example-idp/acs/">'
    "<saml:Issuer>https://idp.example.com/metadata</saml:Issuer>"
    "<samlp:Status>"
    '<samlp:StatusCode Value="urn:oasis:names:tc:SAML:2.0:status:Success"/>'
    "</samlp:Status>"
    '<saml:Assertion ID="_d71a3a8e9fcc45c9e9d248ef7049393fc8f04e5f75" Version="2.0"'
    ' IssueInstant="2026-01-01T12:00:00Z">'
    "<saml:Issuer>https://idp.example.com/metadata</saml:Issuer>"
    "<saml:Subject>"
    f'<saml:NameID Format="{SAML_NAME_ID_FORMAT_EMAIL}">jdoe@example.com</saml:NameID>'
    '<saml:SubjectConfirmation Method="urn:oasis:names:tc:SAML:2.0:cm:bearer">'
    '<saml:SubjectConfirmationData NotOnOrAfter="2026-01-01T12:05:00Z"'
    ' Recipient="https://authentik.example.com/source/saml/example-idp/acs/"/>'
    "</saml:SubjectConfirmation>"
    "</saml:Subject>"
    '<saml:Conditions NotBefore="2026-01-01T11:55:00Z" NotOnOrAfter="2026-01-01T12:05:00Z">'
    "<saml:AudienceRestriction>"
    "<saml:Audience>https://authentik.example.com/source/saml/example-idp/metadata/</saml:Audience>"
    "</saml:AudienceRestriction>"
    "</saml:Conditions>"
    "<saml:AttributeStatement>"
    '<saml:Attribute Name="email">'
    "<saml:AttributeValue>jdoe@example.com</saml:AttributeValue>"
    "</saml:Attribute>"
    '<saml:Attribute Name="firstname">'
    "<saml:AttributeValue>Jane</saml:AttributeValue>"
    "</saml:Attribute>"
    '<saml:Attribute Name="lastname">'
    "<saml:AttributeValue>Doe</saml:AttributeValue>"
    "</saml:Attribute>"
    f'<saml:Attribute Name="{SAML_ATTRIBUTES_GROUP}">'
    "<saml:AttributeValue>engineering</saml:AttributeValue>"
    "<saml:AttributeValue>admins</saml:AttributeValue>"
    "</saml:Attribute>"
    "</saml:AttributeStatement>"
    '<saml:AuthnStatement AuthnInstant="2026-01-01T12:00:00Z"'
    ' SessionIndex="_d71a3a8e9fcc45c9e9d248ef7049393fc8f04e5f75">'
    "<saml:AuthnContext>"
    "<saml:AuthnContextClassRef>"
    "urn:oasis:names:tc:SAML:2.0:ac:classes:PasswordProtectedTransport"
    "</saml:AuthnContextClassRef>"
    "</saml:AuthnContext>"
    "</saml:AuthnStatement>"
    "</saml:Assertion>"
    "</samlp:Response>"
)


class SAMLBindingTypes(models.TextChoices):
    """SAML Binding types"""

    REDIRECT = "REDIRECT", _("Redirect Binding")
    POST = "POST", _("POST Binding")
    POST_AUTO = "POST_AUTO", _("POST Binding with auto-confirmation")

    @property
    def uri(self) -> str:
        """Convert database field to URI"""
        return {
            SAMLBindingTypes.POST: SAML_BINDING_POST,
            SAMLBindingTypes.POST_AUTO: SAML_BINDING_POST,
            SAMLBindingTypes.REDIRECT: SAML_BINDING_REDIRECT,
        }[self]


class SAMLNameIDPolicy(models.TextChoices):
    """SAML NameID Policies"""

    EMAIL = SAML_NAME_ID_FORMAT_EMAIL
    PERSISTENT = SAML_NAME_ID_FORMAT_PERSISTENT
    X509 = SAML_NAME_ID_FORMAT_X509
    WINDOWS = SAML_NAME_ID_FORMAT_WINDOWS
    TRANSIENT = SAML_NAME_ID_FORMAT_TRANSIENT
    UNSPECIFIED = SAML_NAME_ID_FORMAT_UNSPECIFIED


class SAMLSource(Source):
    """Authenticate using an external SAML Identity Provider."""

    pre_authentication_flow = models.ForeignKey(
        Flow,
        on_delete=models.CASCADE,
        help_text=_("Flow used before authentication."),
        related_name="source_pre_authentication",
    )

    issuer_override = models.TextField(
        blank=True,
        default="",
        help_text=_("Also known as Entity ID. Defaults to the Metadata URL."),
    )

    sso_url = models.TextField(
        validators=[DomainlessURLValidator(schemes=("http", "https"))],
        verbose_name=_("SSO URL"),
        help_text=_("URL that the initial Login request is sent to."),
    )
    slo_url = models.TextField(
        validators=[DomainlessURLValidator(schemes=("http", "https"))],
        default=None,
        blank=True,
        null=True,
        verbose_name=_("SLO URL"),
        help_text=_("Optional URL if your IDP supports Single-Logout."),
    )

    allow_idp_initiated = models.BooleanField(
        default=False,
        help_text=_(
            "Allows authentication flows initiated by the IdP. This can be a security risk, "
            "as no validation of the request ID is done."
        ),
    )
    force_authn = models.BooleanField(
        default=False,
        help_text=_(
            "When enabled, the IdP will re-authenticate the user even if a session exists."
        ),
    )
    name_id_policy = models.TextField(
        choices=SAMLNameIDPolicy.choices,
        default=SAMLNameIDPolicy.PERSISTENT,
        help_text=_(
            "Format of the NameID Policy sent to the IdP. Select Unspecified to let the IdP "
            "choose the format of the NameID it returns."
        ),
    )
    binding_type = models.CharField(
        max_length=100,
        choices=SAMLBindingTypes.choices,
        default=SAMLBindingTypes.REDIRECT,
    )

    temporary_user_delete_after = models.TextField(
        default="days=1",
        verbose_name=_("Delete temporary users after"),
        validators=[timedelta_string_validator],
        help_text=_(
            "Time offset when temporary users should be deleted. This only applies if your IDP "
            "uses the NameID Format 'transient', and the user doesn't log out manually. "
            "(Format: hours=1;minutes=2;seconds=3)."
        ),
    )

    verification_kp = models.ForeignKey(
        CertificateKeyPair,
        default=None,
        null=True,
        blank=True,
        help_text=_(
            "When selected, incoming assertion's Signatures will be validated against this "
            "certificate. To allow unsigned Requests, leave on default."
        ),
        on_delete=models.SET_NULL,
        verbose_name=_("Verification Certificate"),
        related_name="+",
    )
    signing_kp = models.ForeignKey(
        CertificateKeyPair,
        default=None,
        null=True,
        blank=True,
        help_text=_("Keypair used to sign outgoing Responses going to the Identity Provider."),
        on_delete=models.SET_NULL,
        verbose_name=_("Signing Keypair"),
    )
    encryption_kp = models.ForeignKey(
        CertificateKeyPair,
        default=None,
        null=True,
        blank=True,
        help_text=_(
            "When selected, incoming assertions are encrypted by the IdP using the public "
            "key of the encryption keypair. The assertion is decrypted by the SP using the "
            "the private key."
        ),
        on_delete=models.SET_NULL,
        verbose_name=_("Encryption Keypair"),
        related_name="+",
    )

    digest_algorithm = models.TextField(
        choices=(
            (SHA1, _("SHA1")),
            (SHA256, _("SHA256")),
            (SHA384, _("SHA384")),
            (SHA512, _("SHA512")),
        ),
        default=SHA256,
    )
    signature_algorithm = models.TextField(
        choices=(
            (RSA_SHA1, _("RSA-SHA1")),
            (RSA_SHA256, _("RSA-SHA256")),
            (RSA_SHA384, _("RSA-SHA384")),
            (RSA_SHA512, _("RSA-SHA512")),
            (ECDSA_SHA1, _("ECDSA-SHA1")),
            (ECDSA_SHA256, _("ECDSA-SHA256")),
            (ECDSA_SHA384, _("ECDSA-SHA384")),
            (ECDSA_SHA512, _("ECDSA-SHA512")),
            (DSA_SHA1, _("DSA-SHA1")),
        ),
        default=RSA_SHA256,
    )

    signed_assertion = models.BooleanField(default=True)
    signed_response = models.BooleanField(default=False)

    @property
    def component(self) -> str:
        return "ak-source-saml-form"

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.sources.saml.api.source import SAMLSourceSerializer

        return SAMLSourceSerializer

    @property
    def property_mapping_type(self) -> type[PropertyMapping]:
        return SAMLSourcePropertyMapping

    def get_base_user_properties(self, root: _Element, assertion: _Element, name_id: Any, **kwargs):
        attributes = {}
        if assertion is None:
            raise ValueError("Assertion element not found")
        attribute_statement = assertion.find(f"{{{NS_SAML_ASSERTION}}}AttributeStatement")
        if attribute_statement is None:
            raise ValueError("Attribute statement element not found")
        # Get all attributes and their values into a dict
        for attribute in attribute_statement.iterchildren():
            key = attribute.attrib["Name"]
            attributes.setdefault(key, [])
            for value in attribute.iterchildren():
                attributes[key].append(get_element_text(value))
        if SAML_ATTRIBUTES_GROUP in attributes:
            attributes["groups"] = attributes[SAML_ATTRIBUTES_GROUP]
            del attributes[SAML_ATTRIBUTES_GROUP]
        # Flatten all lists in the dict
        for key, value in attributes.items():
            if key == "groups":
                continue
            attributes[key] = BaseEvaluator.expr_flatten(value)
        attributes["username"] = get_element_text(name_id)

        return attributes

    def get_base_group_properties(self, group_id: str, **kwargs):
        return {
            "name": group_id,
        }

    def get_issuer(self, request: HttpRequest) -> str:
        """Get Source's Issuer, falling back to our Metadata URL if none is set"""
        if not self.issuer_override:
            return request.build_absolute_uri(
                reverse("authentik_sources_saml:metadata", kwargs={"source_slug": self.slug})
            )
        return self.issuer_override

    @property
    def icon_url(self) -> str:
        icon = super().icon_url
        if not icon:
            return static("authentik/sources/saml/light.png")
        return icon

    def ui_login_button(self, request: HttpRequest) -> UILoginButton:
        return UILoginButton(
            challenge=RedirectChallenge(
                data={
                    "to": reverse(
                        "authentik_sources_saml:login",
                        kwargs={"source_slug": self.slug},
                    ),
                }
            ),
            name=self.name,
            icon_url=self.get_icon_url(request, use_cache=False) or self.icon_url,
            icon_themed_urls=self.get_icon_themed_urls(request, use_cache=False),
            promoted=self.promoted,
        )

    def ui_user_settings(self) -> UserSettingSerializer | None:
        return UserSettingSerializer(
            data={
                "title": self.name,
                "component": "ak-user-settings-source-saml",
                "configure_url": reverse(
                    "authentik_sources_saml:login",
                    kwargs={"source_slug": self.slug},
                ),
                "icon_url": self.icon_url,
                "icon_themed_urls": self.icon_themed_urls,
            }
        )

    def __str__(self):
        return f"SAML Source {self.name}"

    class Meta:
        verbose_name = _("SAML Source")
        verbose_name_plural = _("SAML Sources")


class SAMLSourcePropertyMapping(PropertyMapping):
    """Map SAML properties to User or Group object attributes"""

    expression_allowed_types = [dict]

    @property
    def component(self) -> str:
        return "ak-property-mapping-source-saml-form"

    def get_test_examples(self, source: Source | None = None) -> list[PropertyMappingTestExample]:
        # `root` is the SAML Response as XML, `assertion` and `name_id` are derived from it
        # when they are null, see `get_test_context`
        return [
            PropertyMappingTestExample(
                name=_("SAML User"),
                context={
                    "root": TEST_EXAMPLE_RESPONSE,
                    "assertion": None,
                    "name_id": None,
                    "properties": {
                        "email": "jdoe@example.com",
                        "firstname": "Jane",
                        "lastname": "Doe",
                        "groups": ["engineering", "admins"],
                        "username": "jdoe@example.com",
                        "path": "goauthentik.io/sources/example-idp",
                        "attributes": {},
                    },
                },
                object_type=User,
            ),
            PropertyMappingTestExample(
                name=_("SAML Group"),
                context={
                    "group_id": "engineering",
                    "root": TEST_EXAMPLE_RESPONSE,
                    "assertion": None,
                    "name_id": None,
                    "properties": {
                        "name": "engineering",
                        "attributes": {},
                    },
                },
                object_type=Group,
            ),
        ]

    def get_test_context(self, context: dict[str, Any]) -> dict[str, Any]:
        """Parse `root`, `assertion` and `name_id` from XML, like the SAML Response
        processor does. Null `assertion` and `name_id` are derived from `root`."""
        context = super().get_test_context(context)
        for key in ("root", "assertion", "name_id"):
            value = context.get(key)
            if not isinstance(value, str | bytes):
                continue
            try:
                context[key] = lxml_from_string(value)
            except (XMLSyntaxError, UnsafeXML) as exc:
                raise ValueError(f"'{key}' is not a valid XML document: {exc}") from exc
        root = context.get("root")
        if not isinstance(root, _Element):
            return context
        # Mirrors `ResponseProcessor.get_assertion` and `ResponseProcessor._get_name_id`
        if context.get("assertion") is None:
            context["assertion"] = root.find(f"{{{NS_SAML_ASSERTION}}}Assertion")
        assertion = context["assertion"]
        if context.get("name_id") is None and isinstance(assertion, _Element):
            subject = assertion.find(f"{{{NS_SAML_ASSERTION}}}Subject")
            if subject is not None:
                context["name_id"] = subject.find(f"{{{NS_SAML_ASSERTION}}}NameID")
        return context

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.sources.saml.api.property_mappings import SAMLSourcePropertyMappingSerializer

        return SAMLSourcePropertyMappingSerializer

    class Meta:
        verbose_name = _("SAML Source Property Mapping")
        verbose_name_plural = _("SAML Source Property Mappings")


class UserSAMLSourceConnection(UserSourceConnection):
    """Connection to configured SAML Sources."""

    @property
    def serializer(self) -> Serializer:
        from authentik.sources.saml.api.source_connection import UserSAMLSourceConnectionSerializer

        return UserSAMLSourceConnectionSerializer

    class Meta:
        verbose_name = _("User SAML Source Connection")
        verbose_name_plural = _("User SAML Source Connections")


class GroupSAMLSourceConnection(GroupSourceConnection):
    """Group-source connection"""

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.sources.saml.api.source_connection import (
            GroupSAMLSourceConnectionSerializer,
        )

        return GroupSAMLSourceConnectionSerializer

    class Meta:
        verbose_name = _("Group SAML Source Connection")
        verbose_name_plural = _("Group SAML Source Connections")
