# Content types are convoluted. Instead of trying to do it ourselves in SQL, we let django do it.

from django.apps.registry import Apps
from django.db import migrations
from django.db.backends.base.schema import BaseDatabaseSchemaEditor


def delete_tenants_content_types(apps: Apps, schema_editor: BaseDatabaseSchemaEditor):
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
