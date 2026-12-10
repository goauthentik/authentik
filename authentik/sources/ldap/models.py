"""authentik LDAP Models"""

from os import chmod
from os.path import dirname, exists
from shutil import rmtree
from ssl import CERT_REQUIRED
from tempfile import NamedTemporaryFile, mkdtemp
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

import pglock
from django.db import connection, models
from django.templatetags.static import static
from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import Serializer
from structlog.stdlib import get_logger

from authentik.core.models import (
    Group,
    GroupSourceConnection,
    PropertyMapping,
    PropertyMappingTestExample,
    Source,
    User,
    UserSourceConnection,
)
from authentik.crypto.models import CertificateKeyPair
from authentik.lib.config import CONFIG, advisory_lock_db_alias
from authentik.lib.models import DomainlessURLValidator
from authentik.lib.sync.incoming.models import IncomingSyncSource
from authentik.lib.utils.time import fqdn_rand
from authentik.tasks.schedules.common import ScheduleSpec

if TYPE_CHECKING:
    from ldap3 import Connection, Server, ServerPool

LDAP_TIMEOUT = 15
LDAP_UNIQUENESS = "ldap_uniq"
"""Deprecated, don't use"""
LDAP_DISTINGUISHED_NAME = "distinguishedName"
LOGGER = get_logger()


def flatten(value: Any) -> Any:
    """Flatten `value` if its a list, set or tuple"""
    if isinstance(value, list | set | tuple):
        if len(value) < 1:
            return None
        if isinstance(value, set):
            return value.pop()
        return value[0]
    return value


class MultiURLValidator(DomainlessURLValidator):
    """Same as DomainlessURLValidator but supports multiple URLs separated with a comma."""

    def __call__(self, value: str):
        if "," in value:
            for url in value.split(","):
                super().__call__(url)
        else:
            super().__call__(value)


class LDAPSourceBindMethod(models.TextChoices):
    """Authentication method for LDAP service connections."""

    SIMPLE = "simple", _("Simple or anonymous bind")
    SASL_EXTERNAL = "sasl_external", _("SASL EXTERNAL")


