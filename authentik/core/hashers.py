"""Password hashers"""

from django.contrib.auth.hashers import Argon2PasswordHasher

HASHER_ARGON2ID = "authentik.core.hashers.Argon2idPasswordHasher"
HASHER_PBKDF2 = "django.contrib.auth.hashers.PBKDF2PasswordHasher"


class Argon2idPasswordHasher(Argon2PasswordHasher):
    """Argon2id, tuned for authentik's server.

    Django's defaults (100 MiB, 8 lanes) cost more CPU per login than PBKDF2 and let a GPU
    run the lanes in parallel. One lane keeps the CPU cost per login below PBKDF2's. A GPU
    can't share the memory between guesses, so the memory is what makes each of an
    attacker's guesses expensive. Every concurrent login holds `memory_cost` while it
    hashes.

    The algorithm stays `argon2`, so hashes made with other parameters still verify and
    are rehashed with these on the next successful login.

    `scripts/benchmark_password_hashers.py` compares these parameters with PBKDF2.
    """

    time_cost = 2
    memory_cost = 65536  # KiB
    parallelism = 1


def password_hashers(fips: bool) -> list[str]:
    """`PASSWORD_HASHERS`: the first hashes new passwords, and existing hashes are rehashed
    with it on the next successful login. The rest remain so existing hashes still verify.

    Argon2 isn't FIPS-approved, and argon2-cffi doesn't go through OpenSSL, so FIPS mode
    wouldn't stop it. In FIPS mode, Argon2 hashes are rehashed with PBKDF2 instead."""
    preferred = [HASHER_PBKDF2, HASHER_ARGON2ID] if fips else [HASHER_ARGON2ID, HASHER_PBKDF2]
    return [
        *preferred,
        "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
        "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
        "django.contrib.auth.hashers.ScryptPasswordHasher",
    ]
