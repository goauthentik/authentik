from typing import TYPE_CHECKING, Any  # noqa: TID251

from django.db.models import Model
from django.http import HttpResponseBadRequest, HttpResponseNotFound
from google.auth.exceptions import GoogleAuthError, TransportError
from googleapiclient.discovery import build
from googleapiclient.errors import Error, HttpError
from googleapiclient.http import BatchHttpRequest, HttpRequest
from httplib2 import HttpLib2Error, HttpLib2ErrorWithResponse

from authentik.enterprise.providers.google_workspace.models import GoogleWorkspaceProvider
from authentik.lib.sync.outgoing import HTTP_CONFLICT
from authentik.lib.sync.outgoing.base import SAFE_METHODS, BaseOutgoingSyncClient
from authentik.lib.sync.outgoing.exceptions import (
    BadRequestSyncException,
    BaseSyncException,
    DryRunRejected,
    NotFoundSyncException,
    ObjectExistsSyncException,
    StopSync,
    TransientSyncException,
)

# `googleapiclient._apis` only exists in google-api-python-client-stubs, so a lazy import of it
# can never resolve, and pdoc's attribute walk fails on it.
if TYPE_CHECKING:
    from googleapiclient._apis.admin.directory_v1 import DirectoryResource

# https://developers.google.com/workspace/admin/directory/v1/guides/batch
MAX_BATCH_SIZE = 1000


class GoogleWorkspaceSyncClient[TModel: Model, TConnection: Model, TSchema: dict](
    BaseOutgoingSyncClient[TModel, TConnection, TSchema, GoogleWorkspaceProvider]
):
    """Base client for syncing to google workspace"""

    domains: list
    can_discover = True

    def __init__(self, provider: GoogleWorkspaceProvider) -> None:
        super().__init__(provider)
        try:
            self.directory_service: DirectoryResource = build(
                "admin",
                "directory_v1",
                cache_discovery=False,
                **provider.google_credentials(),
            )
        except GoogleAuthError as exc:
            raise StopSync(exc) from exc
        self.__prefetch_domains()

    def get_identifier(self, connection: TConnection) -> str:
        return connection.google_id

    def __prefetch_domains(self):
        self.domains = []
        domains = self._request(self.directory_service.domains().list(customer="my_customer"))
        for domain in domains.get("domains", []):
            domain_name = domain.get("domainName")
            self.domains.append(domain_name)

    def _request(self, request: HttpRequest | BatchHttpRequest) -> Any:
        if self.provider.dry_run:
            requests = (
                request._requests.values() if isinstance(request, BatchHttpRequest) else [request]
            )
            for req in requests:
                if req.method.upper() not in SAFE_METHODS:
                    raise DryRunRejected(req.uri, req.method, req.body)
        try:
            response = request.execute()
        except GoogleAuthError as exc:
            if isinstance(exc, TransportError):
                raise TransientSyncException(f"Failed to send request: {str(exc)}") from exc
            raise StopSync(exc) from exc
        except HttpLib2Error as exc:
            if isinstance(exc, HttpLib2ErrorWithResponse):
                self._response_handle_status_code(exc.response.status, exc)
            raise TransientSyncException(f"Failed to send request: {str(exc)}") from exc
        except HttpError as exc:
            self._response_handle_status_code(exc.status_code, exc)
            raise TransientSyncException(f"Failed to send request: {str(exc)}") from exc
        except Error as exc:
            raise TransientSyncException(f"Failed to send request: {str(exc)}") from exc
        return response

    def _batch(self, requests: list[HttpRequest]) -> list[BaseSyncException]:
        """Execute requests in batches; batch-level errors are raised, per-request errors
        are returned so the caller can decide which ones to ignore"""
        errors: list[BaseSyncException] = []

        def callback(_request_id: str, _response: Any, exc: HttpError | None):
            if exc is None:
                return
            try:
                self._response_handle_status_code(exc.status_code, exc)
            except BaseSyncException as sync_exc:
                errors.append(sync_exc)
            else:
                errors.append(TransientSyncException(f"Failed to send request: {str(exc)}"))

        for page in range(0, len(requests), MAX_BATCH_SIZE):
            batch = self.directory_service.new_batch_http_request(callback=callback)
            for request in requests[page : page + MAX_BATCH_SIZE]:
                batch.add(request)
            self._request(batch)
        return errors

    def _response_handle_status_code(self, status_code: int, root_exc: Exception):
        if status_code == HttpResponseNotFound.status_code:
            raise NotFoundSyncException(root_exc) from root_exc
        if status_code == HTTP_CONFLICT:
            raise ObjectExistsSyncException(root_exc) from root_exc
        if status_code == HttpResponseBadRequest.status_code:
            raise BadRequestSyncException(root_exc) from root_exc

    def check_email_valid(self, *emails: str):
        for email in emails:
            if not any(email.endswith(f"@{domain_name}") for domain_name in self.domains):
                raise BadRequestSyncException(f"Invalid email domain: {email}")
