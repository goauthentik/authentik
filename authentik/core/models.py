"""authentik core models"""

import re
import traceback
from collections.abc import Callable
from copy import deepcopy
from datetime import datetime, timedelta
from enum import StrEnum
from hashlib import sha256
from typing import TYPE_CHECKING, Any, Self  # noqa: TID251
from uuid import uuid4

import pgtrigger
from asgiref.sync import sync_to_async
from deepmerge import always_merger
from django.contrib.auth.hashers import UNUSABLE_PASSWORD_PREFIX
from django.contrib.auth.models import AbstractUser, Permission
from django.contrib.auth.models import UserManager as DjangoUserManager
from django.contrib.contenttypes.models import ContentType
from django.contrib.sessions.base_session import AbstractBaseSession
from django.core.validators import validate_slug
from django.db import models
from django.db.models import Prefetch, Q, QuerySet, options
from django.db.models.functions import Upper
from django.http import HttpRequest
from django.utils.encoding import iri_to_uri
from django.utils.functional import cached_property
from django.utils.timezone import now
from django.utils.translation import gettext_lazy as _
from guardian.conf import settings
from guardian.models import RoleModelPermission, RoleObjectPermission
from model_utils.managers import InheritanceManager
from psqlextra.expressions import ExcludedCol
from psqlextra.indexes import UniqueIndex
from psqlextra.models import PostgresMaterializedViewModel
from psqlextra.query import ConflictAction
from psqlextra.util import postgres_manager
from rest_framework.exceptions import ValidationError
from rest_framework.fields import BooleanField, CharField, IntegerField, ListField
from rest_framework.serializers import Serializer
from structlog.stdlib import get_logger
lazy from django.db.models.fields.related_descriptors import ReverseOneToOneDescriptor

from authentik.admin.files.backends.static import static_url_name
from authentik.admin.files.fields import FileField
from authentik.admin.files.manager import get_file_manager
from authentik.admin.files.usage import FileUsage
from authentik.admin.models import DEFAULT_TOKEN_DURATION, DEFAULT_TOKEN_LENGTH
from authentik.admin.utils import get_system_settings
from authentik.blueprints.models import ManagedModel
from authentik.core.expression.exceptions import PropertyMappingExpressionException
from authentik.core.types import UILoginButton, UserSettingSerializer
from authentik.lib.avatars import get_avatar
from authentik.lib.expression.exceptions import ControlFlowException
from authentik.lib.generators import generate_id
from authentik.lib.merge import MERGE_LIST_UNIQUE
from authentik.lib.models import (
    CreatedUpdatedModel,
    DomainlessFormattedURLValidator,
    ExpiringModel,
    SerializerModel,
    SimpleThroughModel,
)
from authentik.lib.utils.inheritance import get_deepest_child
from authentik.lib.utils.time import timedelta_from_string
from authentik.policies.models import (
    PolicyBinding,
    PolicyBindingModel,
    RequestableChildModel,
    RequestableModel,
)
from authentik.rbac.models import Role
from authentik.root.install_id import get_install_id
lazy from authentik.core import user_switching
lazy from authentik.core.api.application_entitlements import ApplicationEntitlementSerializer
lazy from authentik.core.api.applications import ApplicationSerializer
lazy from authentik.core.api.authenticated_sessions import AuthenticatedSessionSerializer
lazy from authentik.core.api.groups import GroupSerializer
lazy from authentik.core.api.object_attributes import ObjectAttributeSerializer
lazy from authentik.core.api.tokens import TokenSerializer
lazy from authentik.core.api.users import UserSerializer
lazy from authentik.core.expression.evaluator import PropertyMappingEvaluator
lazy from authentik.core.sessions import SessionStore
lazy from authentik.enterprise.agents.models import AgentUserQuerySet
lazy from authentik.events.models import Event, EventAction
lazy from authentik.flows.models import Flow
lazy from authentik.stages.password.models import PasswordDevice

LOGGER = get_logger()
USERNAME_MAX_LENGTH = 150
USER_ACTIVITY_INTERVAL = timedelta(minutes=5)
USER_PATH_SYSTEM_PREFIX = "goauthentik.io"
_USER_ATTR_PREFIX = f"{USER_PATH_SYSTEM_PREFIX}/user"
USER_ATTRIBUTE_DEBUG = f"{_USER_ATTR_PREFIX}/debug"
USER_ATTRIBUTE_GENERATED = f"{_USER_ATTR_PREFIX}/generated"
USER_ATTRIBUTE_EXPIRES = f"{_USER_ATTR_PREFIX}/expires"
USER_ATTRIBUTE_DELETE_ON_LOGOUT = f"{_USER_ATTR_PREFIX}/delete-on-logout"
USER_ATTRIBUTE_SOURCES = f"{_USER_ATTR_PREFIX}/sources"
USER_ATTRIBUTE_TOKEN_EXPIRING = f"{_USER_ATTR_PREFIX}/token-expires"  # nosec
USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME = f"{_USER_ATTR_PREFIX}/token-maximum-lifetime"  # nosec
USER_ATTRIBUTE_CHANGE_USERNAME = f"{_USER_ATTR_PREFIX}/can-change-username"
USER_ATTRIBUTE_CHANGE_NAME = f"{_USER_ATTR_PREFIX}/can-change-name"
USER_ATTRIBUTE_CHANGE_EMAIL = f"{_USER_ATTR_PREFIX}/can-change-email"
USER_PATH_SERVICE_ACCOUNT = f"{USER_PATH_SYSTEM_PREFIX}/service-accounts"

options.DEFAULT_NAMES = options.DEFAULT_NAMES + (
    # used_by API that allows models to specify if they shadow an object
    # for example the proxy provider which is built on top of an oauth provider
    "authentik_used_by_shadows",
)

GROUP_RECURSION_LIMIT = 20

MANAGED_ROLE_PREFIX_USER = "ak-managed-role--user"
MANAGED_ROLE_PREFIX_GROUP = "ak-managed-role--group"


def managed_role_name(user_or_group: models.Model):
    if isinstance(user_or_group, User):
        return f"{MANAGED_ROLE_PREFIX_USER}-{user_or_group.pk}"
    if isinstance(user_or_group, Group):
        return f"{MANAGED_ROLE_PREFIX_GROUP}-{user_or_group.pk}"
    raise TypeError("Managed roles are only available for User or Group.")


def default_token_duration() -> datetime:
    """Default duration a Token is valid"""
    settings = get_system_settings()
    token_duration = (
        settings.default_token_duration
        if hasattr(settings, "default_token_duration")
        else DEFAULT_TOKEN_DURATION
    )
    return now() + timedelta_from_string(token_duration)


def default_token_key() -> str:
    """Default token key"""
    settings = get_system_settings()
    token_length = (
        settings.default_token_length
        if hasattr(settings, "default_token_length")
        else DEFAULT_TOKEN_LENGTH
    )
    # We use generate_id since the chars in the key should be easy
    # to use in Emails (for verification) and URLs (for recovery)
    return generate_id(token_length)


def max_token_expiry(owner: User, request: HttpRequest | None = None) -> datetime:
    """Latest expiry allowed for a token owned by `owner`.

    Resolves the `goauthentik.io/user/token-maximum-lifetime` attribute through the
    owner's group and brand attributes, falling back to the system default token
    duration when the attribute is unset or invalid.
    """
    lifetime = owner.group_attributes(request).get(USER_ATTRIBUTE_TOKEN_MAXIMUM_LIFETIME)
    if lifetime is not None:
        try:
            return now() + timedelta_from_string(lifetime)
        except ValueError:
            pass
    return default_token_duration()