class LDAPSource(IncomingSyncSource):
    """Federate LDAP Directory with authentik, or create new accounts in LDAP."""

    server_uri = models.TextField(
        validators=[MultiURLValidator(schemes=["ldap", "ldaps"])],
        verbose_name=_("Server URI"),
    )
    peer_certificate = models.ForeignKey(
        CertificateKeyPair,
        on_delete=models.SET_DEFAULT,
        default=None,
        null=True,
        related_name="ldap_peer_certificates",
        help_text=_(
            "Optionally verify the LDAP Server's Certificate against the CA Chain in this keypair."
        ),
    )
    client_certificate = models.ForeignKey(
        CertificateKeyPair,
        on_delete=models.SET_DEFAULT,
        default=None,
        null=True,
        related_name="ldap_client_certificates",
        help_text=_("Client certificate to authenticate against the LDAP Server's Certificate."),
    )

    bind_cn = models.TextField(verbose_name=_("Bind CN"), blank=True)
    bind_password = models.TextField(blank=True)
    service_bind_method = models.TextField(
        choices=LDAPSourceBindMethod,
        default=LDAPSourceBindMethod.SIMPLE,
        help_text=_("Authentication method used for LDAP synchronization and writeback."),
    )
    start_tls = models.BooleanField(default=False, verbose_name=_("Enable Start TLS"))
    sni = models.BooleanField(default=False, verbose_name=_("Use Server URI for SNI verification"))

    base_dn = models.TextField(verbose_name=_("Base DN"))
    additional_user_dn = models.TextField(
        help_text=_("Prepended to Base DN for User-queries."),
        verbose_name=_("Addition User DN"),
        blank=True,
    )
    additional_group_dn = models.TextField(
        help_text=_("Prepended to Base DN for Group-queries."),
        verbose_name=_("Addition Group DN"),
        blank=True,
    )

    user_object_filter = models.TextField(
        default="(objectClass=person)",
        help_text=_("Consider Objects matching this filter to be Users."),
    )
    user_membership_attribute = models.TextField(
        default=LDAP_DISTINGUISHED_NAME,
        help_text=_("Attribute which matches the value of `group_membership_field`."),
    )
    group_membership_field = models.TextField(
        default="member", help_text=_("Field which contains members of a group.")
    )
    group_object_filter = models.TextField(
        default="(objectClass=group)",
        help_text=_("Consider Objects matching this filter to be Groups."),
    )
    object_uniqueness_field = models.TextField(
        default="objectSid", help_text=_("Field which contains a unique Identifier.")
    )

    password_login_update_internal_password = models.BooleanField(
        default=False,
        help_text=_("Update internal authentik password when login succeeds with LDAP"),
    )

    sync_users = models.BooleanField(default=True)
    sync_users_password = models.BooleanField(
        default=True,
        help_text=_(
            "When a user changes their password, sync it back to LDAP. "
            "This can only be enabled on a single LDAP source."
        ),
    )
    sync_groups = models.BooleanField(default=True)
    sync_parent_group = models.ForeignKey(
        Group, blank=True, null=True, default=None, on_delete=models.SET_DEFAULT
    )

    sync_group_hierarchy = models.BooleanField(
        default=False, help_text=_("Sync group parentage/hierarchy from LDAP directories.")
    )

    lookup_groups_from_user = models.BooleanField(
        default=False,
        help_text=_(
            "Lookup group membership based on a user attribute instead of a group attribute. "
            "This allows nested group resolution on systems like FreeIPA and Active Directory"
        ),
    )

    delete_not_found_objects = models.BooleanField(
        default=False,
        help_text=_(
            "Delete authentik users and groups which were previously supplied by this source, "
            "but are now missing from it."
        ),
    )

    @property
    def component(self) -> str:
        return "ak-source-ldap-form"

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.sources.ldap.api.sources import LDAPSourceSerializer

        return LDAPSourceSerializer

    @property
    def schedule_specs(self) -> list[ScheduleSpec]:
        from authentik.sources.ldap.tasks import ldap_connectivity_check, ldap_sync

        return [
            ScheduleSpec(
                actor=ldap_sync,
                uid=self.slug,
                args=(self.pk,),
                crontab=f"{fqdn_rand('ldap_sync/' + str(self.pk))} */2 * * *",
                send_on_save=True,
            ),
            ScheduleSpec(
                actor=ldap_connectivity_check,
                uid=self.slug,
                args=(self.pk,),
                crontab=f"{fqdn_rand('ldap_connectivity_check/' + str(self.pk))} * * * *",
                send_on_save=True,
            ),
        ]

    @property
    def property_mapping_type(self) -> type[PropertyMapping]:
        from authentik.sources.ldap.models import LDAPSourcePropertyMapping

        return LDAPSourcePropertyMapping

    def update_properties_with_uniqueness_field(self, properties, dn, ldap, **kwargs):
        properties.setdefault("attributes", {})[LDAP_DISTINGUISHED_NAME] = dn
        # TODO: Remove after 2026.5, still stored for legacy
        if self.object_uniqueness_field in ldap:
            properties["attributes"][LDAP_UNIQUENESS] = flatten(
                ldap.get(self.object_uniqueness_field)
            )
        return properties

    def get_base_user_properties(self, **kwargs):
        return self.update_properties_with_uniqueness_field({}, **kwargs)

    def get_base_group_properties(self, **kwargs):
        return self.update_properties_with_uniqueness_field(
            {
                "parent": self.sync_parent_group,
            },
            **kwargs,
        )

    @property
    def icon_url(self) -> str:
        return static("authentik/sources/ldap/light.svg")

    def server(self, **kwargs) -> ServerPool:
        """Get LDAP Server/ServerPool"""
        # ldap3 is only imported when an LDAP source is used
        from ldap3 import ALL, RANDOM, Server, ServerPool, Tls

        servers = []
        tls_kwargs = {}
        if self.peer_certificate:
            tls_kwargs["ca_certs_data"] = self.peer_certificate.certificate_data
            tls_kwargs["validate"] = CERT_REQUIRED
        if self.client_certificate:
            temp_dir = mkdtemp()
            with NamedTemporaryFile(mode="w", delete=False, dir=temp_dir) as temp_cert:
                temp_cert.write(self.client_certificate.certificate_data)
                certificate_file = temp_cert.name
                chmod(certificate_file, 0o600)
            with NamedTemporaryFile(mode="w", delete=False, dir=temp_dir) as temp_key:
                temp_key.write(self.client_certificate.key_data)
                private_key_file = temp_key.name
                chmod(private_key_file, 0o600)
            tls_kwargs["local_private_key_file"] = private_key_file
            tls_kwargs["local_certificate_file"] = certificate_file
        if ciphers := CONFIG.get("ldap.tls.ciphers", None):
            tls_kwargs["ciphers"] = ciphers.strip()
        server_kwargs = {
            "get_info": ALL,
            "connect_timeout": LDAP_TIMEOUT,
        }
        server_kwargs.update(kwargs)
        for server_uri in self.server_uri.split(","):
            server = Server(server_uri.strip(), **server_kwargs)
            # The TLS SNI server name must be a bare hostname. ldap3 has already
            # parsed the scheme and port out of the URI into `server.host`;
            # passing the raw URI (e.g. `ldaps://host`) as the SNI name breaks
            # the handshake against SNI-strict servers. See #7756.
            server.tls = Tls(**tls_kwargs, sni=server.host if self.sni else None)
            servers.append(server)
        return ServerPool(servers, RANDOM, active=5, exhaust=True)

    def connection(
        self,
        server: Server | None = None,
        server_kwargs: dict | None = None,
        connection_kwargs: dict | None = None,
    ) -> Connection:
        """Get a service connection for synchronization, searches, and writeback."""
        from ldap3 import EXTERNAL, SASL

        connection_kwargs = dict(connection_kwargs or {})
        if self.service_bind_method == LDAPSourceBindMethod.SASL_EXTERNAL:
            self._validate_sasl_external_configuration()
            connection_kwargs.pop("user", None)
            connection_kwargs.pop("password", None)
            connection_kwargs.update(
                authentication=SASL,
                sasl_mechanism=EXTERNAL,
                sasl_credentials="",
            )
        else:
            connection_kwargs.setdefault("user", self.bind_cn)
            connection_kwargs.setdefault("password", self.bind_password)
        return self._connect_and_bind(server, server_kwargs, connection_kwargs)

    def connection_as_user(self, user: str, password: str) -> Connection:
        """Bind as an LDAP user to verify their submitted password."""
        from ldap3 import SIMPLE

        return self._connect_and_bind(
            connection_kwargs={
                "user": user,
                "password": password,
                "authentication": SIMPLE,
            }
        )

    def _validate_sasl_external_configuration(self) -> None:
        """Ensure SASL EXTERNAL has a certificate-backed TLS transport."""
        from ldap3.core.exceptions import LDAPConfigurationError

        if not self.client_certificate or not self.client_certificate.key_data:
            raise LDAPConfigurationError(
                "SASL EXTERNAL requires a client certificate with a private key"
            )
        schemes = {urlparse(uri.strip()).scheme for uri in self.server_uri.split(",")}
        expected_schemes = {"ldap"} if self.start_tls else {"ldaps"}
        if schemes != expected_schemes:
            raise LDAPConfigurationError(
                "SASL EXTERNAL requires ldap:// with StartTLS or ldaps:// without StartTLS"
            )

    def _connect_and_bind(
        self,
        server: Server | None = None,
        server_kwargs: dict | None = None,
        connection_kwargs: dict | None = None,
    ) -> Connection:
        """Create, secure, and bind an LDAP connection."""
        from ldap3 import ALL, NONE, Connection
        from ldap3.core.exceptions import (
            LDAPAdminLimitExceededResult,
            LDAPAttributeError,
            LDAPException,
            LDAPInsufficientAccessRightsResult,
            LDAPSchemaError,
        )

        server_kwargs = server_kwargs or {}
        connection_kwargs = connection_kwargs or {}
        conn = Connection(
            server or self.server(**server_kwargs),
            raise_exceptions=True,
            receive_timeout=LDAP_TIMEOUT,
            **connection_kwargs,
        )

        if self.start_tls:
            LOGGER.debug("Connection StartTLS", source=self)
            conn.start_tls(read_server_info=False)
        try:
            successful = conn.bind()
            if successful:
                return conn
        except (
            LDAPSchemaError,
            LDAPInsufficientAccessRightsResult,
            LDAPAdminLimitExceededResult,
            LDAPAttributeError,
        ) as exc:
            # Schema error or rate limit during schema fetch, retry without schema info
            # See https://github.com/goauthentik/authentik/issues/4590
            # See also https://github.com/goauthentik/authentik/issues/3399
            # LDAPAdminLimitExceededResult: Google Secure LDAP rate-limits schema queries
            # LDAPAttributeError: Google Secure LDAP returns unsupported attrs in schema
            if server_kwargs.get("get_info", ALL) == NONE:
                LOGGER.warning("Failed to connect after schema downgrade", source=self, exc=exc)
                raise exc
            LOGGER.warning("Downgrading connection to no schema info", source=self, exc=exc)
            server_kwargs["get_info"] = NONE
            return self._connect_and_bind(server, server_kwargs, connection_kwargs)
        finally:
            if conn.server.tls.certificate_file is not None and exists(
                conn.server.tls.certificate_file
            ):
                rmtree(dirname(conn.server.tls.certificate_file))
        raise LDAPException("Failed to bind")

    @property
    def sync_lock(self) -> pglock.advisory:
        """Postgres lock for syncing LDAP to prevent multiple parallel syncs happening"""
        return pglock.advisory(
            lock_id=f"goauthentik.io/{connection.schema_name}/sources/ldap/sync/{self.slug}",
            timeout=0,
            side_effect=pglock.Return,
            using=advisory_lock_db_alias(),
        )

    def get_ldap_server_info(self, srv: Server) -> dict[str, str]:
        info = {
            "vendor": _("N/A"),
            "version": _("N/A"),
        }
        if srv.info:
            info["vendor"] = str(flatten(srv.info.vendor_name))
            info["version"] = str(flatten(srv.info.vendor_version))
        return info

    def check_connection(self) -> dict[str, dict[str, str]]:
        """Check LDAP Connection"""
        from ldap3.core.exceptions import LDAPException

        servers = self.server()
        server_info = {}
        # Check each individual server
        for server in servers.servers:
            server: Server
            try:
                conn = self.connection(server=server)
                server_info[server.host] = {
                    "status": "ok",
                    **self.get_ldap_server_info(conn.server),
                }
            except LDAPException as exc:
                server_info[server.host] = {
                    "status": str(exc),
                }
        # Check server pool
        try:
            conn = self.connection()
            server_info["__all__"] = {
                "status": "ok",
                **self.get_ldap_server_info(conn.server),
            }
        except LDAPException as exc:
            server_info["__all__"] = {
                "status": str(exc),
            }
        return server_info

    class Meta:
        verbose_name = _("LDAP Source")
        verbose_name_plural = _("LDAP Sources")


