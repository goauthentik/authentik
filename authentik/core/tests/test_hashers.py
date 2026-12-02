"""Password hasher tests"""

from django.contrib.auth.hashers import (
    Argon2PasswordHasher,
    PBKDF2PasswordHasher,
    get_hasher,
    identify_hasher,
)
from django.test import TestCase, override_settings

from authentik.core.hashers import (
    HASHER_ARGON2ID,
    HASHER_PBKDF2,
    Argon2idPasswordHasher,
    password_hashers,
)
from authentik.core.tests.utils import create_test_user
from authentik.stages.password.models import PasswordDevice


class TestHashers(TestCase):
    """Password hasher tests"""

    def setUp(self):
        self.user = create_test_user()

    def store(self, encoded: str) -> PasswordDevice:
        PasswordDevice.objects.filter(user=self.user).update(password=encoded)
        return PasswordDevice.objects.get(user=self.user)

    def stored(self) -> str:
        return PasswordDevice.objects.get(user=self.user).password

    def test_default_is_argon2id(self):
        """New passwords use argon2id with authentik's parameters"""
        hasher = get_hasher("default")
        self.assertIsInstance(hasher, Argon2idPasswordHasher)
        params = hasher.decode(hasher.encode("password", hasher.salt()))["params"]
        self.assertEqual(params.type.name, "ID")
        self.assertEqual(params.memory_cost, Argon2idPasswordHasher.memory_cost)
        self.assertEqual(params.time_cost, Argon2idPasswordHasher.time_cost)
        self.assertEqual(params.parallelism, Argon2idPasswordHasher.parallelism)

    def test_fips_prefers_pbkdf2(self):
        """FIPS mode hashes with PBKDF2, and both verify either way"""
        self.assertEqual(password_hashers(fips=True)[0], HASHER_PBKDF2)
        self.assertEqual(password_hashers(fips=False)[0], HASHER_ARGON2ID)
        for fips in (True, False):
            self.assertIn(HASHER_PBKDF2, password_hashers(fips=fips))
            self.assertIn(HASHER_ARGON2ID, password_hashers(fips=fips))

    def test_pbkdf2_upgraded_on_login(self):
        """A current PBKDF2 hash is rehashed with argon2id on a successful login"""
        hasher = PBKDF2PasswordHasher()
        device = self.store(hasher.encode("initial", hasher.salt()))

        self.assertTrue(device.check_password("initial"))

        self.assertIsInstance(identify_hasher(self.stored()), Argon2idPasswordHasher)
        self.assertTrue(PasswordDevice.objects.get(user=self.user).check_password("initial"))

    def test_django_argon2_parameters_upgraded_on_login(self):
        """An argon2 hash with Django's parameters is rehashed with authentik's"""
        hasher = Argon2PasswordHasher()
        old_hash = hasher.encode("initial", hasher.salt())
        device = self.store(old_hash)

        self.assertTrue(device.check_password("initial"))

        new_hash = self.stored()
        self.assertNotEqual(new_hash, old_hash)
        self.assertFalse(get_hasher("default").must_update(new_hash))

    def test_wrong_password_not_upgraded(self):
        """A failed login keeps the stored hash"""
        hasher = PBKDF2PasswordHasher()
        old_hash = hasher.encode("initial", hasher.salt())
        device = self.store(old_hash)

        self.assertFalse(device.check_password("wrong"))

        self.assertEqual(self.stored(), old_hash)

    def test_fips_rehashes_argon2_with_pbkdf2(self):
        """Turning FIPS mode on moves argon2 hashes to PBKDF2 on the next login"""
        hasher = Argon2idPasswordHasher()
        device = self.store(hasher.encode("initial", hasher.salt()))

        with override_settings(PASSWORD_HASHERS=password_hashers(fips=True)):
            self.assertTrue(device.check_password("initial"))
            self.assertIsInstance(identify_hasher(self.stored()), PBKDF2PasswordHasher)
