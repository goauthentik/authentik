import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("authentik_crypto", "0006_certificatekeypair_cert_expiry_and_more"),
        ("authentik_providers_oauth2", "0040_accesstoken_family"),
    ]

    operations = [
        migrations.AddField(
            model_name="oauth2provider",
            name="secondary_signing_key",
            field=models.ForeignKey(
                blank=True,
                help_text=(
                    "Additional key published in JWKS and accepted for verification during "
                    "key rotation. New tokens are still signed exclusively with the signing key."
                ),
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="oauth2provider_secondary_signing_key_set",
                to="authentik_crypto.certificatekeypair",
                verbose_name="Secondary Signing Key",
            ),
        ),
    ]
