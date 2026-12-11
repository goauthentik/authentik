"""Kerberos Source test utils"""

import os
from copy import deepcopy
from time import sleep

from k5test import realm
from rest_framework.test import APITestCase


class KerberosTestCase(APITestCase):
    """Kerberos Test Case"""

    @classmethod
    def setUpClass(cls):
        # k5test binds ports portbase to portbase + 9, and each pytest-xdist worker starts its own
        # KDC. Sharing the default portbase makes the second KDC fail to start, so give every
        # worker its own range.
        worker = int(os.environ.get("PYTEST_XDIST_WORKER", "gw0").removeprefix("gw"))
        cls.realm = realm.K5Realm(start_kadmind=True, portbase=61000 + worker * 10)

        cls.realm.http_princ = f"HTTP/testserver@{cls.realm.realm}"
        cls.realm.http_keytab = os.path.join(cls.realm.tmpdir, "http_keytab")
        cls.realm.addprinc(cls.realm.http_princ)
        cls.realm.extract_keytab(cls.realm.http_princ, cls.realm.http_keytab)

        cls._saved_env = deepcopy(os.environ)
        for k, v in cls.realm.env.items():
            os.environ[k] = v
        # Wait for everything to start correctly
        # Otherwise leads to flaky tests
        sleep(5)

    @classmethod
    def tearDownClass(cls):
        cls.realm.stop()
        del cls.realm

        for k in deepcopy(os.environ):
            if k in cls._saved_env:
                os.environ[k] = cls._saved_env[k]
            else:
                del os.environ[k]
        cls._saved_env = None
