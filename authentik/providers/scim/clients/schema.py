"""Custom SCIM schemas"""

from enum import StrEnum
from typing import Any, Self

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from pydantic import (
    AnyUrl,
    BaseModel,
    ConfigDict,
    Field,
    ValidatorFunctionWrapHandler,
    field_validator,
    model_validator,
)
from pydantic import ValidationError as PydanticValidationError
from pydanticscim.group import Group as BaseGroup
from pydanticscim.group import GroupMember as BaseGroupMember
from pydanticscim.responses import PatchOperation as BasePatchOperation
from pydanticscim.responses import PatchRequest as BasePatchRequest
from pydanticscim.responses import SCIMError as BaseSCIMError
from pydanticscim.service_provider import Bulk as BaseBulk
from pydanticscim.service_provider import ChangePassword, Filter, Patch, Sort
from pydanticscim.service_provider import (
    ServiceProviderConfiguration as BaseServiceProviderConfiguration,
)
from pydanticscim.user import AddressKind, EmailKind
from pydanticscim.user import User as BaseUser

SCIM_USER_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:User"
SCIM_GROUP_SCHEMA = "urn:ietf:params:scim:schemas:core:2.0:Group"
SCIM_PATCH_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:PatchOp"


class _ForceIncludeSchema(BaseModel):
    """Make sure the `schemas` field is always marked as manually set so its included
    even if `exclude_unset` is used."""

    def model_post_init(self, context: Any) -> None:
        # Always serialize schemas, even with exclude_unset=True
        self.model_fields_set.add("schemas")
        super().model_post_init(context)


class Address(BaseModel):
    formatted: str | None = Field(
        None,
        description="The full mailing address, formatted for display "
        "or use with a mailing label.  This attribute MAY contain newlines.",
    )
    streetAddress: str | None = Field(
        None,
        description="The full street address component, which may "
        "include house number, street name, P.O. box, and multi-line "
        "extended street address information.  This attribute MAY contain newlines.",
    )
    locality: str | None = Field(None, description="The city or locality component.")
    region: str | None = Field(None, description="The state or region component.")
    postalCode: str | None = Field(None, description="The zip code or postal code component.")
    country: str | None = Field(None, description="The country name component.")
    type: AddressKind | None = Field(
        None,
        description="A label indicating the attribute's function, e.g., 'work' or 'home'.",
    )
    primary: bool | None = None


class Manager(BaseModel):
    value: str | None = Field(
        None,
        description="The id of the SCIM resource representingthe User's manager.  REQUIRED.",
    )
    ref: AnyUrl | None = Field(
        None,
        alias="$ref",
        description="The URI of the SCIM resource representing the User's manager.  REQUIRED.",
    )
    displayName: str | None = Field(
        None,
        description="The displayName of the User's manager. OPTIONAL and READ-ONLY.",
    )


class EnterpriseUser(BaseModel):
    employeeNumber: str | None = Field(
        None,
        description="Numeric or alphanumeric identifier assigned to a person, "
        "typically based on order of hire or association with an organization.",
    )
    costCenter: str | None = Field(None, description="Identifies the name of a cost center.")
    organization: str | None = Field(None, description="Identifies the name of an organization.")
    division: str | None = Field(None, description="Identifies the name of a division.")
    department: str | None = Field(
        None,
        description="Numeric or alphanumeric identifier assigned to a person,"
        " typically based on order of hire or association with an organization.",
    )
    manager: Manager | None = Field(
        None,
        description="The User's manager. A complex type that optionally allows "
        "service providers to represent organizational hierarchy by referencing"
        " the 'id' attribute of another User.",
    )


class Email(BaseModel):
    value: str | None = Field(
        None,
        description=(
            "Email addresses for the user.  The value SHOULD be canonicalized by the "
            "service provider, e.g., 'bjensen@example.com' instead of 'bjensen@EXAMPLE.COM'. "
            "Canonical type values of 'work', 'home', and 'other'."
        ),
    )
    display: str | None = Field(
        None,
        description="A human-readable name, primarily used for display purposes.  READ-ONLY.",
    )
    type: EmailKind | None = Field(
        None,
        description="A label indicating the attribute's function, e.g., 'work' or 'home'.",
    )
    primary: bool | None = Field(
        None,
        description=(
            "A Boolean value indicating the 'primary' or preferred attribute value for "
            "this attribute, e.g., the preferred mailing address or primary email address. "
            "The primary attribute value 'true' MUST appear no more than once."
        ),
    )

    @model_validator(mode="after")
    def validate_email_django(self) -> Self:
        """Check that the given email address validates according to django's validation rules.
        If we used pydantic's built in EmailStr, the rules would be slightly different."""
        try:
            validate_email(self.value)
        except ValidationError as exc:
            raise ValueError(exc) from exc
        return self


