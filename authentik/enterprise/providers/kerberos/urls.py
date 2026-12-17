"""Kerberos provider API URLs"""

from authentik.enterprise.providers.kerberos.api import (
    KerberosOutpostConfigViewSet,
    KerberosProviderViewSet,
    KerberosServiceViewSet,
)

api_urlpatterns = [
    ("outposts/kerberos", KerberosOutpostConfigViewSet, "kerberosprovideroutpost"),
    ("providers/kerberos", KerberosProviderViewSet),
    ("providers/kerberos_services", KerberosServiceViewSet),
]
