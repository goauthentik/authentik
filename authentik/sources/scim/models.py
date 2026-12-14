"""SCIM Source"""

from typing import Any
from uuid import uuid4

from django.db import models
from django.templatetags.static import static
from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import BaseSerializer, Serializer

from authentik.core.models import (
    Group,
    PropertyMapping,
    PropertyMappingTestExample,
    Source,
    Token,
    User,
)
from authentik.lib.models import InternallyManagedMixin, SerializerModel
from authentik.sources.scim.constants import SCIM_URN_GROUP, SCIM_URN_USER, SCIM_URN_USER_ENTERPRISE


class SCIMSource(Source):
    """System for Cross-domain Identity Management Source, allows for
    cross-system user provisioning"""

    token = models.ForeignKey(Token, on_delete=models.CASCADE, null=True, default=None)

    @property
    def service_account_identifier(self) -> str:
        return f"ak-source-scim-{self.pk}"

    @property
    def component(self) -> str:
        """Return component used to edit this object"""
        return "ak-source-scim-form"

    @property
    def icon_url(self) -> str:
        return static("authentik/sources/scim/light.svg")

    @property
    def serializer(self) -> BaseSerializer:
        from authentik.sources.scim.api.sources import SCIMSourceSerializer

        return SCIMSourceSerializer

    @property
    def property_mapping_type(self) -> type[PropertyMapping]:
        return SCIMSourcePropertyMapping

    def get_base_user_properties(self, data: dict[str, Any]) -> dict[str, Any | dict[str, Any]]:
        properties = {}

        def get_email(data: list[dict]) -> str:
            """Wrapper to get primary email or first email"""
            for email in data:
                if email.get("primary", False):
                    return email.get("value")
            if len(data) < 1:
                return ""
            return data[0].get("value")

        if "userName" in data:
            properties["username"] = data.get("userName")
        if "name" in data:
            properties["name"] = data.get("name", {}).get("formatted", data.get("displayName"))
        if "emails" in data:
            properties["email"] = get_email(data.get("emails"))
        if "active" in data:
            properties["is_active"] = data.get("active")

        return properties

    def get_base_group_properties(self, data: dict[str, Any]) -> dict[str, Any | dict[str, Any]]:
        properties = {}

        if "displayName" in data:
            properties["name"] = data.get("displayName")

        return properties

    def __str__(self) -> str:
        return f"SCIM Source {self.name}"

    class Meta:

        verbose_name = _("SCIM Source")
        verbose_name_plural = _("SCIM Sources")


class SCIMSourcePropertyMapping(PropertyMapping):
    """Map SCIM properties to User or Group object attributes"""

    expression_allowed_types = [dict]

    @property
    def component(self) -> str:
        return "ak-property-mapping-source-scim-form"

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.sources.scim.api.property_mappings import (
            SCIMSourcePropertyMappingSerializer,
        )

        return SCIMSourcePropertyMappingSerializer

    def get_test_examples(self, source: Source | None = None) -> list[PropertyMappingTestExample]:
        # Mirrors `SCIMObjectView.build_object_properties`: `data` is the SCIM resource as sent
        # by the client, `properties` is what `SCIMSource.get_base_*_properties` derives from it,
        # plus the `path` and `attributes` the `SourceMapper` adds
        user_path = "goauthentik.io/sources/scim"
        if source and source.slug:
            user_path = source.get_user_path()
        return [
            PropertyMappingTestExample(
                name=_("SCIM User"),
                object_type=User,
                context={
                    "data": {
                        "schemas": [SCIM_URN_USER, SCIM_URN_USER_ENTERPRISE],
                        "externalId": "00u1a2b3c4d5e6f7g8h9",
                        "userName": "jane.doe@example.com",
                        "name": {
                            "formatted": "Jane Doe",
                            "givenName": "Jane",
                            "familyName": "Doe",
                        },
                        "displayName": "Jane Doe",
                        "active": True,
                        "emails": [
                            {"value": "jane.doe@example.com", "type": "work", "primary": True}
                        ],
                        "phoneNumbers": [{"value": "+1 555 0100", "type": "work", "primary": True}],
                        "title": "Software Engineer",
                        SCIM_URN_USER_ENTERPRISE: {
                            "employeeNumber": "1042",
                            "department": "Engineering",
                            "manager": {"value": "b3f1c6a2-1c2d-4e5f-8a9b-0c1d2e3f4a5b"},
                        },
                    },
                    "properties": {
                        "username": "jane.doe@example.com",
                        "name": "Jane Doe",
                        "email": "jane.doe@example.com",
                        "is_active": True,
                        "path": user_path,
                        "attributes": {},
                    },
                },
            ),
            PropertyMappingTestExample(
                name=_("SCIM Group"),
                object_type=Group,
                context={
                    "data": {
                        "schemas": [SCIM_URN_GROUP],
                        "externalId": "00g9z8y7x6w5v4u3t2s1",
                        "displayName": "Engineering",
                        "members": [
                            {
                                "value": "b3f1c6a2-1c2d-4e5f-8a9b-0c1d2e3f4a5b",
                                "display": "jane.doe@example.com",
                            }
                        ],
                    },
                    "properties": {
                        "name": "Engineering",
                        "attributes": {},
                    },
                },
            ),
        ]

    class Meta:
        verbose_name = _("SCIM Source Property Mapping")
        verbose_name_plural = _("SCIM Source Property Mappings")


class SCIMSourceUser(InternallyManagedMixin, SerializerModel):
    """Mapping of a user and source to a SCIM user ID"""

    id = models.TextField(primary_key=True, default=uuid4)
    external_id = models.TextField()
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    source = models.ForeignKey(SCIMSource, on_delete=models.CASCADE)
    attributes = models.JSONField(default=dict)
    last_update = models.DateTimeField(auto_now=True)

    @property
    def serializer(self) -> BaseSerializer:
        from authentik.sources.scim.api.users import SCIMSourceUserSerializer

        return SCIMSourceUserSerializer

    class Meta:
        unique_together = (("external_id", "source"),)
        indexes = [
            models.Index(fields=["external_id"]),
        ]

    def __str__(self) -> str:
        return f"SCIM User {self.user_id} to {self.source_id}"


class SCIMSourceGroup(InternallyManagedMixin, SerializerModel):
    """Mapping of a group and source to a SCIM user ID"""

    id = models.TextField(primary_key=True, default=uuid4)
    external_id = models.TextField()
    group = models.ForeignKey(Group, on_delete=models.CASCADE)
    source = models.ForeignKey(SCIMSource, on_delete=models.CASCADE)
    attributes = models.JSONField(default=dict)
    last_update = models.DateTimeField(auto_now=True)

    @property
    def serializer(self) -> BaseSerializer:
        from authentik.sources.scim.api.groups import SCIMSourceGroupSerializer

        return SCIMSourceGroupSerializer

    class Meta:
        unique_together = (("external_id", "source"),)
        indexes = [
            models.Index(fields=["external_id"]),
        ]

    def __str__(self) -> str:
        return f"SCIM Group {self.group_id} to {self.source_id}"
