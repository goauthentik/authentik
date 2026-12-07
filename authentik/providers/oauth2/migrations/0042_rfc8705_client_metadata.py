from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("authentik_providers_oauth2", "0041_certificate_bound_client_credentials")]

    operations = [
        migrations.AddField(
            model_name="oauth2provider",
            name="mtls_trusted_cas",
            field=models.ManyToManyField(
                to="authentik_crypto.certificatekeypair", blank=True, related_name="+"
            ),
        ),
        migrations.RenameField(
            model_name="oauth2provider",
            old_name="bind_client_credentials_to_certificate",
            new_name="tls_client_certificate_bound_access_tokens",
        ),
        migrations.AddField(
            model_name="oauth2provider",
            name="mtls_client_metadata",
            field=models.JSONField(default=dict, blank=True),
        ),
        migrations.AddField(
            model_name="refreshtoken",
            name="certificate_thumbprint",
            field=models.CharField(max_length=43, null=True, editable=False),
        ),
    ]
