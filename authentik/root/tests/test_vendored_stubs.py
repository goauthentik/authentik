"""Tests for the vendored stub overrides in typings/"""

import re
from importlib.metadata import files as installed_files
from importlib.metadata import version
from pathlib import Path
from unittest import skipUnless

from django.test import SimpleTestCase

TYPINGS_DIR = Path(__file__).resolve().parents[3] / "typings"

# Each vendored directory is a partial stub package for an installed distribution
PACKAGE_FOR = {
    "django-stubs": "django-types",
    "rest_framework-stubs": "djangorestframework-types",
    "defusedxml-stubs": "types-defusedxml",
    "jwcrypto-stubs": "types-jwcrypto",
}

HEADER = re.compile(
    r"^# Vendored from (?P<package>[\w.-]+) (?P<version>[\w.]+) \((?P<module>[\w./-]+)\)\."
)


def headers():
    for stub in sorted(TYPINGS_DIR.rglob("*.pyi")):
        match = HEADER.match(stub.read_text().splitlines()[0])
        yield stub, match


@skipUnless(TYPINGS_DIR.exists(), "Requires the repository checkout")
class TestVendoredStubs(SimpleTestCase):
    """A vendored stub silently goes stale when its package is bumped, because ty keeps
    reading the copy here instead of the new one"""

    def test_every_stub_has_a_vendored_header(self):
        """Every vendored stub records where it came from, so it can be re-synced"""
        stubs = sorted(TYPINGS_DIR.rglob("*.pyi"))
        self.assertTrue(stubs, "no vendored stubs found")
        self.assertEqual(
            [str(s.relative_to(TYPINGS_DIR.parent)) for s, m in headers() if m is None],
            [],
        )

    def test_vendored_stub_matches_installed_package(self):
        """Re-copy and re-apply the documented changes when a package is bumped"""
        stale = []
        for stub, match in headers():
            if match is None:
                continue
            package, recorded = match.group("package"), match.group("version")
            directory = stub.relative_to(TYPINGS_DIR).parts[0]
            self.assertEqual(
                package,
                PACKAGE_FOR[directory],
                f"{stub.name} is vendored from the wrong distribution",
            )
            installed = version(package)
            if installed != recorded:
                stale.append(
                    f"{stub.relative_to(TYPINGS_DIR.parent)}: vendored from {package} "
                    f"{recorded}, but {installed} is installed"
                )
        self.assertEqual(stale, [])

    def test_vendored_stub_still_differs_from_installed(self):
        """A copy that no longer differs from the installed module should be deleted, so
        ty falls back to the package"""
        unchanged = []
        for stub, match in headers():
            if match is None:
                continue
            module = match.group("module")
            for entry in installed_files(match.group("package")) or ():
                if str(entry).replace("\\", "/").endswith(module):
                    if entry.read_text() == stub.read_text():
                        unchanged.append(str(stub.relative_to(TYPINGS_DIR.parent)))
                    break
        self.assertEqual(unchanged, [])
