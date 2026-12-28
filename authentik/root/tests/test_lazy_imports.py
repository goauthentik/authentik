"""Lazy import tests"""

from importlib import import_module
from pkgutil import walk_packages
from types import LazyImportType

from django.test import SimpleTestCase

import authentik


class TestLazyImports(SimpleTestCase):
    """A broken lazy import only fails once the code that uses it runs, or in tools that read
    every module attribute, like pdoc"""

    def test_resolve(self):
        """Every lazy import in every module resolves"""
        failures = []
        for info in walk_packages(authentik.__path__, "authentik."):
            module = import_module(info.name)
            for name, value in vars(module).items():
                if type(value) is not LazyImportType:
                    continue
                try:
                    getattr(module, name)
                except ImportError as exc:
                    failures.append(f"{info.name}.{name}: {exc}")
        self.assertEqual(failures, [])
