from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("authentik_requests", "0002_grantrequest_agent_owner"),
    ]

    operations = [
        migrations.AddField(
            model_name="requestrulebinding",
            name="granted_non_expiring",
            field=models.BooleanField(
                default=False,
                help_text=(
                    "When enabled, grants approved against this binding do not expire and last "
                    "until they are revoked. The maximum granted expiry does not apply to them."
                ),
            ),
        ),
        migrations.AddField(
            model_name="grantrequest",
            name="requested_non_expiring",
            field=models.BooleanField(default=False),
        ),
    ]
