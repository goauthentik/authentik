"""Password hasher tests"""

from django.contrib.auth.hashers import (
    Argon2PasswordHasher,
    PBKDF2PasswordHasher,
    get_hasher,
    identify_hasher,
)
from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, TestCase, override_settings

from authentik.core.hashers import (
    HASHER_ARGON2ID,
    HASHER_PBKDF2,
    Argon2idPasswordHasher,
    argon2_parameters,
    password_hashers,
)
from authentik.core.tests.utils import create_test_user
from authentik.stages.password.models import PasswordDevice


class TestHasherConfig(SimpleTestCase):
    """Password hashing configuration"""

    def test_algorithm(self):
        """The configured algorithm hashes, and both verify either way"""
        cases = {
            (False, "argon2id"): HASHER_ARGON2ID,
            (False, "pbkdf2"): HASHER_PBKDF2,
            (True, "pbkdf2"): HASHER_PBKDF2,
            (False, "PBKDF2"): HASHER_PBKDF2,
        }
        for (fips, algorithm), expected in cases.items():
            with self.subTest(fips=fips, algorithm=algorithm):
                hashers = password_hashers(fips=fips, algorithm=algorithm)
                self.assertEqual(hashers[0], expected)
                self.assertIn(HASHER_PBKDF2, hashers)
                self.assertIn(HASHER_ARGON2ID, hashers)

    def test_default_is_pbkdf2(self):
        for fips in (False, True):
            with self.subTest(fips=fips):
                self.assertEqual(password_hashers(fips=fips)[0], HASHER_PBKDF2)

    def test_argon2id_refused_with_fips(self):
        """Asking for argon2id in FIPS mode is an error, not silently ignored"""
        with self.assertRaisesMessage(ImproperlyConfigured, "FIPS"):
            password_hashers(fips=True, algorithm="argon2id")

    def test_unknown_algorithm(self):
        """An unknown algorithm is an error"""
        with self.assertRaisesMessage(ImproperlyConfigured, "argon2id, pbkdf2"):
            password_hashers(fips=False, algorithm="bcrypt")

    def test_argon2_minimums(self):
        """Argon2id parameters below OWASP's minimums are refused"""
        self.assertEqual(argon2_parameters(64, 2), (65536, 2))
        self.assertEqual(argon2_parameters(46, 1), (46 * 1024, 1))
        self.assertEqual(argon2_parameters(19, 2), (19 * 1024, 2))
        self.assertEqual(argon2_parameters(7, 10), (7 * 1024, 10))
        for memory_mib, time_cost in ((45, 1), (18, 2), (6, 10), (64, 0)):
            with (
                self.subTest(memory_mib=memory_mib, time_cost=time_cost),
                self.assertRaises(ImproperlyConfigured),
            ):
                argon2_parameters(memory_mib, time_cost)


@override_settings(PASSWORD_HASHERS=password_hashers(fips=False, algorithm="argon2id"))
class TestHashers(TestCase):
    """Password hasher tests"""

    def setUp(self):
        self.user = create_test_user()

    def store(self, encoded: str) -> PasswordDevice:
        PasswordDevice.objects.filter(user=self.user).update(password=encoded)
        return PasswordDevice.objects.get(user=self.user)

    def stored(self) -> str:
        return PasswordDevice.objects.get(user=self.user).password

    def test_opt_in_uses_argon2id(self):
        """After opting in, new passwords use argon2id with authentik's parameters"""
        hasher = get_hasher("default")
        self.assertIsInstance(hasher, Argon2idPasswordHasher)
        params = hasher.decode(hasher.encode("password", hasher.salt()))["params"]
        self.assertEqual(params.type.name, "ID")
        self.assertEqual(params.memory_cost, Argon2idPasswordHasher.memory_cost)
        self.assertEqual(params.time_cost, Argon2idPasswordHasher.time_cost)
        self.assertEqual(params.parallelism, 1)
        self.assertEqual((params.memory_cost, params.time_cost), argon2_parameters(64, 2))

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
        self.assertIsInstance(identify_hasher(new_hash), Argon2idPasswordHasher)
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