class UserTypes(models.TextChoices):
    """User types, both for grouping, licensing and permissions in the case
    of the internal_service_account"""

    INTERNAL = "internal"
    EXTERNAL = "external"

    # User-created service accounts
    SERVICE_ACCOUNT = "service_account"

    # Special user type for internally managed and created service
    # accounts, such as outpost users
    INTERNAL_SERVICE_ACCOUNT = "internal_service_account"


SERVICE_ACCOUNT_TYPES = (UserTypes.SERVICE_ACCOUNT, UserTypes.INTERNAL_SERVICE_ACCOUNT)


class AttributesMixin(models.Model):
    """Adds an attributes property to a model"""

    attributes = models.JSONField(default=dict, blank=True)

    class Meta:
        abstract = True

    def update_attributes(self, properties: dict[str, Any]):
        """Update fields and attributes, but correctly by merging dicts"""
        needs_update = False
        for key, value in properties.items():
            if key == "attributes":
                continue
            if getattr(self, key, None) != value:
                setattr(self, key, value)
                needs_update = True
        final_attributes = {}
        MERGE_LIST_UNIQUE.merge(final_attributes, self.attributes)
        MERGE_LIST_UNIQUE.merge(final_attributes, properties.get("attributes", {}))
        if self.attributes != final_attributes:
            self.attributes = final_attributes
            needs_update = True
        if needs_update:
            self.save()

    @classmethod
    def update_or_create_attributes(
        cls, query: dict[str, Any], properties: dict[str, Any]
    ) -> tuple[Self, bool]:
        """Same as django's update_or_create but correctly updates attributes by merging dicts"""
        instance = cls.objects.filter(**query).first()
        if not instance:
            return cls.objects.create(**properties), True
        instance.update_attributes(properties)
        return instance, False


class GroupQuerySet(QuerySet):
    def with_descendants(self):
        pks = self.values_list("pk", flat=True)
        return Group.objects.filter(Q(pk__in=pks) | Q(ancestor_nodes__ancestor__in=pks)).distinct()

    def with_ancestors(self):
        pks = self.values_list("pk", flat=True)
        return Group.objects.filter(
            Q(pk__in=pks) | Q(descendant_nodes__descendant__in=pks)
        ).distinct()


class Group(SerializerModel, AttributesMixin):
    """Group model which supports a hierarchy and has attributes"""

    group_uuid = models.UUIDField(primary_key=True, editable=False, default=uuid4)

    name = models.TextField(verbose_name=_("name"), unique=True)
    is_superuser = models.BooleanField(
        default=False, help_text=_("Users added to this group will be superusers.")
    )

    roles = models.ManyToManyField(
        "authentik_rbac.Role", related_name="groups", blank=True, through="GroupRole"
    )

    parents = models.ManyToManyField(
        "Group",
        blank=True,
        symmetrical=False,
        through="GroupParentageNode",
        related_name="children",
    )

    objects = GroupQuerySet.as_manager()

    class Meta:
        indexes = (
            models.Index(fields=["name"]),
            models.Index(fields=["is_superuser"]),
        )
        verbose_name = _("Group")
        verbose_name_plural = _("Groups")
        permissions = [
            ("add_user_to_group", _("Add user to group")),
            ("remove_user_from_group", _("Remove user from group")),
            ("enable_group_superuser", _("Enable superuser status")),
            ("disable_group_superuser", _("Disable superuser status")),
        ]

    def __str__(self):
        return f"Group {self.name}"

    @property
    def serializer(self) -> type[Serializer]:
        return GroupSerializer

    @property
    def num_pk(self) -> int:
        """Get a numerical, int32 ID for the group"""
        # int max is 2147483647 (10 digits) so 9 is the max usable
        # in the LDAP Outpost we use the last 5 chars so match here
        return int(str(self.pk.int)[:5])

    def is_member(self, user: User) -> bool:
        """Recursively check if `user` is member of us, or any parent."""
        return user.all_groups().filter(group_uuid=self.group_uuid).exists()

    def all_roles(self) -> QuerySet[Role]:
        """Get all roles of this group and all of its ancestors."""
        return Role.objects.filter(
            groups__in=Group.objects.filter(pk=self.pk).with_ancestors()
        ).distinct()

    def get_managed_role(self, create=False):
        if create:
            name = managed_role_name(self)
            role, created = Role.objects.get_or_create(name=name, managed=name)
            if created:
                role.groups.add(self)
            return role
        else:
            return Role.objects.filter(name=managed_role_name(self)).first()

    def assign_perms_to_managed_role(
        self,
        perms: str | list[str] | Permission | list[Permission],
        obj: models.Model | None = None,
    ):
        if not perms:
            return
        role = self.get_managed_role(create=True)
        role.assign_perms(perms, obj)


class GroupParentageNode(models.Model):
    uuid = models.UUIDField(primary_key=True, editable=False, default=uuid4)

    child = models.ForeignKey(Group, related_name="parent_nodes", on_delete=models.CASCADE)
    parent = models.ForeignKey(Group, related_name="child_nodes", on_delete=models.CASCADE)

    class Meta:
        verbose_name = _("Group Parentage Node")
        verbose_name_plural = _("Group Parentage Nodes")

        db_table = "authentik_core_groupparentage"

        triggers = [
            pgtrigger.Trigger(
                name="refresh_groupancestry",
                operation=pgtrigger.Insert | pgtrigger.Update | pgtrigger.Delete,
                when=pgtrigger.After,
                func="""
                    REFRESH MATERIALIZED VIEW CONCURRENTLY authentik_core_groupancestry;
                    RETURN NULL;
                """,
            ),
        ]

    def __str__(self) -> str:
        return f"Group Parentage Node from #{self.child_id} to {self.parent_id}"


class GroupAncestryNode(PostgresMaterializedViewModel):
    descendant = models.ForeignKey(
        Group, related_name="ancestor_nodes", on_delete=models.DO_NOTHING
    )
    ancestor = models.ForeignKey(
        Group, related_name="descendant_nodes", on_delete=models.DO_NOTHING
    )

    class Meta:
        # This is a transitive closure of authentik_core_groupparentage
        # See https://en.wikipedia.org/wiki/Transitive_closure#In_graph_theory
        db_table = "authentik_core_groupancestry"
        indexes = [
            models.Index(fields=["descendant"]),
            models.Index(fields=["ancestor"]),
            UniqueIndex(fields=["id"]),
        ]

    class ViewMeta:
        query = """
            WITH RECURSIVE accumulator AS (
                SELECT
                child_id::text || '-' || parent_id::text as id,
                child_id AS descendant_id,
                parent_id AS ancestor_id
                FROM authentik_core_groupparentage

                UNION

                SELECT
                accumulator.descendant_id::text || '-' || current.parent_id::text as id,
                accumulator.descendant_id,
                current.parent_id AS ancestor_id
                FROM accumulator
                JOIN authentik_core_groupparentage current
                ON accumulator.ancestor_id = current.child_id
            )
            SELECT * FROM accumulator
        """

    def __str__(self) -> str:
        return f"Group Ancestry Node from {self.descendant_id} to {self.ancestor_id}"