class LDAPSourcePropertyMapping(PropertyMapping):
    """Map LDAP Property to User or Group object attribute"""

    expression_allowed_types = [dict]

    @property
    def component(self) -> str:
        return "ak-property-mapping-source-ldap-form"

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.sources.ldap.api.property_mappings import LDAPSourcePropertyMappingSerializer

        return LDAPSourcePropertyMappingSerializer

    def get_test_examples(self, source: Source | None = None) -> list[PropertyMappingTestExample]:
        # Mirrors `UserLDAPSynchronizer`/`GroupLDAPSynchronizer`: `dn` is the entry's DN, `ldap`
        # its attributes (a list for multi-valued attributes in the server's schema), and
        # `properties` what `LDAPSource.get_base_*_properties` derives from them. Datetime and
        # binary attributes (whenCreated, pwdLastSet, thumbnailPhoto, ...) are left out as they
        # can't be expressed in JSON.
        from ldap3.utils.ciDict import CaseInsensitiveDict

        ldap_source = source if isinstance(source, LDAPSource) else None
        user_path = "goauthentik.io/sources/ldap"
        if ldap_source and ldap_source.slug:
            user_path = ldap_source.get_user_path()

        def attributes(dn: str, ldap: dict[str, Any], uniqueness_field: str) -> dict[str, Any]:
            # Same as `LDAPSource.update_properties_with_uniqueness_field`. The object uniqueness
            # field of the source is used when the entry has it, otherwise the usual one for the
            # vendor (objectSid for Active Directory, entryUUID for OpenLDAP)
            ldap = CaseInsensitiveDict(ldap)
            if ldap_source and ldap_source.object_uniqueness_field in ldap:
                uniqueness_field = ldap_source.object_uniqueness_field
            return {
                LDAP_DISTINGUISHED_NAME: dn,
                LDAP_UNIQUENESS: flatten(ldap[uniqueness_field]),
            }

        ad_user_dn = "CN=Jane Doe,OU=Employees,DC=ad,DC=example,DC=com"
        ad_group_dn = "CN=Engineering,OU=Groups,DC=ad,DC=example,DC=com"
        openldap_user_dn = "uid=jdoe,ou=users,dc=example,dc=com"
        openldap_group_dn = "cn=developers,ou=groups,dc=example,dc=com"
        ad_user = {
            "cn": "Jane Doe",
            "name": "Jane Doe",
            "displayName": "Jane Doe",
            "givenName": "Jane",
            "sn": "Doe",
            "sAMAccountName": "jdoe",
            "userPrincipalName": "jdoe@ad.example.com",
            "mail": "jane.doe@example.com",
            "title": "Software Engineer",
            "department": "Engineering",
            "distinguishedName": ad_user_dn,
            "objectClass": ["top", "person", "organizationalPerson", "user"],
            "objectGUID": "{f342ff34-2a21-4f77-92be-af5774d7fbe4}",
            "objectSid": "S-1-5-21-1955698215-2946288202-2760262721-1114",
            "memberOf": [ad_group_dn],
            "primaryGroupID": 513,
            "userAccountControl": 512,
        }
        ad_group = {
            "cn": "Engineering",
            "name": "Engineering",
            "sAMAccountName": "Engineering",
            "description": ["Engineering department"],
            "distinguishedName": ad_group_dn,
            "objectClass": ["top", "group"],
            "objectGUID": "{c7faf12c-dc10-4a44-ab64-a6783a0574d2}",
            "objectSid": "S-1-5-21-1955698215-2946288202-2760262721-1112",
            "groupType": -2147483646,
            "member": [ad_user_dn],
        }
        openldap_user = {
            "uid": ["jdoe"],
            "cn": ["Jane Doe"],
            "displayName": "Jane Doe",
            "givenName": ["Jane"],
            "sn": ["Doe"],
            "mail": ["jane.doe@example.com"],
            "objectClass": [
                "top",
                "person",
                "organizationalPerson",
                "inetOrgPerson",
                "posixAccount",
            ],
            "uidNumber": 10001,
            "gidNumber": 10001,
            "homeDirectory": "/home/jdoe",
            "loginShell": "/bin/bash",
            "memberOf": [openldap_group_dn],
            "entryUUID": "5f1c2a3e-8d4b-4c1e-9a7f-2b6d3e4f5a6b",
        }
        openldap_group = {
            "cn": ["developers"],
            "description": ["Developers"],
            "objectClass": ["top", "groupOfNames"],
            "member": [openldap_user_dn],
            "entryUUID": "8a2b4c6d-1e3f-4a5b-9c7d-0e1f2a3b4c5d",
        }
        # A `sync_parent_group` is passed to group mappings as a group object in `parent`, which
        # can't be expressed in JSON, so the group examples always have no parent group
        return [
            PropertyMappingTestExample(
                name=_("Active Directory User"),
                object_type=User,
                context={
                    "dn": ad_user_dn,
                    "ldap": ad_user,
                    "properties": {
                        "path": user_path,
                        "attributes": attributes(ad_user_dn, ad_user, "objectSid"),
                    },
                },
            ),
            PropertyMappingTestExample(
                name=_("Active Directory Group"),
                object_type=Group,
                context={
                    "dn": ad_group_dn,
                    "ldap": ad_group,
                    "properties": {
                        "parent": None,
                        "attributes": attributes(ad_group_dn, ad_group, "objectSid"),
                    },
                },
            ),
            PropertyMappingTestExample(
                name=_("OpenLDAP User"),
                object_type=User,
                context={
                    "dn": openldap_user_dn,
                    "ldap": openldap_user,
                    "properties": {
                        "path": user_path,
                        "attributes": attributes(openldap_user_dn, openldap_user, "entryUUID"),
                    },
                },
            ),
            PropertyMappingTestExample(
                name=_("OpenLDAP Group"),
                object_type=Group,
                context={
                    "dn": openldap_group_dn,
                    "ldap": openldap_group,
                    "properties": {
                        "parent": None,
                        "attributes": attributes(openldap_group_dn, openldap_group, "entryUUID"),
                    },
                },
            ),
        ]

    def get_test_context(self, context: dict[str, Any]) -> dict[str, Any]:
        from ldap3.utils.ciDict import CaseInsensitiveDict

        context = super().get_test_context(context)
        # ldap3 returns attributes as a case-insensitive dict, do the same so
        # `ldap.get("samaccountname")` behaves as it does during sync
        if isinstance(context.get("ldap"), dict):
            context["ldap"] = CaseInsensitiveDict(context["ldap"])
        return context

    def __str__(self):
        return str(self.name)

    class Meta:
        verbose_name = _("LDAP Source Property Mapping")
        verbose_name_plural = _("LDAP Source Property Mappings")


class UserLDAPSourceConnection(UserSourceConnection):
    validated_by = models.UUIDField(
        null=True,
        blank=True,
        help_text=_("Unique ID used while checking if this object still exists in the directory."),
    )

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.sources.ldap.api.connections import (
            UserLDAPSourceConnectionSerializer,
        )

        return UserLDAPSourceConnectionSerializer

    class Meta:
        verbose_name = _("User LDAP Source Connection")
        verbose_name_plural = _("User LDAP Source Connections")
        indexes = [
            models.Index(fields=["validated_by"]),
        ]


class GroupLDAPSourceConnection(GroupSourceConnection):
    validated_by = models.UUIDField(
        null=True,
        blank=True,
        help_text=_("Unique ID used while checking if this object still exists in the directory."),
    )

    @property
    def serializer(self) -> type[Serializer]:
        from authentik.sources.ldap.api.connections import (
            GroupLDAPSourceConnectionSerializer,
        )

        return GroupLDAPSourceConnectionSerializer

    class Meta:
        verbose_name = _("Group LDAP Source Connection")
        verbose_name_plural = _("Group LDAP Source Connections")
        indexes = [
            models.Index(fields=["validated_by"]),
        ]
