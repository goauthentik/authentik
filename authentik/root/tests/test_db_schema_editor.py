from django.db import ProgrammingError, connection, transaction
from django.test import TestCase
from pgtrigger.compiler import Trigger, UpsertTriggerSql

from authentik.lib.config import CONFIG


class TestDatabaseSchemaEditor(TestCase):
    def setUp(self):
        self.trigger = Trigger(
            name="test",
            sql=UpsertTriggerSql(
                func="RETURN NEW;",
                operation="INSERT",
                pgid="pgtrigger_test_8f3a1",
                table="test_table",
                when="BEFORE",
            ),
        )

    @CONFIG.patch("postgresql.default_schema", "public")
    def test_public_schema(self):
        """With the public schema, trigger SQL is executed unchanged"""
        with connection.schema_editor(collect_sql=True) as editor:
            editor.execute(self.trigger.install_sql, params=None)
        self.assertEqual(editor.collected_sql, [self.trigger.install_sql])

    @CONFIG.patch("postgresql.default_schema", "authentik")
    def test_custom_schema(self):
        """With a custom schema, trigger SQL creates and calls the helper function in that schema"""
        with connection.schema_editor(collect_sql=True) as editor:
            editor.execute(self.trigger.install_sql, params=None)
        sql = editor.collected_sql[0]
        self.assertNotIn('"public"._pgtrigger_should_ignore', sql)
        self.assertEqual(sql.count('"authentik"._pgtrigger_should_ignore'), 2)

    @CONFIG.patch("postgresql.default_schema", "test_e3de7180")
    def test_install_without_privileges_on_public(self):
        """A role that can't create objects in `public` can install triggers into its own schema"""
        with connection.cursor() as cursor:
            cursor.execute("CREATE ROLE test_e3de7180")
            cursor.execute("CREATE SCHEMA test_e3de7180 AUTHORIZATION test_e3de7180")
            cursor.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
            cursor.execute("SET LOCAL ROLE test_e3de7180")
            cursor.execute("SET LOCAL search_path = test_e3de7180")
            cursor.execute("CREATE TABLE test_table (id integer)")

            with (
                self.assertRaisesMessage(ProgrammingError, "permission denied for schema public"),
                transaction.atomic(),
            ):
                cursor.execute(self.trigger.install_sql, params=None)
            with connection.schema_editor() as editor:
                editor.execute(self.trigger.install_sql, params=None)
            cursor.execute("INSERT INTO test_table VALUES (1)")
            cursor.execute(
                "SELECT n.nspname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE p.proname = '_pgtrigger_should_ignore'"
            )
            self.assertIn(("test_e3de7180",), cursor.fetchall())