class UserQuerySet(models.QuerySet):
    """User queryset"""

    def exclude_anonymous(self):
        """Exclude anonymous user"""
        return self.exclude(**{User.USERNAME_FIELD: settings.ANONYMOUS_USER_NAME})

    def filter_agents(self) -> Self:
        """Include only agent users."""
        return AgentUserQuerySet.filter_agents(self)

    def exclude_agents(self) -> Self:
        """Exclude agent users."""
        return AgentUserQuerySet.exclude_agents(self)


class UserManager(DjangoUserManager.from_queryset(UserQuerySet)):
    """User manager that doesn't assign is_superuser and is_staff"""

    def create_user(self, username, email=None, password=None, **extra_fields):
        """User manager that doesn't assign is_superuser and is_staff"""
        user = self.create(username=username, email=self.normalize_email(email), **extra_fields)
        if password is not None:
            PasswordDevice.set_password(user, password, signal=False)
        return user

    def exclude_anonymous(self) -> QuerySet:
        """Exclude anonymous user"""
        return self.get_queryset().exclude_anonymous()


class User(SerializerModel, AttributesMixin, AbstractUser):
    """authentik User model, based on django's contrib auth user model."""

    # Overwriting PermissionsMixin: permissions are handled by roles.
    # (This knowingly violates the Liskov substitution principle. It is better to fail loudly.)
    user_permissions = None

    # `ReverseOneToOneDescriptor` is only generic in django-types, so this annotation can't be
    # evaluated at runtime.
    if TYPE_CHECKING:
        # Reverse side of `PasswordDevice.user`, raises `RelatedObjectDoesNotExist` when unset
        password_device: ReverseOneToOneDescriptor[PasswordDevice]

    uuid = models.UUIDField(default=uuid4, editable=False, unique=True)
    name = models.TextField(help_text=_("User's display name."))
    path = models.TextField(default="users")
    type = models.TextField(choices=UserTypes.choices, default=UserTypes.INTERNAL)

    sources = models.ManyToManyField("Source", through="UserSourceConnection")
    groups = models.ManyToManyField("Group", related_name="users", through="UserGroup")
    roles = models.ManyToManyField(
        "authentik_rbac.Role", related_name="users", blank=True, through="UserRole"
    )

    last_updated = models.DateTimeField(auto_now=True)

    objects = UserManager()

    class Meta:
        verbose_name = _("User")
        verbose_name_plural = _("Users")
        permissions = [
            ("reset_user_password", _("Reset Password")),
            ("impersonate", _("Can impersonate other users")),
            ("preview_user", _("Can preview user data sent to providers")),
            ("view_user_applications", _("View applications the user has access to")),
        ]
        indexes = [
            models.Index(fields=["last_login"]),
            models.Index(fields=["uuid"]),
            models.Index(fields=["path"]),
            models.Index(fields=["type"]),
            models.Index(fields=["date_joined"]),
            models.Index(fields=["last_updated"]),
            models.Index(fields=["username", "is_active", "type"]),
            models.Index(Upper("email"), name="%(app_label)s_%(class)s_email_idx"),
        ]

    def __str__(self):
        return self.username

    @staticmethod
    def default_path() -> str:
        """Get the default user path"""
        return User._meta.get_field("path").default

    def all_groups(self) -> QuerySet[Group]:
        """Recursively get all groups this user is a member of."""
        return self.groups.all().with_ancestors()

    def all_roles(self) -> QuerySet[Role]:
        """Get all roles of this user and all of its groups (recursively)."""
        return Role.objects.filter(Q(users=self) | Q(groups__in=self.all_groups())).distinct()

    def get_managed_role(self, create=False):
        if create:
            name = managed_role_name(self)
            role, created = Role.objects.get_or_create(name=name, managed=name)
            if created:
                role.users.add(self)
            return role
        else:
            return Role.objects.filter(name=managed_role_name(self)).first()

    def get_all_model_perms_on_managed_role(self) -> QuerySet[RoleModelPermission]:
        role = self.get_managed_role()
        if not role:
            return RoleModelPermission.objects.none()
        return RoleModelPermission.objects.filter(role=role)

    def get_all_obj_perms_on_managed_role(self) -> QuerySet[RoleObjectPermission]:
        role = self.get_managed_role()
        if not role:
            return RoleObjectPermission.objects.none()
        return RoleObjectPermission.objects.filter(role=role)

    def assign_perms_to_managed_role(
        self,
        perms: str | list[str] | Permission | list[Permission],
        obj: models.Model | None = None,
    ):
        if not perms:
            return
        role = self.get_managed_role(create=True)
        role.assign_perms(perms, obj)

    def remove_perms_from_managed_role(
        self,
        perms: str | list[str] | Permission | list[Permission],
        obj: models.Model | None = None,
    ):
        role = self.get_managed_role()
        if not role:
            return None
        role.remove_perms(perms, obj)

    def remove_all_perms_from_managed_role(self):
        role = self.get_managed_role()
        if not role:
            return None
        RoleModelPermission.objects.filter(role=role).delete()
        RoleObjectPermission.objects.filter(role=role).delete()

    def group_attributes(self, request: HttpRequest | None = None) -> dict[str, Any]:
        """Get a dictionary containing the attributes from all groups the user belongs to,
        including the users attributes"""
        final_attributes = {}
        if request and hasattr(request, "brand"):
            always_merger.merge(final_attributes, deepcopy(request.brand.attributes))
        for group in self.all_groups().order_by("name"):
            always_merger.merge(final_attributes, deepcopy(group.attributes))
        always_merger.merge(final_attributes, self.attributes)
        return final_attributes

    def app_entitlements(self, app: Application | None) -> QuerySet[ApplicationEntitlement]:
        """Get all entitlements this user has for `app`."""
        if not app:
            return ApplicationEntitlement.objects.none()
        return self.all_app_entitlements().filter(app=app)

    def all_app_entitlements(self) -> QuerySet[ApplicationEntitlement]:
        """Get all entitlements this user is assigned, regardless of access to the application."""
        all_groups = self.all_groups()
        return (
            ApplicationEntitlement.objects.filter(
                Q(
                    Q(bindings__user=self) | Q(bindings__group__in=all_groups),
                    bindings__negate=False,
                )
                | Q(
                    Q(~Q(bindings__user=self), bindings__user__isnull=False)
                    | Q(~Q(bindings__group__in=all_groups), bindings__group__isnull=False),
                    bindings__negate=True,
                ),
                bindings__enabled=True,
            )
            .distinct()
            .order_by("name")
        )

    def app_entitlements_attributes(self, app: Application | None) -> dict:
        """Get a dictionary containing all merged attributes from app entitlements for `app`."""
        final_attributes = {}
        for attrs in self.app_entitlements(app).values_list("attributes", flat=True):
            always_merger.merge(final_attributes, attrs)
        return final_attributes

    @property
    def serializer(self) -> type[Serializer]:
        return UserSerializer

    @cached_property
    def is_superuser(self) -> bool:
        """Get supseruser status based on membership in a group with superuser status"""
        return self.all_groups().filter(is_superuser=True).exists()

    @property
    def is_staff(self) -> bool:
        """superuser == staff user"""
        return self.is_superuser  # type: ignore

    # TODO: remove this after 2026.
    @property
    def ak_groups(self):
        """This is a proxy for a renamed, deprecated field."""
        deprecation = "authentik.core.models.User.ak_groups"
        replacement = "authentik.core.models.User.groups"
        message_logger = (
            f"{deprecation} is deprecated and will be removed in a future version of "
            f"authentik. Please use {replacement} instead."
        )
        message_event = (
            f"{message_logger} This event will not be repeated until it expires (by "
            "default: in 30 days). See authentik logs for every will invocation of this "
            "deprecation."
        )
        stacktrace = traceback.format_stack()
        # The last line is this function, the next-to-last line is its caller
        cause = stacktrace[-2] if len(stacktrace) > 1 else "Unknown, see stacktrace in logs"
        if search := re.search(r'"(.*?)"', cause):
            cause = f"Property mapping or Expression policy named {search.group(1)}"

        LOGGER.warning(
            "deprecation used",
            message=message_logger,
            deprecation=deprecation,
            replacement=replacement,
            cause=cause,
            stacktrace=stacktrace,
        )
        Event.log_deprecation(
            deprecation, message=message_event, cause=cause, replacement=replacement
        )
        return self.groups

    # Passwords are written through authentik.stages.password.models.PasswordDevice.
    # These read-only properties keep `user.password` and `user.password_change_date`
    # working in expressions, Django's session hash and the user API.
    @property
    def password(self) -> str:
        device = getattr(self, "password_device", None)
        return device.password if device else UNUSABLE_PASSWORD_PREFIX

    @property
    def password_change_date(self) -> datetime:
        device = getattr(self, "password_device", None)
        return device.password_change_date if device else self.date_joined

    def check_password(self, raw_password: str) -> bool:
        # Django's version writes `password` when it upgrades an outdated hash.
        device = getattr(self, "password_device", None)
        return device.check_password(raw_password) if device else False

    async def acheck_password(self, raw_password: str) -> bool:
        return await sync_to_async(self.check_password)(raw_password)

    # Django's password writes would assign the read-only `password`; fail loudly instead.
    def set_password(self, raw_password):
        raise NotImplementedError("Use PasswordDevice.set_password()")

    def set_unusable_password(self):
        raise NotImplementedError("Use PasswordDevice.set_unusable_password()")

    @property
    def uid(self) -> str:
        """Generate a globally unique UID, based on the user ID and the hashed secret key"""
        return sha256(f"{self.id}-{get_install_id()}".encode("ascii")).hexdigest()

    def locale(self, request: HttpRequest | None = None) -> str:
        """Get the locale the user has configured"""
        try:
            locale = self.attributes.get("settings", {}).get("locale", "")
            if locale:
                return locale
        except Exception as exc:  # noqa
            LOGGER.warning("Failed to get default locale", exc=exc)
        if request and hasattr(request, "LANGUAGE_CODE"):
            return request.LANGUAGE_CODE
        return ""

    @property
    def avatar(self) -> str:
        """Get avatar, depending on authentik.avatar setting"""
        return get_avatar(self)