class User(_ForceIncludeSchema, BaseUser):
    """Modified User schema with added externalId field"""

    model_config = ConfigDict(serialize_by_alias=True, extra="allow")

    id: str | int | None = None
    schemas: list[str] = [SCIM_USER_SCHEMA]
    externalId: str | None = None
    meta: dict | None = None
    addresses: list[Address] | None = Field(
        None,
        description=(
            "A physical mailing address for this User. Canonical type "
            "values of 'work', 'home', and 'other'."
        ),
    )
    enterprise_user: EnterpriseUser | None = Field(
        default=None,
        alias="urn:ietf:params:scim:schemas:extension:enterprise:2.0:User",
        serialization_alias="urn:ietf:params:scim:schemas:extension:enterprise:2.0:User",
    )
    emails: list[Email] | None = Field(
        None,
        description=(
            "Email addresses for the user.  The value SHOULD be canonicalized by the "
            "service provider, e.g., 'bjensen@example.com' instead of 'bjensen@EXAMPLE.COM'. "
            "Canonical type values of 'work', 'home', and 'other'."
        ),
    )


class Group(_ForceIncludeSchema, BaseGroup):
    """Modified Group schema with added externalId field"""

    model_config = ConfigDict(extra="allow")

    id: str | int | None = None
    schemas: list[str] = [SCIM_GROUP_SCHEMA]
    externalId: str | None = None
    meta: dict | None = None
    members: list[GroupMember] | None = Field(None, description="A list of members of the Group.")


class GroupMember(BaseGroupMember):
    """Modified GroupMember that allows extra fields"""

    model_config = ConfigDict(extra="allow")


class Bulk(BaseBulk):
    # RFC 7643 Section 5 marks the bulk limits as REQUIRED, but a service provider
    # that answers `"bulk": {"supported": false}` and nothing else is common in
    # practice. Requiring the field made that response fail validation, which sent
    # `get_service_provider_config()` to its fallback and reported `patch` and `filter`
    # as unsupported regardless of what the provider actually advertised.
    #
    # 0 is the value the fallback itself uses, and `_patch_chunked` already reads any
    # value below 1 as "no limit declared".
    maxOperations: int = Field(default=0)


class Pagination(BaseModel):
    """Pagination options of a service provider, as defined by RFC 9865 Section 4"""

    # RFC 9865 marks `cursor` and `index` as REQUIRED; a missing value is read as
    # "not supported", so that a provider that only declares `"cursor": true` is paginated
    # with cursors.
    cursor: bool = Field(
        default=False, description="Specifies whether cursor-based pagination is supported."
    )
    index: bool = Field(
        default=False, description="Specifies whether index-based pagination is supported."
    )
    defaultPaginationMethod: str | None = Field(
        default=None,
        description="The pagination method used when the client doesn't specify one.",
    )
    defaultPageSize: int | None = Field(
        default=None, description="The number of results returned when no count is specified."
    )
    maxPageSize: int | None = Field(
        default=None, description="The maximum number of results returned in a page."
    )
    cursorTimeout: int | None = Field(
        default=None, description="The minimum number of seconds a cursor is valid for."
    )

    @property
    def prefers_cursor(self) -> bool:
        """Check if the service provider should be paginated with cursors: it defaults to
        cursor-based pagination, or it supports only that"""
        return self.defaultPaginationMethod == "cursor" or (self.cursor and not self.index)


class ServiceProviderConfiguration(BaseServiceProviderConfiguration):
    """ServiceProviderConfig with fallback"""

    _is_fallback: bool | None = False
    bulk: Bulk = Field(..., description="A complex type that specifies bulk configuration options.")
    pagination: Pagination | None = Field(
        default=None,
        description="A complex type that specifies pagination options, as defined by RFC 9865.",
    )

    @field_validator("pagination", mode="wrap")
    @classmethod
    def ignore_invalid_pagination(cls, value: Any, handler: ValidatorFunctionWrapHandler):
        """An invalid `pagination` object is ignored, so it doesn't send the whole configuration
        to the fallback, which reports `patch` and `filter` as unsupported"""
        try:
            return handler(value)
        except PydanticValidationError:
            return None

    @property
    def is_fallback(self) -> bool:
        """Check if this service provider config was retrieved from the API endpoint
        or a fallback was used"""
        return self._is_fallback

    @staticmethod
    def default() -> ServiceProviderConfiguration:
        """Get default configuration, which doesn't support any optional features as fallback"""
        config = ServiceProviderConfiguration(
            patch=Patch(supported=False),
            bulk=Bulk(supported=False, maxOperations=0),
            filter=Filter(supported=False),
            changePassword=ChangePassword(supported=False),
            sort=Sort(supported=False),
            authenticationSchemes=[],
        )
        # Private attributes cannot be set through the constructor
        config._is_fallback = True
        return config


class PatchOp(StrEnum):
    replace = "replace"
    remove = "remove"
    add = "add"

    @classmethod
    def _missing_(cls, value):
        value = value.lower()
        for member in cls:
            if member.lower() == value:
                return member
        return None


class PatchRequest(_ForceIncludeSchema, BasePatchRequest):
    """PatchRequest which correctly sets schemas"""

    schemas: tuple[str] = (SCIM_PATCH_SCHEMA,)
    Operations: list[PatchOperation]


class PatchOperation(BasePatchOperation):
    """PatchOperation with optional path"""

    op: PatchOp
    path: str | None = None


class SCIMError(BaseSCIMError):
    """SCIM error with optional status code"""

    status: int | None
