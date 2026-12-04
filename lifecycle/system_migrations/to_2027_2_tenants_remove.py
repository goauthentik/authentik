from lifecycle.migrate import BaseMigration

SQL_STATEMENT = """
ALTER TABLE IF EXISTS authentik_tasks_task DROP COLUMN IF EXISTS tenant_id;
DROP TABLE IF EXISTS authentik_tenants_domain, authentik_tenants_tenant;
DELETE FROM django_migrations WHERE app = 'authentik_tenants';
DELETE FROM django_migrations WHERE app = 'authentik_tasks' AND name = '0009_remove_task_tenant';
"""


class Migration(BaseMigration):
    def needs_migration(self) -> bool:
        self.cur.execute(
            "SELECT 1 FROM information_schema.tables "
            "WHERE table_schema = current_schema() AND table_name = 'authentik_tenants_tenant';"
        )
        return bool(self.cur.rowcount)

    def run(self):
        self.cur.execute(SQL_STATEMENT)
        self.con.commit()