def get_init_anonymous_user(user_model: type[User]) -> User:
    """Build guardian's anonymous user, which has no password device and so no password.

    guardian's default calls `set_unusable_password()`, which needs a writable `password`."""
    return user_model(username=settings.ANONYMOUS_USER_NAME)


class Provider(SerializerModel):
    """Application-independent Provider instance. For example SAML2 Remote, OAuth2 Application"""

    name = models.TextField(unique=True)

    authentication_flow: models.ForeignKey[Flow | None] = models.ForeignKey(
        "authentik_flows.Flow",
        null=True,
        on_delete=models.SET_NULL,
        help_text=_(
            "Flow used for authentication when the associated application is accessed by an "
            "un-authenticated user."
        ),
        related_name="provider_authentication",
    )
    authorization_flow: models.ForeignKey[Flow | None] = models.ForeignKey(
        "authentik_flows.Flow",
        # Set to cascade even though null is allowed, since most providers
        # still require an authorization flow set
        on_delete=models.CASCADE,
        null=True,
        help_text=_("Flow used when authorizing this provider."),
        related_name="provider_authorization",
    )
    invalidation_flow: models.ForeignKey[Flow | None] = models.ForeignKey(
        "authentik_flows.Flow",
        on_delete=models.SET_DEFAULT,
        default=None,
        null=True,
        help_text=_("Flow used ending the session from a provider."),
        related_name="provider_invalidation",
    )

    property_mappings = models.ManyToManyField(
        "PropertyMapping", default=None, blank=True, through="ProviderPropertyMapping"
    )

    backchannel_application: models.ForeignKey[Application | None] = models.ForeignKey(
        "Application",
        default=None,
        null=True,
        on_delete=models.CASCADE,
        help_text=_(
            "Accessed from applications; optional backchannel providers for protocols "
            "like LDAP and SCIM."
        ),
        related_name="backchannel_providers",
    )

    is_backchannel = models.BooleanField(default=False)

    objects = InheritanceManager()

    # `ReverseOneToOneDescriptor` is only generic in django-types, so this annotation can't be
    # evaluated at runtime.
    if TYPE_CHECKING:
        # Reverse side of `Application.provider`, raises `RelatedObjectDoesNotExist` when unset
        application: ReverseOneToOneDescriptor[Application]

    @property
    def launch_url(self) -> str | None:
        """URL to this provider and initiate authorization for the user.
        Can return None for providers that are not URL-based"""
        return None

    @property
    def icon_url(self) -> str | None:
        return None

    @property
    def component(self) -> str:
        """Return component used to edit this object"""
        raise NotImplementedError

    @property
    def serializer(self) -> type[Serializer]:
        """Get serializer for this model"""
        raise NotImplementedError

    def __str__(self):
        return str(self.name)


class BackchannelProvider(Provider):
    """Base class for providers that augment other providers, for example LDAP and SCIM.
    Multiple of these providers can be configured per application, they may not use the application
    slug in URLs as an application may have multiple instances of the same
    type of Backchannel provider

    They can use the application's policies and metadata"""

    @property
    def component(self) -> str:
        raise NotImplementedError

    @property
    def serializer(self) -> type[Serializer]:
        raise NotImplementedError

    class Meta:
        abstract = True


class ApplicationQuerySet(QuerySet):
    def with_provider(self) -> QuerySet[Application]:
        """Load each application's provider as its concrete subclass, so get_provider() needs
        no query.

        The providers come from a second query rather than a join: selecting every provider
        subclass, and the applications related to each, through the application query made a
        statement of about 70 joins that Postgres took over 100ms to plan.

        The provider is prefetched before any other lookup, so lookups through it such as
        `provider__property_mappings` work on the concrete providers whether they were added
        before or after, and calling this again adds nothing."""
        provider = Prefetch("provider", queryset=Provider.objects.select_subclasses())
        # Prefetches are equal when they prefetch to the same attribute
        lookups = [lookup for lookup in self._prefetch_related_lookups if lookup != provider]
        return self.prefetch_related(None).prefetch_related(provider, *lookups)


