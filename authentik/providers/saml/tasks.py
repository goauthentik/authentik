"""SAML Provider tasks"""

import requests
from django.contrib.auth import get_user_model
from django.utils.translation import gettext_lazy as _
from dramatiq.actor import actor
from lxml.etree import XMLSyntaxError  # nosec
from structlog.stdlib import get_logger

from authentik.common.saml.metadata import MetadataFetchError, fetch_metadata
from authentik.common.saml.parsers.logout_request import LogoutRequest
from authentik.events.models import Event, EventAction
from authentik.providers.saml.models import SAMLProvider
from authentik.providers.saml.processors.logout_request import LogoutRequestProcessor
from authentik.providers.saml.processors.logout_response_processor import LogoutResponseProcessor
from authentik.providers.saml.processors.metadata_parser import ServiceProviderMetadataParser
from authentik.tasks.middleware import CurrentTask

LOGGER = get_logger()
User = get_user_model()


@actor(description="Send SAML LogoutRequest to a Service Provider")
def send_saml_logout_request(
    provider_pk: int,
    sls_url: str,
    name_id: str,
    name_id_format: str,
    session_index: str,
    issuer: str,
):
    """Send SAML LogoutRequest to a Service Provider using session data"""
    provider = SAMLProvider.objects.filter(pk=provider_pk).first()
    if not provider:
        LOGGER.error(
            "Provider not found for SAML logout request",
            provider_pk=provider_pk,
            session_index=session_index,
        )
        return False

    LOGGER.debug(
        "Sending SAML logout request",
        provider=provider.name,
        session_index=session_index,
    )

    # Note: We don't need the user object for the logout request itself
    processor = LogoutRequestProcessor(
        provider=provider,
        user=None,
        destination=sls_url,
        name_id=name_id,
        name_id_format=name_id_format,
        session_index=session_index,
        issuer=issuer,
    )

    return send_post_logout_request(provider, processor)


def send_post_logout_request(provider: SAMLProvider, processor: LogoutRequestProcessor) -> bool:
    """Send LogoutRequest using POST binding"""
    encoded_request = processor.encode_post()

    form_data = {
        "SAMLRequest": encoded_request,
    }

    if processor.relay_state:
        form_data["RelayState"] = processor.relay_state

    response = requests.post(
        provider.sls_url,
        data=form_data,
        timeout=10,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
        },
        allow_redirects=True,
    )
    response.raise_for_status()

    LOGGER.debug(
        "Sent POST logout request",
        provider=provider,
        status_code=response.status_code,
    )

    return True


@actor(description="Send SAML LogoutResponse to a Service Provider (backchannel)")
def send_saml_logout_response(
    provider_pk: int,
    sls_url: str,
    logout_request_id: str | None = None,
    relay_state: str | None = None,
    issuer: str | None = None,
):
    """Send SAML LogoutResponse to a Service Provider using backchannel (server-to-server)"""
    provider = SAMLProvider.objects.filter(pk=provider_pk).first()
    if not provider:
        LOGGER.error(
            "Provider not found for SAML logout response",
            provider_pk=provider_pk,
        )
        return False

    LOGGER.debug(
        "Sending backchannel SAML logout response",
        provider=provider.name,
        sls_url=sls_url,
    )

    # Create a minimal LogoutRequest object for the response processor
    # We only need the ID and relay_state for building the response
    logout_request = None
    if logout_request_id:
        logout_request = LogoutRequest()
        logout_request.id = logout_request_id
        logout_request.relay_state = relay_state

    # Build the logout response
    processor = LogoutResponseProcessor(
        provider=provider,
        logout_request=logout_request,
        destination=sls_url,
        relay_state=relay_state,
        issuer=issuer,
    )

    encoded_response = processor.encode_post()

    form_data = {
        "SAMLResponse": encoded_response,
    }

    if relay_state:
        form_data["RelayState"] = relay_state

    # Send the logout response to the SP
    try:
        response = requests.post(
            sls_url,
            data=form_data,
            timeout=10,
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
            },
            allow_redirects=True,
        )
        response.raise_for_status()

        LOGGER.info(
            "Successfully sent backchannel logout response to SP",
            provider=provider.name,
            sls_url=sls_url,
            status_code=response.status_code,
        )
        return True

    except requests.exceptions.RequestException as exc:
        LOGGER.warning(
            "Failed to send backchannel logout response to SP",
            provider=provider.name,
            sls_url=sls_url,
            error=str(exc),
        )
        Event.new(
            EventAction.CONFIGURATION_ERROR,
            provider=provider,
            message=f"Backchannel logout response failed: {str(exc)}",
        ).save()
        return False


def _provider_state(provider: SAMLProvider) -> tuple:
    """Everything a metadata update can change, so an unchanged update is not saved."""
    rings = tuple(
        None
        if ring is None
        else tuple(b.keypair.certificate_data.strip() for b in ring.ordered_bindings())
        for ring in (provider.verification_kp_ring, provider.encryption_kp_ring)
    )
    return (
        provider.acs_url,
        provider.sls_url,
        provider.audience,
        provider.sp_binding,
        provider.sls_binding,
        provider.encryption_algorithm,
        provider.default_name_id_policy,
        provider.verification_kp_ring_id,
        provider.encryption_kp_ring_id,
        rings,
    )


@actor(description=_("Update SAML providers' settings from their metadata URL."))
def update_saml_provider_metadata(provider_pk: str | None = None):
    """Re-fetch the Service Provider metadata of providers with a metadata URL and apply any
    changes. Updates a single provider when `provider_pk` is given, otherwise all."""
    self = CurrentTask.get_task()
    providers = SAMLProvider.objects.filter(metadata_periodic_update=True).exclude(metadata_url="")
    if provider_pk is not None:
        providers = providers.filter(pk=provider_pk)
        if not providers.exists():
            self.info(f"Provider {provider_pk} not found or has no metadata URL, skipping.")
            return
    for provider in providers:
        try:
            raw_metadata = fetch_metadata(provider.metadata_url)
            metadata = ServiceProviderMetadataParser(
                signing_certificate=provider.metadata_trust_kp,
                accept_published_certs=provider.metadata_accept_published_certs,
            ).parse(raw_metadata)
        except (MetadataFetchError, ValueError, KeyError, XMLSyntaxError) as exc:
            LOGGER.warning("Failed to update provider from metadata", provider=provider, exc=exc)
            self.warning(f"Failed to update provider {provider.name} from metadata: {exc}")
            Event.new(
                EventAction.CONFIGURATION_ERROR,
                provider=provider,
                message=f"Failed to update SAML provider from metadata URL: {exc}",
            ).save()
            continue
        before = _provider_state(provider)
        metadata.apply_to_provider(provider, create_missing_rings=True)
        if _provider_state(provider) == before:
            self.info(f"Metadata for provider {provider.name} is unchanged.")
            continue
        provider.save()
        self.info(f"Updated provider {provider.name} from metadata.")
