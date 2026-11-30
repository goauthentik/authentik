"""Stop storing refresh tokens in plaintext.

New tokens no longer write the plaintext `token` column (see `RefreshToken.legacy_token`). This
migration hashes the tokens which only have a plaintext (issued before refresh tokens were
hashed, and not refreshed since), and clears the plaintext of every token.

The previous version keeps working with the plaintext cleared, both during a rolling upgrade
and after a rollback: it looks tokens up by their hash first, and never looks up a missing token
(which would match every token without a plaintext). Instances still running it write the
plaintext of the tokens they issue during a rolling upgrade, along with the hash. When one of
those is issued after this migration has passed it, it keeps its plaintext until it is rotated
(`RefreshToken.consume` clears it) or the column is dropped in a future release.

The tokens are updated in batches, in order of their ID, each committed on its own, so that no
batch holds its row locks for long, and instances still running the previous version can keep
refreshing tokens meanwhile. The migration is idempotent, so if it is interrupted, running it
again continues where it stopped.
"""

from django.db import migrations

BATCH_SIZE = 10_000


def clear_plaintext(apps, schema_editor):
    last_id = 0
    with schema_editor.connection.cursor() as cursor:
        while True:
            # Batches advance by ID rather than until a batch comes back short: a token of a
            # batch may be deleted concurrently, so that the batch updates fewer tokens even
            # though more remain
            cursor.execute(
                """
                SELECT id FROM authentik_providers_oauth2_refreshtoken
                WHERE id > %s AND token IS NOT NULL
                ORDER BY id
                LIMIT %s
                """,
                [last_id, BATCH_SIZE],
            )
            ids = [row[0] for row in cursor.fetchall()]
            if not ids:
                break
            # Hashed like `hash_refresh_token`: SHA-256 of the UTF-8 token, as lowercase hex
            cursor.execute(
                """
                UPDATE authentik_providers_oauth2_refreshtoken
                SET
                    token_hash = COALESCE(
                        token_hash, encode(sha256(convert_to(token, 'UTF8')), 'hex')
                    ),
                    token = NULL
                WHERE id = ANY(%s) AND token IS NOT NULL
                """,
                [ids],
            )
            last_id = ids[-1]


class Migration(migrations.Migration):
    # Commit every batch on its own, see above
    atomic = False

    dependencies = [
        ("authentik_providers_oauth2", "0040_accesstoken_family"),
    ]

    operations = [
        migrations.RunPython(clear_plaintext, migrations.RunPython.noop),
    ]
