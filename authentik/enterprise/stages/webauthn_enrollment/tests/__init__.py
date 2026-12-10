"""Delegated WebAuthn enrollment tests"""

from unittest.mock import PropertyMock, patch


def license_patch(valid: bool = True):
    """Treat the enterprise license as valid, or as invalid"""
    return patch(
        "authentik.enterprise.models.LicenseUsageStatus.is_valid",
        new_callable=PropertyMock,
        return_value=valid,
    )
