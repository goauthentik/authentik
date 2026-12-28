"""SCIM pagination tests"""

from typing import Any
from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from requests_mock import Mocker

from authentik.blueprints.tests import apply_blueprint
from authentik.core.models import Application, User
from authentik.lib.generators import generate_id
from authentik.lib.sync.outgoing.signals import sync_outgoing_inhibit_dispatch
from authentik.providers.scim.clients.base import SCIMClient
from authentik.providers.scim.models import (
    SCIMCompatibilityMode,
    SCIMMapping,
    SCIMProvider,
    SCIMProviderUser,
)

LIST_SCHEMA = "urn:ietf:params:scim:api:messages:2.0:ListResponse"


def service_provider_config(**extra: Any) -> dict[str, Any]:
    """A valid ServiceProviderConfig, extended by `extra`"""
    return {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:ServiceProviderConfig"],
        "authenticationSchemes": [],
        "patch": {"supported": True},
        "bulk": {"supported": False, "maxOperations": 1, "maxPayloadSize": 1048576},
        "filter": {"supported": True, "maxResults": 50},
        "changePassword": {"supported": False},
        "sort": {"supported": False},
        **extra,
    }


def scim_user(scim_id: str, username: str) -> dict[str, Any]:
    """A remote SCIM user"""
    return {
        "schemas": ["urn:ietf:params:scim:schemas:core:2.0:User"],
        "id": scim_id,
        "userName": username,
        "name": {"givenName": "N/A", "familyName": "N/A"},
        "meta": {"resourceType": "User"},
        "active": True,
    }


