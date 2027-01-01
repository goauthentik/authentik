# Vendored from types-defusedxml 0.7.0.20260504 (defusedxml-stubs/__init__.pyi). Changes:
# - add the deprecated `defuse_stdlib()`, still shipped by defusedxml
# Keep in sync when bumping; see typings/README.md
from .common import (
    DefusedXmlException as DefusedXmlException,
    DTDForbidden as DTDForbidden,
    EntitiesForbidden as EntitiesForbidden,
    ExternalReferenceForbidden as ExternalReferenceForbidden,
    NotSupportedError as NotSupportedError,
)

def defuse_stdlib() -> dict[object, object]: ...

__all__ = ["DefusedXmlException", "DTDForbidden", "EntitiesForbidden", "ExternalReferenceForbidden", "NotSupportedError"]
