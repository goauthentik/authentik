import django.utils.timezone
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("authentik_blueprints", "0003_alter_blueprintinstance_name"),
    ]

    operations = [
        migrations.AlterField(
            model_name="blueprintinstance",
            name="last_applied",
            field=models.DateTimeField(default=django.utils.timezone.now, editable=False),
        ),
    ]
