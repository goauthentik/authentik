"""Kerberos provider API URLs"""

from authentik.enterprise.providers.kerberos.api import (
    KerberosOutpostConfigViewSet,
    KerberosProviderViewSet,
)

api_urlpatterns = [
    ("outposts/kerberos", KerberosOutpostConfigViewSet, "kerberosprovideroutpost"),
    ("providers/kerberos", KerberosProviderViewSet),
]
