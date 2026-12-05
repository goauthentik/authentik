from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def delete_tenants_content_types(apps: Apps, schema_editor: BaseDatabaseSchemaEditor):
    """Delete the content types, and with them the permissions, of the removed tenants app.
    Its tables are dropped by the `to_2027_2_tenants_remove` system migration."""
    ContentType = apps.get_model("contenttypes", "ContentType")
    ContentType.objects.using(schema_editor.connection.alias).filter(
        app_label="authentik_tenants"
    ).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("authentik_admin", "0002_alter_systemsettings_base_url"),
        ("contenttypes", "0002_remove_content_type_name"),
    ]

    operations = [
        migrations.RunPython(delete_tenants_content_types, migrations.RunPython.noop),
    ]