class Application(RequestableModel, SerializerModel, PolicyBindingModel):
    """Every Application which uses authentik for authentication/identification/authorization
    needs an Application record. Other authentication types can subclass this Model to
    add custom fields and other properties"""

    name = models.TextField(help_text=_("Application's display Name."))
    slug = models.TextField(
        validators=[validate_slug],
        help_text=_("Internal application name, used in URLs."),
        unique=True,
    )
    group = models.TextField(blank=True, default="")

    provider: models.OneToOneField[Provider | None] = models.OneToOneField(
        "Provider", null=True, blank=True, default=None, on_delete=models.SET_DEFAULT
    )

    meta_launch_url = models.TextField(
        default="", blank=True, validators=[DomainlessFormattedURLValidator()]
    )

    open_in_new_tab = models.BooleanField(
        default=False, help_text=_("Open launch URL in a new browser tab or window.")
    )

    meta_icon = FileField(default="", blank=True)
    meta_description = models.TextField(default="", blank=True)
    meta_publisher = models.TextField(default="", blank=True)
    meta_hide = models.BooleanField(
        default=False, help_text=_("Hide this application from the user's My applications page.")
    )

    objects = ApplicationQuerySet.as_manager()

    # Reserved slugs that would clash with OAuth2 provider endpoints
    reserved_slugs = ["authorize", "token", "device", "userinfo", "introspect", "revoke"]

    @property
    def serializer(self) -> type[Serializer]:
        return ApplicationSerializer

    @property
    def get_meta_icon(self) -> str | None:
        """Get the URL to the App Icon image"""
        if not self.meta_icon:
            return None

        return get_file_manager(FileUsage.MEDIA).file_url(self.meta_icon)

    @property
    def get_meta_icon_themed_urls(self) -> dict[str, str] | None:
        """Get themed URLs for meta_icon if it contains %(theme)s or is a built-in source icon"""
        if not self.meta_icon:
            return None

        return get_file_manager(FileUsage.MEDIA).themed_urls(self.meta_icon)

    def get_launch_url(
        self, user: User | None = None, user_data: Callable[[], dict] | None = None
    ) -> str | None:
        """Get launch URL if set, otherwise attempt to get launch URL based on provider.

        Args:
            user: User whose data fills the URL's `%(name)s` placeholders
            user_data: Returns `user` serialized, for a caller that formats many URLs for the
                same user. Called only for a URL with placeholders.
        """
        url = None
        if self.meta_launch_url:
            url = self.meta_launch_url
        elif provider := self.get_provider():
            url = provider.launch_url
        # Serializing the user queries their groups, roles and avatar, so it happens only for a
        # URL with placeholders
        if not user or not url or "%(" not in url:
            return url
        # Escape every `%` that is neither a placeholder nor `%%`, such as percent-encoding, so
        # it is kept as is instead of being filled with the whole user
        template = re.sub(r"(%%|%\()|%", lambda match: match.group(1) or "%%", url)
        try:
            data = user_data() if user_data else UserSerializer(instance=user).data
            launch_url = template % data
        except Exception as exc:  # noqa
            LOGGER.warning("Failed to format launch url", exc=exc)
            return url
        if url.startswith("/"):
            launch_url = iri_to_uri(launch_url)
            # Substitutions must preserve the root-relative URL accepted by the validator.
            if not DomainlessFormattedURLValidator.relative_re.match(launch_url):
                return None
        return launch_url

    def get_provider(self) -> Provider | None:
        """Get casted provider instance. Needs Application queryset with_provider"""
        if hasattr(self, "_cached_provider"):
            return self._cached_provider
        if not self.provider:
            self._cached_provider = None
            return None
        self._cached_provider = get_deepest_child(self.provider)
        return self._cached_provider

    def backchannel_provider_for[T: Provider](self, provider_type: type[T], **kwargs) -> T | None:
        """Get Backchannel provider for a specific type"""
        provider: BackchannelProvider | None = self.backchannel_providers.filter(
            **{f"{provider_type._meta.model_name}__isnull": False},
            **kwargs,
        ).first()
        return getattr(provider, provider_type._meta.model_name) if provider else None

    def __str__(self):
        return str(self.name)

    def requestable_child_model_types(self):
        return [ApplicationEntitlement]

    class Meta:
        verbose_name = _("Application")
        verbose_name_plural = _("Applications")


class ApplicationEntitlement(
    RequestableChildModel, AttributesMixin, SerializerModel, PolicyBindingModel
):
    """Application-scoped entitlement to control authorization in an application"""

    name = models.TextField()

    app = models.ForeignKey(Application, on_delete=models.CASCADE)

    class Meta:
        verbose_name = _("Application Entitlement")
        verbose_name_plural = _("Application Entitlements")
        unique_together = (("app", "name"),)

    def __str__(self):
        return f"Application Entitlement {self.name} for app {self.app_id}"

    @property
    def requestable_parent(self) -> Application:
        return self.app

    @property
    def requestable_label(self):
        return self.name

    @property
    def serializer(self) -> type[Serializer]:
        return ApplicationEntitlementSerializer

    def supported_policy_binding_targets(self):
        return ["group", "user"]


class SourceUserMatchingModes(models.TextChoices):
    """Different modes a source can handle new/returning users"""

    IDENTIFIER = "identifier", _("Use the source-specific identifier")
    EMAIL_LINK = (
        "email_link",
        _(
            "Link to a user with identical email address. Can have security implications "
            "when a source doesn't validate email addresses."
        ),
    )
    EMAIL_DENY = (
        "email_deny",
        _(
            "Use the user's email address, but deny enrollment when the email address already "
            "exists."
        ),
    )
    USERNAME_LINK = (
        "username_link",
        _(
            "Link to a user with identical username. Can have security implications "
            "when a username is used with another source."
        ),
    )
    USERNAME_DENY = (
        "username_deny",
        _("Use the user's username, but deny enrollment when the username already exists."),
    )


class SourceGroupMatchingModes(models.TextChoices):
    """Different modes a source can handle new/returning groups"""

    IDENTIFIER = "identifier", _("Use the source-specific identifier")
    NAME_LINK = (
        "name_link",
        _(
            "Link to a group with identical name. Can have security implications "
            "when a group name is used with another source."
        ),
    )
    NAME_DENY = (
        "name_deny",
        _("Use the group name, but deny enrollment when the name already exists."),
    )


