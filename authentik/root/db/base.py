"""authentik database backend"""

from django.core.checks import Warning
from django.db.backends.base.validation import BaseDatabaseValidation
from django.db.backends.postgresql.schema import DatabaseSchemaEditor as PostgresSchemaEditor
from django_prometheus.db.backends.postgresql.base import DatabaseWrapper as BaseDatabaseWrapper

from authentik.lib.config import CONFIG, DIRECT_DB_ALIAS

ENCODING_DOCS_URL = "https://docs.goauthentik.io/install-config/configuration/#postgresql-settings"


class DatabaseSchemaEditor(PostgresSchemaEditor):
    # Workaround for https://github.com/AmbitionEng/django-pgtrigger/issues/222
    def execute(self, sql, params=()):
        schema = CONFIG.get("postgresql.default_schema")
        pgtrigger_public_ignore_func = '"public"._pgtrigger_should_ignore'
        if schema != "public" and isinstance(sql, str) and pgtrigger_public_ignore_func in sql:
            sql = sql.replace(pgtrigger_public_ignore_func, f'"{schema}"._pgtrigger_should_ignore')
        return super().execute(sql, params)


class DatabaseValidation(BaseDatabaseValidation):

    def check(self, **kwargs):
        return self._check_encoding()

    def _check_encoding(self):
        """Throw a warning when the server_encoding is not UTF-8 or
        server_encoding and client_encoding are mismatched"""
        messages = []
        with self.connection.cursor() as cursor:
            cursor.execute("SHOW server_encoding;")
            server_encoding = cursor.fetchone()[0]
            cursor.execute("SHOW client_encoding;")
            client_encoding = cursor.fetchone()[0]
            if server_encoding != client_encoding:
                messages.append(
                    Warning(
                        "PostgreSQL Server and Client encoding are mismatched: Server: "
                        f"{server_encoding}, Client: {client_encoding}",
                        id="ak.db.W001",
                    )
                )
            if server_encoding != "UTF8":
                messages.append(
                    Warning(
                        f"PostgreSQL Server encoding is not UTF8: {server_encoding}",
                        hint="Dump the database, re-create it with `ENCODING 'UTF8'` "
                        f"and restore the dump. See {ENCODING_DOCS_URL}",
                        id="ak.db.W002",
                    )
                )
        return messages


class DatabaseWrapper(BaseDatabaseWrapper):
    """database backend which supports rotating credentials"""

    validation_class = DatabaseValidation
    # django-types types `SchemaEditorClass` as an instance rather than a class
    SchemaEditorClass = DatabaseSchemaEditor  # ty: ignore[invalid-assignment]

    @property
    def schema_name(self) -> str:
        return CONFIG.get("postgresql.default_schema")

    def get_connection_params(self):
        """Refresh host/port/user/password from CONFIG on each connection open.

        Supports file-mounted secrets rotating without a process restart. Uses
        the alias-specific prefix (``postgresql.read_replicas.<name>.*`` or
        ``postgresql.direct.*``) when applicable, falling back to
        ``postgresql.*`` for unset keys. OPTIONS (sslmode etc.) is unchanged.
        """
        conn_params = super().get_connection_params()

        prefix = "postgresql"
        if self.alias.startswith("replica_"):
            prefix = f"postgresql.read_replicas.{self.alias.removeprefix('replica_')}"
        elif self.alias == DIRECT_DB_ALIAS:
            prefix = "postgresql.direct"

        for setting in ("host", "port", "user", "password"):
            conn_params[setting] = CONFIG.refresh(f"{prefix}.{setting}")
            if conn_params[setting] is None and prefix != "postgresql":
                conn_params[setting] = CONFIG.refresh(f"postgresql.{setting}")

        return conn_params
