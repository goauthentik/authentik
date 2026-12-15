from authentik.lib.config import CONFIG
from lifecycle.migrate import BaseMigration

SQL_STATEMENT = """
ALTER TABLE IF EXISTS authentik_tasks_task DROP COLUMN IF EXISTS tenant_id;
DROP TABLE IF EXISTS authentik_tenants_domain, authentik_tenants_tenant;
DELETE FROM django_migrations WHERE app = 'authentik_tenants';
"""


class Migration(BaseMigration):
    def needs_migration(self) -> bool:
        self.cur.execute(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = current_schema() AND table_name = 'authentik_tenants_tenant';"
        )
        return bool(self.cur.rowcount)

    def run(self):
        if CONFIG.get("tenants.acknowledge_removal") is not None:
            message = (
                "This upgrade deletes the tenant tables, which are needed to extract additional "
                "tenants. Extract any remaining tenants, then remove "
                "AUTHENTIK_TENANTS__ACKNOWLEDGE_REMOVAL to continue. See "
                "https://docs.goauthentik.io/releases/2027.2/#tenant-tables-are-deleted"
            )
            self.log.error(message)
            raise RuntimeError(message)
        self.cur.execute(SQL_STATEMENT)
        self.con.commit()