class Source(ManagedModel, SerializerModel, PolicyBindingModel):
    """Base Authentication source, i.e. an OAuth Provider, SAML Remote or LDAP Server"""

    MANAGED_INBUILT = "goauthentik.io/sources/inbuilt"

    name = models.TextField(help_text=_("Source's display Name."))
    slug = models.TextField(
        validators=[validate_slug],
        help_text=_("Internal source name, used in URLs."),
        unique=True,
    )

    user_path_template = models.TextField(default="goauthentik.io/sources/%(slug)s")

    enabled = models.BooleanField(default=True)
    promoted = models.BooleanField(
        default=False,
        help_text=_(
            "When enabled, this source will be displayed as a prominent button on the "
            "login page, instead of a small icon."
        ),
    )
    user_property_mappings = models.ManyToManyField(
        "PropertyMapping",
        default=None,
        blank=True,
        related_name="source_userpropertymappings_set",
        through="SourceUserPropertyMapping",
    )
    group_property_mappings = models.ManyToManyField(
        "PropertyMapping",
        default=None,
        blank=True,
        related_name="source_grouppropertymappings_set",
        through="SourceGroupPropertyMapping",
    )

    icon = FileField(blank=True, default="")

    authentication_flow: models.ForeignKey[Flow | None] = models.ForeignKey(
        "authentik_flows.Flow",
        blank=True,
        null=True,
        default=None,
        on_delete=models.SET_NULL,
        help_text=_("Flow to use when authenticating existing users."),
        related_name="source_authentication",
    )
    enrollment_flow: models.ForeignKey[Flow | None] = models.ForeignKey(
        "authentik_flows.Flow",
        blank=True,
        null=True,
        default=None,
        on_delete=models.SET_NULL,
        help_text=_("Flow to use when enrolling new users."),
        related_name="source_enrollment",
    )

    user_matching_mode = models.TextField(
        choices=SourceUserMatchingModes.choices,
        default=SourceUserMatchingModes.IDENTIFIER,
        help_text=_(
            "How the source determines if an existing user should be authenticated or "
            "a new user enrolled."
        ),
    )
    group_matching_mode = models.TextField(
        choices=SourceGroupMatchingModes.choices,
        default=SourceGroupMatchingModes.IDENTIFIER,
        help_text=_(
            "How the source determines if an existing group should be used or a new group created."
        ),
    )

    objects = InheritanceManager()

    def get_icon_url(self, request=None, use_cache: bool = True) -> str | None:
        """Get the URL to the source icon."""
        if not self.icon:
            return None
        return get_file_manager(FileUsage.MEDIA).file_url(self.icon, request, use_cache=use_cache)

    @property
    def icon_url(self) -> str | None:
        """Get the URL to the source icon"""
        return self.get_icon_url()

    def get_icon_themed_urls(
        self,
        request=None,
        use_cache: bool = True,
    ) -> dict[str, str] | None:
        """Get themed URLs for the icon if it contains %(theme)s or is a built-in source icon."""
        if not self.icon:
            # Subclasses fall back to a built-in default icon, relative like their icon_url
            return get_file_manager(FileUsage.MEDIA).themed_urls(static_url_name(self.icon_url))
        return get_file_manager(FileUsage.MEDIA).themed_urls(
            self.icon,
            request,
            use_cache=use_cache,
        )

    @property
    def icon_themed_urls(self) -> dict[str, str] | None:
        return self.get_icon_themed_urls()

    def get_user_path(self) -> str:
        """Get user path, fallback to default for formatting errors"""
        try:
            return self.user_path_template % {
                "slug": self.slug,
            }

        except Exception as exc:  # noqa
            LOGGER.warning("Failed to template user path", exc=exc, source=self)
            return User.default_path()

    @property
    def component(self) -> str:
        """Return component used to edit this object"""
        if self.managed == self.MANAGED_INBUILT:
            return ""
        raise NotImplementedError

    @property
    def property_mapping_type(self) -> type[PropertyMapping]:
        """Return property mapping type used by this object"""
        if self.managed == self.MANAGED_INBUILT:
            return PropertyMapping
        raise NotImplementedError

    def ui_login_button(self, request: HttpRequest) -> UILoginButton | None:
        """If source uses a http-based flow, return UI Information about the login
        button. If source doesn't use http-based flow, return None."""
        return None

    def ui_user_settings(self) -> UserSettingSerializer | None:
        """Entrypoint to integrate with User settings. Can either return None if no
        user settings are available, or UserSettingSerializer."""
        return None

    def get_base_user_properties(self, **kwargs) -> dict[str, Any | dict[str, Any]]:
        """Get base properties for a user to build final properties upon."""
        if self.managed == self.MANAGED_INBUILT:
            return {}
        raise NotImplementedError

    def get_base_group_properties(self, **kwargs) -> dict[str, Any | dict[str, Any]]:
        """Get base properties for a group to build final properties upon."""
        if self.managed == self.MANAGED_INBUILT:
            return {}
        raise NotImplementedError

    def __str__(self):
        return str(self.name)

    class Meta:
        indexes = [
            models.Index(
                fields=[
                    "slug",
                ]
            ),
            models.Index(
                fields=[
                    "name",
                ]
            ),
            models.Index(
                fields=[
                    "enabled",
                ]
            ),
        ]


class UserSourceConnection(SerializerModel, CreatedUpdatedModel):
    """Connection between User and Source."""

    user = models.ForeignKey(User, on_delete=models.CASCADE)
    source = models.ForeignKey(Source, on_delete=models.CASCADE)
    identifier = models.TextField()

    objects = InheritanceManager()

    @property
    def serializer(self) -> type[Serializer]:
        """Get serializer for this model"""
        raise NotImplementedError

    def __str__(self) -> str:
        return f"User-source connection (user={self.user_id}, source={self.source_id})"

    class Meta:
        unique_together = (("user", "source"),)
        indexes = (
            models.Index(fields=("identifier",)),
            models.Index(fields=("source", "identifier")),
        )


class GroupSourceConnection(SerializerModel, CreatedUpdatedModel):
    """Connection between Group and Source."""

    group = models.ForeignKey(Group, on_delete=models.CASCADE)
    source = models.ForeignKey(Source, on_delete=models.CASCADE)
    identifier = models.TextField()

    objects = InheritanceManager()

    @property
    def serializer(self) -> type[Serializer]:
        """Get serializer for this model"""
        raise NotImplementedError

    def __str__(self) -> str:
        return f"Group-source connection (group={self.group_id}, source={self.source_id})"

    class Meta:
        unique_together = (("group", "source"),)


class TokenIntents(models.TextChoices):
    """Intents a Token can be created for."""

    # Single use token
    INTENT_VERIFICATION = "verification"

    # Allow access to API
    INTENT_API = "api"

    # Recovery use for the recovery app
    INTENT_RECOVERY = "recovery"

    # App-specific passwords
    INTENT_APP_PASSWORD = "app_password"  # nosec


class Token(SerializerModel, ManagedModel, ExpiringModel):
    """Token used to authenticate the User for API Access or confirm another Stage like Email."""

    token_uuid = models.UUIDField(primary_key=True, editable=False, default=uuid4)
    identifier = models.SlugField(max_length=255, unique=True)
    key = models.TextField(default=default_token_key)
    intent = models.TextField(
        choices=TokenIntents.choices, default=TokenIntents.INTENT_VERIFICATION
    )
    user = models.ForeignKey("User", on_delete=models.CASCADE, related_name="+")
    description = models.TextField(default="", blank=True)

    class Meta:
        verbose_name = _("Token")
        verbose_name_plural = _("Tokens")
        indexes = ExpiringModel.Meta.indexes + [
            models.Index(fields=["identifier"]),
            models.Index(fields=["key"]),
        ]
        permissions = [
            ("view_token_key", _("View token's key")),
            ("set_token_key", _("Set a token's key")),
        ]

    def __str__(self):
        description = f"{self.identifier}"
        if self.expiring:
            description += f" (expires={self.expires})"
        return description

    @property
    def serializer(self) -> type[Serializer]:
        return TokenSerializer

    def expire_action(self, *args, **kwargs):
        """Handler which is called when this object is expired."""
        if (
            self.intent
            in [
                TokenIntents.INTENT_RECOVERY,
                TokenIntents.INTENT_VERIFICATION,
                TokenIntents.INTENT_APP_PASSWORD,
            ]
            or Actor.objects.filter(pk=self.user_id).exists()
        ):
            super().expire_action(*args, **kwargs)
            return

        self.key = default_token_key()
        # Rotation must not extend a token beyond the maximum lifetime set on its
        # owner. The brand is not resolved here as no request is available, so only
        # user and group attributes apply.
        self.expires = min(default_token_duration(), max_token_expiry(self.user))
        self.save(*args, **kwargs)
        Event.new(
            action=EventAction.SECRET_ROTATE,
            token=self,
            message=f"Token {self.identifier}'s secret was rotated.",
        ).save()


