from django.db import models
from django.templatetags.static import static
from django.utils.translation import gettext_lazy as _
from rest_framework.serializers import Serializer

from authentik.crypto.models import CertificateKeyPair
from authentik.endpoints.models import Connector
from authentik.lib.models import SimpleThroughModel
lazy from authentik.enterprise.endpoints.connectors.applivery.api import (
    AppliveryConnectorSerializer,
)
lazy from authentik.enterprise.endpoints.connectors.applivery.controller import (
    AppliveryController,
)
lazy from authentik.enterprise.endpoints.connectors.applivery.stage import AppliveryStageView


class AppliveryConnector(Connector):
    """Ingest device data and compliance checks from Applivery UEM."""

    url = models.URLField(
        default="https://api.applivery.io/v1",
        help_text=_("Base URL of the Applivery API."),
    )
    organization_id = models.TextField(
        help_text=_("Applivery Organization ID to synchronize devices from."),
    )
    token = models.TextField(
        help_text=_("Applivery Service Account token."),
    )
    headers_mapping = models.ForeignKey(
        "authentik_events.NotificationWebhookMapping",
        on_delete=models.SET_DEFAULT,
        null=True,
        blank=True,
        default=None,
        related_name="+",
        help_text=_(
            "Configure additional headers to be sent. "
            "Mapping should return a dictionary of key-value pairs."
        ),
    )

    map_users = models.BooleanField(default=True)
    map_segments_access_group = models.BooleanField(default=False)
    include_raw_payload = models.BooleanField(
        default=False,
        help_text=_(
            "Store Applivery's raw platform payload in device facts. Increases snapshot size "
            "significantly; enable only for debugging."
        ),
    )

    certificate_authorities = models.ManyToManyField(
        CertificateKeyPair,
        default=None,
        blank=True,
        help_text=_(
            "Certificate authorities which issue device certificates delivered by Applivery's "
            "SCEP Certificate Providers, used by the endpoint stage to validate certificates. "
            "This option has a higher priority than the `client_certificate` option on `Brand`."
        ),
        through="AppliveryConnectorCertificateAuthority",
    )

    @property
    def icon_url(self) -> str:
        return static("authentik/connectors/applivery.svg")

    @property
    def serializer(self) -> type[Serializer]:
        return AppliveryConnectorSerializer

    @property
    def controller(self) -> type[AppliveryController]:
        return AppliveryController

    @property
    def component(self) -> str:
        return "ak-endpoints-connector-applivery-form"

    @property
    def stage(self):
        return AppliveryStageView

    class Meta:
        verbose_name = _("Applivery Connector")
        verbose_name_plural = _("Applivery Connectors")


class AppliveryConnectorCertificateAuthority(SimpleThroughModel):
    connector = models.ForeignKey(AppliveryConnector, on_delete=models.CASCADE)
    certificate_key_pair = models.ForeignKey(CertificateKeyPair, on_delete=models.CASCADE)

    class Meta:
        unique_together = (("connector", "certificate_key_pair"),)
        verbose_name = _("Applivery Connector Certificate Authority")
        verbose_name_plural = _("Applivery Connector Certificate Authorities")

    def __str__(self) -> str:
        return (
            "AppliveryConnectorCertificateAuthority for AppliveryConnector "
            f"{self.connector_id} and CertificateKeyPair {self.certificate_key_pair_id}."
        )
