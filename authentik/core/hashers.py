"""Password hashers"""

from django.contrib.auth.hashers import Argon2PasswordHasher
from django.core.exceptions import ImproperlyConfigured

from authentik.lib.config import CONFIG

HASHER_ARGON2ID = "authentik.core.hashers.Argon2idPasswordHasher"
HASHER_PBKDF2 = "django.contrib.auth.hashers.PBKDF2PasswordHasher"

ALGORITHMS = ("auto", "argon2id", "pbkdf2")
# OWASP's minimum Argon2id memory in MiB for each number of passes. More passes beyond
# the last row don't lower the minimum further.
# https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#argon2id
ARGON2_MIN_MEMORY_MIB = {1: 46, 2: 19, 3: 12, 4: 9, 5: 7}


def argon2_parameters(memory_mib: int, time_cost: int) -> tuple[int, int]:
    """Validate the configured Argon2id parameters, returning memory in KiB and passes."""
    if time_cost < 1:
        raise ImproperlyConfigured(
            f"password_hashing.argon2.time_cost must be at least 1, got {time_cost}"
        )
    minimum = ARGON2_MIN_MEMORY_MIB[min(time_cost, max(ARGON2_MIN_MEMORY_MIB))]
    if memory_mib < minimum:
        raise ImproperlyConfigured(
            f"password_hashing.argon2.memory_mib must be at least {minimum} with "
            f"time_cost {time_cost}, got {memory_mib}"
        )
    return memory_mib * 1024, time_cost


_MEMORY_COST, _TIME_COST = argon2_parameters(
    CONFIG.get_int("password_hashing.argon2.memory_mib", 64),
    CONFIG.get_int("password_hashing.argon2.time_cost", 2),
)


class Argon2idPasswordHasher(Argon2PasswordHasher):
    """Argon2id, with the configured memory and passes.

    Django's defaults (100 MiB, 8 lanes) cost more CPU per login than PBKDF2 and let a GPU
    run the lanes in parallel. One lane keeps the CPU cost per login below PBKDF2's. A GPU
    can't share the memory between guesses, so the memory is what makes each of an
    attacker's guesses expensive. Every concurrent login holds `memory_cost` while it
    hashes.

    The algorithm stays `argon2`, so hashes made with other parameters still verify and
    are rehashed with these on the next successful login.

    `scripts/benchmark_password_hashers.py` compares these parameters with PBKDF2.
    """

    time_cost = _TIME_COST
    memory_cost = _MEMORY_COST  # KiB
    parallelism = 1


def password_hashers(fips: bool, algorithm: str = "auto") -> list[str]:
    """`PASSWORD_HASHERS`: the first hashes new passwords, and existing hashes are rehashed
    with it on the next successful login. The rest remain so existing hashes still verify.

    `auto` is Argon2id, or PBKDF2 in FIPS mode. Argon2 isn't FIPS-approved, and
    argon2-cffi doesn't go through OpenSSL, so FIPS mode wouldn't stop it."""
    algorithm = algorithm.lower()
    if algorithm not in ALGORITHMS:
        raise ImproperlyConfigured(
            f"password_hashing.algorithm must be one of {', '.join(ALGORITHMS)}, "
            f"got {algorithm!r}"
        )
    if algorithm == "argon2id" and fips:
        raise ImproperlyConfigured(
            "password_hashing.algorithm argon2id isn't FIPS-approved. Use auto or pbkdf2 "
            "with compliance.fips.enabled."
        )
    use_pbkdf2 = algorithm == "pbkdf2" or (algorithm == "auto" and fips)
    preferred = [HASHER_PBKDF2, HASHER_ARGON2ID] if use_pbkdf2 else [HASHER_ARGON2ID, HASHER_PBKDF2]
    return [
        *preferred,
        "django.contrib.auth.hashers.PBKDF2SHA1PasswordHasher",
        "django.contrib.auth.hashers.BCryptSHA256PasswordHasher",
        "django.contrib.auth.hashers.ScryptPasswordHasher",
    ]