class PropertyMapping(SerializerModel, ManagedModel):
    """User-defined key -> x mapping which can be used by providers to expose extra data."""

    pm_uuid = models.UUIDField(primary_key=True, editable=False, default=uuid4)
    name = models.TextField(unique=True)
    expression = models.TextField()

    objects = InheritanceManager()

    # Types the expression may return (besides None); empty allows any type
    expression_allowed_types: list[type] = []

    @property
    def component(self) -> str:
        """Return component used to edit this object"""
        raise NotImplementedError

    @property
    def serializer(self) -> type[Serializer]:
        """Get serializer for this model"""
        raise NotImplementedError

    def evaluate(
        self,
        user: User | None,
        request: HttpRequest | None,
        globals: dict[str, Any] | None = None,
        **kwargs,
    ) -> Any:
        """Evaluate `self.expression` using `**kwargs` as Context."""
        evaluator = PropertyMappingEvaluator(self, user, request, **kwargs)
        evaluator.allowed_types = self.expression_allowed_types
        if globals:
            evaluator._globals.update(globals)
        try:
            return evaluator.evaluate(self.expression)
        except ControlFlowException as exc:
            raise exc
        except Exception as exc:
            raise PropertyMappingExpressionException(exc, self) from exc

    def __str__(self):
        return f"Property Mapping {self.name}"

    class Meta:
        verbose_name = _("Property Mapping")
        verbose_name_plural = _("Property Mappings")


class SourceUserPropertyMapping(SimpleThroughModel):
    property_mapping = models.ForeignKey(
        PropertyMapping, on_delete=models.CASCADE, db_column="propertymapping_id"
    )
    source = models.ForeignKey(Source, on_delete=models.CASCADE)

    class Meta:
        db_table = "authentik_core_source_user_property_mappings"
        unique_together = (("property_mapping", "source"),)
        verbose_name = _("Source User Property Mapping")
        verbose_name_plural = _("Source User Property Mappings")

    def __str__(self):
        return (
            f"SourceUserPropertyMapping for Source {self.source_id} "
            f"and PropertyMapping {self.property_mapping_id}."
        )


class SourceGroupPropertyMapping(SimpleThroughModel):
    property_mapping = models.ForeignKey(
        PropertyMapping, on_delete=models.CASCADE, db_column="propertymapping_id"
    )
    source = models.ForeignKey(Source, on_delete=models.CASCADE)

    class Meta:
        db_table = "authentik_core_source_group_property_mappings"
        unique_together = (("property_mapping", "source"),)
        verbose_name = _("Source Group Property Mapping")
        verbose_name_plural = _("Source Group Property Mappings")

    def __str__(self):
        return (
            f"SourceGroupPropertyMapping for Source {self.source_id} "
            f"and PropertyMapping {self.property_mapping_id}."
        )


class ProviderPropertyMapping(SimpleThroughModel):
    property_mapping = models.ForeignKey(
        PropertyMapping, on_delete=models.CASCADE, db_column="propertymapping_id"
    )
    provider = models.ForeignKey(Provider, on_delete=models.CASCADE)

    class Meta:
        db_table = "authentik_core_provider_property_mappings"
        unique_together = (("property_mapping", "provider"),)
        verbose_name = _("Provider Property Mapping")
        verbose_name_plural = _("Provider Property Mappings")

    def __str__(self):
        return (
            f"ProviderPropertyMapping for Provider {self.provider_id} "
            f"and PropertyMapping {self.property_mapping_id}."
        )


