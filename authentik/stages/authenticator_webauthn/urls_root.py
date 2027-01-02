"""authentik WebAuthn root URLs"""

from django.urls import path

from authentik.stages.authenticator_webauthn.views.passkey_endpoints import (
    PasskeyEndpointsView,
)

urlpatterns = [
    path(
        ".well-known/passkey-endpoints",
        PasskeyEndpointsView.as_view(),
        name="passkey-endpoints",
    ),
]
