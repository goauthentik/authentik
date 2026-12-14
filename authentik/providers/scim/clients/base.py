"""SCIM Client"""

from typing import Any

from django.core.cache import cache
from django.http import HttpResponseBadRequest, HttpResponseNotFound
from django.utils.http import urlencode
from msgspec.json import Encoder as JSONEncoder
from pydantic import BaseModel, ValidationError
from requests import JSONDecodeError, RequestException, Session
lazy from django.db.models import Model

from authentik.lib.sync.outgoing import (
    HTTP_CONFLICT,
    HTTP_NO_CONTENT,
    HTTP_SERVICE_UNAVAILABLE,
    HTTP_TOO_MANY_REQUESTS,
)
from authentik.lib.sync.outgoing.base import SAFE_METHODS, BaseOutgoingSyncClient
from authentik.lib.sync.outgoing.exceptions import (
    DryRunRejected,
    NotFoundSyncException,
    ObjectExistsSyncException,
    TransientSyncException,
)
from authentik.lib.utils.http import get_http_session
from authentik.providers.scim.clients.exceptions import SCIMRequestException
from authentik.providers.scim.clients.schema import ServiceProviderConfiguration
from authentik.providers.scim.models import SCIMCompatibilityMode, SCIMProvider

# https://docs.aws.amazon.com/singlesignon/latest/developerguide/listusers.html
AWS_MAX_RESULTS_PER_PAGE = 100


class SCIMClient[TModel: Model, TConnection: Model, TSchema: BaseModel](
    BaseOutgoingSyncClient[TModel, TConnection, TSchema, SCIMProvider]
):
    """SCIM Client"""

    base_url: str

    _session: Session
    _config: ServiceProviderConfiguration

    can_discover = True

    def __init__(self, provider: SCIMProvider):
        super().__init__(provider)
        self._json_encoder = JSONEncoder(order="deterministic")
        self._session = get_http_session()
        self._session.verify = provider.verify_certificates
        self.provider = provider
        self.auth = provider.scim_auth()
        # Remove trailing slashes as we assume the URL doesn't have any
        base_url = provider.url
        if base_url.endswith("/"):
            base_url = base_url[:-1]
        self.base_url = base_url
        self._config = self.get_service_provider_config()

    def _request(self, method: str, path: str, **kwargs) -> dict:
        """Wrapper to send a request to the full URL"""
        if self.provider.dry_run and method.upper() not in SAFE_METHODS:
            raise DryRunRejected(f"{self.base_url}{path}", method, body=kwargs.get("json"))
        try:
            response = self._session.request(
                method,
                f"{self.base_url}{path}",
                **kwargs,
                auth=self.auth,
                headers={
                    "Accept": "application/scim+json",
                    "Content-Type": "application/scim+json",
                },
            )
        except RequestException as exc:
            raise SCIMRequestException(message="Failed to send request") from exc
        self.logger.debug("scim request", path=path, method=method, **kwargs)
        if response.status_code >= HttpResponseBadRequest.status_code:
            if response.status_code == HttpResponseNotFound.status_code:
                raise NotFoundSyncException(response)
            if response.status_code in [HTTP_TOO_MANY_REQUESTS, HTTP_SERVICE_UNAVAILABLE]:
                raise TransientSyncException()
            if response.status_code == HTTP_CONFLICT:
                raise ObjectExistsSyncException(response)
            self.logger.warning(
                "Failed to send SCIM request", path=path, method=method, response=response.text
            )
            raise SCIMRequestException(response)
        if response.status_code == HTTP_NO_CONTENT:
            return {}
        try:
            return response.json()
        except JSONDecodeError as exc:
            raise SCIMRequestException(message="Failed to decode SCIM response") from exc

    def lower_case_keys(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Lowercase all keys in the dict to ignore casing"""
        return {k.lower(): v for k, v in raw.items()}

    def find_conflicting(self, path: str, attribute: str, value: str) -> dict[str, Any] | None:
        """Find the remote object that a create request conflicted with by its `attribute`, so
        it can be linked. Returns None when the remote system can't be searched or has no
        object with that value."""
        if not self._config.filter.supported:
            return None
        try:
            response = self._request(
                "GET", f"{path}?{urlencode({'filter': f'{attribute} eq "{value}"'})}"
            )
        except (NotFoundSyncException, SCIMRequestException) as exc:
            self.logger.warning("Failed to search for conflicting object", path=path, exc=exc)
            return None
        # A response that isn't a SCIM ListResponse, such as a bare JSON array, can't be matched
        if not isinstance(response, dict):
            return None
        for resource in self.lower_case_keys(response).get("resources", []):
            # Check the value, as remote systems that ignore the filter return other objects too
            remote_value = self.lower_case_keys(resource).get(attribute.lower())
            if str(remote_value).lower() == value.lower():
                return resource
        return None

    def get_service_provider_config(self):
        """Get Service provider config"""
        default_config = ServiceProviderConfiguration.default()
        timeout_seconds = self.provider.service_provider_config_cache_timeout_seconds
        cache_key = f"goauthentik.io/providers/scim/{self.provider.pk}/service_provider_config"

        # Check cache first
        cached_config = cache.get(cache_key) if timeout_seconds > 0 else None
        if cached_config is not None:
            return cached_config

        if self.provider.compatibility_mode in [
            SCIMCompatibilityMode.GITLAB,
            SCIMCompatibilityMode.VCENTER,
        ]:
            return default_config

        # Attempt to fetch from remote
        path = "/ServiceProviderConfig"
        if self.provider.compatibility_mode == SCIMCompatibilityMode.SALESFORCE:
            path = "/ServiceProviderConfigs"

        try:
            config = ServiceProviderConfiguration.model_validate(self._request("GET", path))
            if self.provider.compatibility_mode == SCIMCompatibilityMode.SLACK:
                config.filter.supported = True
        except (ValidationError, SCIMRequestException, NotFoundSyncException) as exc:
            self.logger.warning(
                "failed to get ServiceProviderConfig, using default",
                exc=exc,
            )
            config = default_config

        # Cache the config (either successfully fetched or default)
        if timeout_seconds > 0:
            cache.set(cache_key, config, timeout_seconds)
        else:
            cache.delete(cache_key)
        return config

    def paginate_resources(self, path: str):
        if self.provider.compatibility_mode == SCIMCompatibilityMode.AWS:
            yield from self.paginate_resources_aws(path, count=AWS_MAX_RESULTS_PER_PAGE)
            return
        start_index = 1
        while True:
            response: dict[str, Any] = self.lower_case_keys(
                self._request(
                    "GET",
                    path,
                    params={"count": self.provider.sync_page_size, "startIndex": start_index},
                )
            )
            total_items = int(response["totalresults"])
            start_index += int(response["itemsperpage"])
            resources = response.get("resources", [])
            if not resources:
                break
            yield from response["resources"]
            if start_index >= total_items:
                break

    def paginate_resources_aws(self, path: str, **params):
        """AWS IAM Identity Center ignores `startIndex` and only supports cursor-based pagination:
        the first request must contain an empty `cursor`, every following one the `nextCursor` of
        the previous response. The last page has no `nextCursor`. At most 100 results are
        returned per page."""
        cursor = ""
        while True:
            response: dict[str, Any] = self.lower_case_keys(
                self._request("GET", path, params={"cursor": cursor, **params})
            )
            yield from response.get("resources", [])
            cursor = response.get("nextcursor")
            if not cursor:
                break