class UserRole(SimpleThroughModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    role = models.ForeignKey(Role, on_delete=models.CASCADE)

    class Meta:
        db_table = "authentik_core_user_roles"
        unique_together = (("user", "role"),)
        verbose_name = _("User Role")
        verbose_name_plural = _("User Roles")

    def __str__(self):
        return f"UserRole for User {self.user_id} and Role {self.role_id}."


class GroupRole(SimpleThroughModel):
    group = models.ForeignKey(Group, on_delete=models.CASCADE)
    role = models.ForeignKey(Role, on_delete=models.CASCADE)

    class Meta:
        db_table = "authentik_core_group_roles"
        unique_together = (("group", "role"),)
        verbose_name = _("Group Role")
        verbose_name_plural = _("Group Roles")

    def __str__(self):
        return f"GroupRole for Group {self.group_id} and Role {self.role_id}."


class UserGroup(SimpleThroughModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    group = models.ForeignKey(Group, on_delete=models.CASCADE)

    class Meta:
        db_table = "authentik_core_user_groups"
        unique_together = (("user", "group"),)
        verbose_name = _("User Group")
        verbose_name_plural = _("User Groups")

    def __str__(self):
        return f"UserGroup for User {self.user_id} and Group {self.group_id}."


class Session(ExpiringModel, AbstractBaseSession):
    """User session with extra fields for fast access"""

    # Remove upstream field because we're using our own ExpiringModel
    expire_date = None
    session_data = models.BinaryField(_("session data"))

    # Keep in sync with Session.Keys
    last_ip = models.GenericIPAddressField()
    last_user_agent = models.TextField(blank=True)
    last_used = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = _("Session")
        verbose_name_plural = _("Sessions")
        indexes = ExpiringModel.Meta.indexes + [
            models.Index(fields=["expires", "session_key"]),
        ]
        default_permissions = []

    def __str__(self):
        return self.session_key

    class Keys(StrEnum):
        """
        Keys to be set with the session interface for the fields above to be updated.

        If a field is added here that needs to be initialized when the session is initialized,
        it must also be reflected in authentik.root.middleware.SessionMiddleware.process_request
        and in authentik.core.sessions.SessionStore.__init__
        """

        LAST_IP = "last_ip"
        LAST_USER_AGENT = "last_user_agent"
        LAST_USED = "last_used"

    @classmethod
    def get_session_store_class(cls):
        return SessionStore

    def get_decoded(self):
        raise NotImplementedError


class UserSwitchingSession(models.Model):
    """Sessions grouped by one browser's user-switching cookie."""

    token = models.CharField(max_length=64, primary_key=True)
    current_session: models.OneToOneField[AuthenticatedSession | None] = models.OneToOneField(
        "authentik_core.AuthenticatedSession",
        null=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )

    class Meta:
        verbose_name = _("User Switching Session")
        verbose_name_plural = _("User Switching Sessions")
        default_permissions = []

    def __str__(self) -> str:
        return f"User Switching Session {self.token[:10]}"


class AuthenticatedSession(SerializerModel):
    session = models.OneToOneField(Session, on_delete=models.CASCADE, primary_key=True)
    # We use the session as primary key, but we need the API to be able to reference
    # this object uniquely without exposing the session key
    uuid = models.UUIDField(default=uuid4, unique=True)

    user = models.ForeignKey(User, on_delete=models.CASCADE)

    user_switching_session = models.ForeignKey(
        UserSwitchingSession,
        null=True,
        on_delete=models.SET_NULL,
        related_name="authenticated_sessions",
    )

    @property
    def is_current(self) -> bool:
        """Whether this is the current login for its browser."""
        return (
            self.user_switching_session_id is None
            or self.user_switching_session.current_session_id == self.session_id
        )

    @property
    def serializer(self) -> type[Serializer]:
        return AuthenticatedSessionSerializer

    @classmethod
    def from_request(cls, request: HttpRequest, user: User) -> Self | None:
        """Return an in-memory authenticated session for the request's session.

        This does not touch the database; because ``session`` is the primary key the
        returned instance can be used to look up related objects. Callers that want to
        persist a login should use ``create_from_request`` instead."""
        if not hasattr(request, "session") or not request.session.exists(
            request.session.session_key
        ):
            return None
        return cls(
            session=Session.objects.filter(session_key=request.session.session_key).first(),
            user=user,
        )

    @classmethod
    def create_from_request(cls, request: HttpRequest, user: User) -> Self | None:
        """Persist the request's session as the current login and bind the switching token."""
        if not hasattr(request, "session") or not request.session.exists(
            request.session.session_key
        ):
            return None
        session = Session.objects.filter(session_key=request.session.session_key).first()
        if session is None:
            return None
        authenticated_session, _ = cls.objects.update_or_create(
            session=session,
            defaults={"user": user},
        )
        token = user_switching.ensure_request_token(request)
        if token:
            user_switching.activate_session(session.session_key, token)
            authenticated_session.user_switching_session_id = token
        return authenticated_session

    class Meta:
        verbose_name = _("Authenticated Session")
        verbose_name_plural = _("Authenticated Sessions")

    def __str__(self) -> str:
        return f"Authenticated Session {str(self.pk)[:10]}"


class ObjectAttribute(SerializerModel, ManagedModel, CreatedUpdatedModel):
    """User-defined schema for models' `attributes` JSON field."""

    class AttributeType(models.TextChoices):
        TEXT = "text"
        NUMBER = "number"
        BOOLEAN = "boolean"

    attribute_id = models.UUIDField(default=uuid4, primary_key=True)

    enabled = models.BooleanField(default=True)

    object_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    label = models.TextField()
    group = models.TextField(blank=True)
    key = models.TextField()

    type = models.TextField(choices=AttributeType.choices)
    is_unique = models.BooleanField(default=False)
    is_required = models.BooleanField(default=False)
    regex = models.TextField(blank=True)
    # Currently not accessible via API/UI, as there are some challenges UI-wise
    # with regards to merging data
    # https://github.com/goauthentik/authentik/issues/24250
    is_array = models.BooleanField(default=False)

    def run_validation(self, value: Any, instance: models.Model | None = None) -> None:
        err_key = f"attributes_{self.key}"

        if self.is_required and value is None:
            raise ValidationError({err_key: _("This field is required")})
        if value is None:
            return

        field_kwargs = {}

        match self.type:
            case self.AttributeType.TEXT:
                field_cls = CharField
                field_kwargs["allow_blank"] = True
            case self.AttributeType.NUMBER:
                field_cls = IntegerField
            case self.AttributeType.BOOLEAN:
                field_cls = BooleanField
            case _:
                raise ValidationError("Invalid field type")

        field = field_cls(required=False, **field_kwargs)
        if self.is_array:
            field = ListField(
                child=field,
                required=False,
                error_messages={"not_a_list": _("Value must be an array.")},
            )

        try:
            field.run_validation(value)
        except ValidationError as exc:
            raise ValidationError({err_key: exc.detail}) from exc

        if self.regex != "":
            values = value if self.is_array else [value]
            if not all(re.fullmatch(self.regex, str(v)) for v in values):
                raise ValidationError({err_key: _("Value does not match configured pattern.")})

        # A blank text value means "not set", so two objects without one do not clash
        if not self.is_array and self.is_unique and value != "":
            model: type[models.Model] = self.object_type.model_class()
            lookup_key = f"attributes__{self.key.replace('.', '__')}"
            existing = model.objects.filter(**{lookup_key: value})
            # The row being saved already has this value; uniqueness is against other objects.
            if instance is not None and isinstance(instance, model) and instance.pk is not None:
                existing = existing.exclude(pk=instance.pk)
            if existing.exists():
                raise ValidationError({err_key: _("Value is not unique.")})

    @property
    def serializer(self) -> type[Serializer]:
        return ObjectAttributeSerializer

    def __str__(self):
        return f"Object attribute '{self.key}' for content type {self.object_type_id}"

    class Meta:
        verbose_name = _("Object Attribute")
        verbose_name_plural = _("Object Attributes")
        unique_together = (("object_type", "key", "enabled"),)


class ActorPolicyInheritance(models.TextChoices):

    MIRROR = "mirror", _("Mirror policy engine")
    COPY = "copy", _("Copy policy bindings")
    NONE = "none", _("Don't inherit any policy bindings")


class Actor(ExpiringModel, User):
    """Generic actor which can either perform tasks by itself
    or on behalf of a parent user."""

    parent = models.ForeignKey(
        User, on_delete=models.SET_DEFAULT, default=None, null=True, related_name="actors"
    )
    policy_behavior = models.TextField(choices=ActorPolicyInheritance)

    class Meta(ExpiringModel.Meta):
        verbose_name = _("Actor")
        verbose_name_plural = _("Actors")

    def save(self, *args, **kwargs):
        # policy_behavior determines how the actor derives access and may only be chosen at
        # creation time; changing it afterwards is rejected.
        if (
            not self._state.adding
            and hasattr(self, "_original_policy_behavior")
            and self._original_policy_behavior != self.policy_behavior
        ):
            raise ValidationError(
                {"policy_behavior": _("Policy behavior cannot be changed after creation.")}
            )
        super().save(*args, **kwargs)
        self._original_policy_behavior = self.policy_behavior

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        instance._original_policy_behavior = instance.policy_behavior
        return instance

    def copy_parent_policy_bindings(self):
        """Snapshot the parent's directly-assigned policy bindings onto this actor.

        Unlike MIRROR (which defers to the parent live), COPY takes an independent snapshot at
        creation: the actor holds its own PolicyBindings, so later changes to the parent don't
        affect it. Only bindings that reference the parent as a *user* are copied -- access the
        parent derives from group membership is not (use MIRROR, or add the actor to groups).
        """
        if not self.parent_id:
            return
        for binding in PolicyBinding.objects.filter(user_id=self.parent_id):
            binding.pk = None
            binding.policy_binding_uuid = uuid4()
            binding._state.adding = True
            binding.user = self
            binding.save()

    @staticmethod
    def for_user(user: User | None, policy_behavior: ActorPolicyInheritance, **kwargs):
        prefix = f"{user.username}" if user else "global"
        actor = Actor.objects.create(
            username=f"{prefix}-{generate_id()}"[:USERNAME_MAX_LENGTH],
            parent=user,
            policy_behavior=policy_behavior,
            type=UserTypes.SERVICE_ACCOUNT,
            **kwargs,
        )
        return actor


class UserActivityManager(models.Manager["UserActivity"]):
    """Record successful activity without rewriting frequently active users."""

    def record(self, user_id: Any, at: datetime | None = None) -> None:
        if type(user_id) is not int or not 0 < user_id <= 2147483647:  # noqa: PLR2004
            return
        excluded = ExcludedCol(self.model._meta.get_field("last_activity_at"))
        with postgres_manager(self.model) as manager:
            manager.on_conflict(
                ["user_id"],
                ConflictAction.UPDATE,
                update_condition=Q(last_activity_at__lte=excluded - USER_ACTIVITY_INTERVAL),
                update_values={"last_activity_at": excluded},
            ).insert(user_id=user_id, last_activity_at=at or now())


class UserActivity(models.Model):
    """Latest sampled successful activity, independent of audit retention."""

    # A late write after user deletion may leave an orphan; expiration joins existing users.
    user = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        primary_key=True,
        related_name="activity",
        db_constraint=False,
    )
    last_activity_at = models.DateTimeField()
    objects = UserActivityManager()

    def __str__(self):
        return f"Activity for user {self.user_id}"