class SCIMPaginationTests(TestCase):
    """Index-based (RFC 7644) and cursor-based (RFC 9865) pagination"""

    @apply_blueprint("system/providers-scim.yaml")
    def setUp(self) -> None:
        cache.clear()
        self.provider: SCIMProvider = SCIMProvider.objects.create(
            name=generate_id(),
            url="https://localhost",
            token=generate_id(),
        )
        self.app: Application = Application.objects.create(
            name=generate_id(),
            slug=generate_id(),
        )
        self.app.backchannel_providers.add(self.provider)
        self.provider.property_mappings.add(
            SCIMMapping.objects.get(managed="goauthentik.io/providers/scim/user")
        )

    def _list_urls(self, mock: Mocker) -> list[str]:
        return [
            req.url for req in mock.request_history if req.url.startswith("https://localhost/Users")
        ]

    def _mock_cursor_pages(self, mock: Mocker):
        mock.get(
            "https://localhost/Users",
            json={
                "schemas": [LIST_SCHEMA],
                "itemsPerPage": 1,
                "nextCursor": "page2",
                "Resources": [scim_user("1", "admin@goauthentik.io")],
            },
        )
        mock.get(
            "https://localhost/Users?cursor=page2",
            json={
                "schemas": [LIST_SCHEMA],
                "itemsPerPage": 1,
                "Resources": [scim_user("2", "jens@goauthentik.io")],
            },
        )

    def test_config_pagination(self):
        """The pagination options of RFC 9865 are read from the ServiceProviderConfig"""
        with Mocker() as mock:
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json=service_provider_config(
                    pagination={
                        "cursor": True,
                        "index": False,
                        "defaultPaginationMethod": "cursor",
                        "defaultPageSize": 100,
                        "maxPageSize": 250,
                        "cursorTimeout": 3600,
                    }
                ),
            )
            config = SCIMClient(self.provider)._config
        self.assertFalse(config.is_fallback)
        self.assertTrue(config.pagination.prefers_cursor)
        self.assertEqual(config.pagination.maxPageSize, 250)

    def test_config_pagination_only_cursor(self):
        """A provider that only declares cursor support is paginated with cursors"""
        with Mocker() as mock:
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json=service_provider_config(pagination={"cursor": True}),
            )
            config = SCIMClient(self.provider)._config
        self.assertTrue(config.pagination.prefers_cursor)

    def test_config_pagination_default_cursor(self):
        """A provider that supports both methods but defaults to cursors is paginated with
        cursors"""
        with Mocker() as mock:
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json=service_provider_config(
                    pagination={"cursor": True, "index": True, "defaultPaginationMethod": "cursor"}
                ),
            )
            config = SCIMClient(self.provider)._config
        self.assertTrue(config.pagination.prefers_cursor)

    def test_config_pagination_default_index(self):
        """A provider that supports both methods and defaults to index is paginated by index"""
        with Mocker() as mock:
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json=service_provider_config(
                    pagination={"cursor": True, "index": True, "defaultPaginationMethod": "index"}
                ),
            )
            config = SCIMClient(self.provider)._config
        self.assertFalse(config.pagination.prefers_cursor)

    def test_config_pagination_invalid(self):
        """An invalid pagination object is ignored instead of discarding the configuration"""
        with Mocker() as mock:
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json=service_provider_config(pagination={"cursor": "maybe"}),
            )
            config = SCIMClient(self.provider)._config
        self.assertFalse(config.is_fallback)
        self.assertTrue(config.patch.supported)
        self.assertIsNone(config.pagination)

    @patch("authentik.providers.scim.clients.base.SCIMClient.can_discover", True)
    def test_discover_cursor_only(self):
        """A provider that only supports cursors is paginated with cursors, with at most
        `maxPageSize` results per page"""
        # Without dispatching a sync, which would cache the fallback configuration
        with sync_outgoing_inhibit_dispatch():
            first = User.objects.create(username="admin@goauthentik.io")
            second = User.objects.create(username="jens@goauthentik.io")
        with Mocker() as mock:
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json=service_provider_config(
                    pagination={"cursor": True, "index": False, "maxPageSize": 50}
                ),
            )
            self._mock_cursor_pages(mock)
            self.provider.client_for_model(User).discover()
            self.assertEqual(
                self._list_urls(mock),
                [
                    "https://localhost/Users?cursor=&count=50",
                    "https://localhost/Users?cursor=page2&count=50",
                ],
            )
        self.assertEqual(
            SCIMProviderUser.objects.get(provider=self.provider, user=first).scim_id, "1"
        )
        self.assertEqual(
            SCIMProviderUser.objects.get(provider=self.provider, user=second).scim_id, "2"
        )

    @patch("authentik.providers.scim.clients.base.SCIMClient.can_discover", True)
    def test_discover_cursor_and_index(self):
        """A provider that supports both methods without a default keeps being paginated by
        index"""
        with Mocker() as mock:
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json=service_provider_config(pagination={"cursor": True, "index": True}),
            )
            mock.get(
                "https://localhost/Users",
                json={
                    "schemas": [LIST_SCHEMA],
                    "totalResults": 1,
                    "startIndex": 1,
                    "itemsPerPage": 1,
                    "Resources": [scim_user("1", "admin@goauthentik.io")],
                },
            )
            self.provider.client_for_model(User).discover()
            self.assertEqual(
                self._list_urls(mock), ["https://localhost/Users?count=100&startIndex=1"]
            )

    @patch("authentik.providers.scim.clients.base.SCIMClient.can_discover", True)
    def test_discover_aws_forces_cursor(self):
        """AWS is paginated with cursors when its ServiceProviderConfig doesn't declare
        pagination options"""
        self.provider.compatibility_mode = SCIMCompatibilityMode.AWS
        self.provider.save()
        with Mocker() as mock:
            mock.get("https://localhost/ServiceProviderConfig", json=service_provider_config())
            self._mock_cursor_pages(mock)
            client = self.provider.client_for_model(User)
            self.assertFalse(client._config.is_fallback)
            client.discover()
            self.assertEqual(
                self._list_urls(mock),
                [
                    "https://localhost/Users?cursor=&count=100",
                    "https://localhost/Users?cursor=page2&count=100",
                ],
            )

    @patch("authentik.providers.scim.clients.base.SCIMClient.can_discover", True)
    def test_discover_aws_declared_pagination(self):
        """The pagination options AWS declares in its ServiceProviderConfig are used"""
        self.provider.compatibility_mode = SCIMCompatibilityMode.AWS
        self.provider.save()
        with Mocker() as mock:
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json=service_provider_config(
                    pagination={
                        "cursor": True,
                        "index": False,
                        "defaultPageSize": 100,
                        "maxPageSize": 50,
                    }
                ),
            )
            self._mock_cursor_pages(mock)
            self.provider.client_for_model(User).discover()
            self.assertEqual(
                self._list_urls(mock),
                [
                    "https://localhost/Users?cursor=&count=50",
                    "https://localhost/Users?cursor=page2&count=50",
                ],
            )

    def test_cursor_repeated(self):
        """Pagination stops when the provider returns the cursor it was given"""
        with Mocker() as mock:
            mock.get(
                "https://localhost/ServiceProviderConfig",
                json=service_provider_config(pagination={"cursor": True}),
            )
            mock.get(
                "https://localhost/Users",
                json={
                    "schemas": [LIST_SCHEMA],
                    "nextCursor": "page2",
                    "Resources": [scim_user("1", "admin@goauthentik.io")],
                },
            )
            resources = list(SCIMClient(self.provider).paginate_resources("/Users"))
            self.assertEqual(len(resources), 2)
            self.assertEqual(len(self._list_urls(mock)), 2)
