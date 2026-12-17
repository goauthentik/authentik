from copy import deepcopy
from json import loads
from unittest.mock import MagicMock, patch

from django.urls import reverse
from requests_mock import Mocker
from rest_framework.test import APITestCase

from authentik.core.tests.utils import create_test_admin_user, create_test_user
from authentik.endpoints.connectors.agent.models import AgentConnector
from authentik.endpoints.controller import ConnectorSyncException
from authentik.endpoints.models import (
    Device,
    DeviceAccessGroup,
    DeviceConnection,
    DeviceUserBinding,
)
from authentik.enterprise.endpoints.connectors.applivery.controller import SEGMENT_ID_ATTRIBUTE
from authentik.enterprise.endpoints.connectors.applivery.models import AppliveryConnector
from authentik.events.models import NotificationWebhookMapping
from authentik.lib.generators import generate_id
from authentik.lib.tests.utils import load_fixture

TEST_PAGE_1 = loads(load_fixture("fixtures/devices_page_1.json"))
TEST_PAGE_2 = loads(load_fixture("fixtures/devices_page_2.json"))
TEST_SEGMENTS = loads(load_fixture("fixtures/segments.json"))

ORG_ID = "507f1f77bcf86cd799439011"
DEVICES_URL = f"http://localhost/v1/organizations/{ORG_ID}/mdm/devices"
SEGMENTS_URL = f"http://localhost/v1/organizations/{ORG_ID}/segments"


class TestAppliveryConnector(APITestCase):
    def setUp(self):
        self.token = generate_id()
        self.connector = AppliveryConnector.objects.create(
            name=generate_id(),
            url="http://localhost/v1",
            organization_id=ORG_ID,
            token=self.token,
            map_users=True,
            map_segments_access_group=True,
        )

    def _mock_full_sync(self, mock: Mocker, page_1=None, page_2=None, segments=None):
        mock.get(
            f"{DEVICES_URL}?page=1&limit=100&sort=createdAt%3Aasc&subType=device&expandTo=children",
            json=TEST_PAGE_1 if page_1 is None else page_1,
        )
        mock.get(
            f"{DEVICES_URL}?page=2&limit=100&sort=createdAt%3Aasc&subType=device&expandTo=children",
            json=TEST_PAGE_2 if page_2 is None else page_2,
        )
        mock.get(
            SEGMENTS_URL,
            json=TEST_SEGMENTS if segments is None else segments,
        )

    def test_sync_full(self):
        alice = create_test_user(email="alice@example.com")
        controller = self.connector.controller(self.connector)
        with Mocker() as mock:
            self._mock_full_sync(mock)
            controller.sync_endpoints()

        # Enrollment record and identifier-less record are skipped -> 5 devices created.
        self.assertEqual(Device.objects.count(), 5)
        self.assertFalse(Device.objects.filter(identifier="PENDING-NOT-A-DEVICE").exists())

        # macOS device with full summary, compliance, policies, segment path, and user binding
        mac = Device.objects.get(identifier="C02ZN123MD6R")
        self.assertEqual(mac.name, "macbook-alice")
        self.assertIsNotNone(mac.access_group)
        self.assertEqual(mac.access_group.name, "Engineering / Mobile")
        self.assertEqual(mac.access_group.attributes[SEGMENT_ID_ATTRIBUTE], 101)
        self.assertTrue(
            DeviceUserBinding.objects.filter(
                target=mac, user=alice, connector=self.connector, is_primary=True
            ).exists()
        )
        self.assertEqual(
            mac.facts.data,
            {
                "os": {
                    "family": "mac_os",
                    "name": "macOS",
                    "version": "15.2",
                },
                "network": {
                    "hostname": "macbook-alice.corp.local",
                    "interfaces": [
                        {
                            "name": "primary",
                            "hardware_address": "aa:bb:cc:dd:ee:01",
                            "ip_addresses": ["10.0.1.42"],
                        }
                    ],
                },
                "hardware": {
                    "serial": "C02ZN123MD6R",
                    "model": "MacBookPro18,3",
                    "manufacturer": "Apple Inc.",
                },
                "disks": [],
                "software": [],
                "vendor": {
                    "applivery.io": {
                        "id": "6601a1b2c3d4e5f600000001",
                        "type": "apple",
                        "udid": "5a4a4d56-22b0-d77b-9ba5-0bdc8ff23b60",
                        "state": "ACTIVE",
                        "is_compliant": False,
                        "compliance": {
                            "details": [
                                {
                                    "type": "app",
                                    "bundleId": "com.example.vpn",
                                    "reason": "outdated",
                                }
                            ],
                            "isCompliance": False,
                            "security": "Unknown",
                            "securityDetails": [],
                        },
                        "supervised": True,
                        "management_mode": "DEP",
                        "tags": ["laptop", "corp"],
                        "segment_id": 101,
                        "segment_name": "Mobile",
                        "segment_path": "Engineering / Mobile",
                        "policies": [
                            {
                                "field": "admPolicy",
                                "id": "pol-adm-1",
                                "name": "macOS Baseline",
                                "version": 3,
                            },
                            {
                                "field": "deviceAdmPolicy",
                                "id": "pol-adm-1",
                                "name": "macOS Baseline",
                                "version": 3,
                            },
                        ],
                        "policy_pushed": True,
                        "last_status_report_time": "2026-12-17T10:00:00.000Z",
                        "enrolled_date": "2026-01-15T09:30:00.000Z",
                    }
                },
            },
        )

        # Two devices both named "iPhone" with different serials become distinct Device rows
        iphone_1 = Device.objects.get(identifier="FVF11111AAAA")
        iphone_2 = Device.objects.get(identifier="FVF22222BBBB")
        self.assertEqual(iphone_1.name, "iPhone")
        self.assertEqual(iphone_2.name, "iPhone (FVF22222BBBB)")
        self.assertEqual(iphone_1.access_group.name, "Sales / Mobile")
        self.assertEqual(iphone_2.access_group.name, "Engineering / Mobile")
        # Absent compliance produces no key
        self.assertNotIn("compliance", iphone_1.facts.data["vendor"]["applivery.io"])

        # AOSP device without serial falls back to UDID;
        # no hardware block; no MAC -> empty interfaces; healthy compliance -> is_compliant=True
        android = Device.objects.get(identifier="ABCDEF01-2345-6789-ABCD-EF0123456789")
        self.assertNotIn("hardware", android.facts.data)
        self.assertEqual(
            android.facts.data["network"],
            {"hostname": "Google sdk_gphone64_arm64", "interfaces": []},
        )
        self.assertEqual(android.facts.data["os"], {"family": "android", "name": "aosp"})
        self.assertTrue(android.facts.data["vendor"]["applivery.io"]["is_compliant"])
        self.assertEqual(android.facts.data["vendor"]["applivery.io"]["imei"], "867400022047199")
        self.assertEqual(android.facts.data["vendor"]["applivery.io"]["type"], "aosp")
        # Unmatched mdmUser email creates no binding
        self.assertFalse(DeviceUserBinding.objects.filter(target=android).exists())

        # Windows device without serial or UDID falls back to Applivery ID
        win = Device.objects.get(identifier="6601a1b2c3d4e5f600000005")
        self.assertEqual(win.facts.data["os"]["family"], "windows")

    def test_cross_connector_merge(self):
        agent_connector = AgentConnector.objects.create(name=generate_id())
        existing = Device.objects.create(identifier="C02ZN123MD6R", name="macbook-alice")
        DeviceConnection.objects.create(device=existing, connector=agent_connector).create_snapshot(
            {
                "disks": [
                    {"name": "disk0", "mountpoint": "/", "encryption_enabled": True},
                ],
                "vendor": {"goauthentik.io/agent": {"agent_version": "0.40.0"}},
            }
        )

        controller = self.connector.controller(self.connector)
        with Mocker() as mock:
            self._mock_full_sync(mock)
            controller.sync_endpoints()

        existing.refresh_from_db()
        self.assertEqual(DeviceConnection.objects.filter(device=existing).count(), 2)
        merged = existing.facts.data
        self.assertIn("goauthentik.io/agent", merged["vendor"])
        self.assertIn("applivery.io", merged["vendor"])
        self.assertEqual(len(merged["disks"]), 1)
        self.assertTrue(merged["disks"][0]["encryption_enabled"])

    def test_sync_headers_mapping(self):
        mapping = NotificationWebhookMapping.objects.create(
            name=generate_id(), expression='return {"X-Custom": "from-mapping"}'
        )
        self.connector.headers_mapping = mapping
        self.connector.map_segments_access_group = False
        self.connector.save()

        controller = self.connector.controller(self.connector)
        with Mocker() as mock:
            self._mock_full_sync(mock)
            controller.sync_endpoints()

        self.assertEqual(mock.call_count, 2)
        for req in mock.request_history:
            self.assertEqual(req.headers["Authorization"], f"Bearer {self.token}")
            self.assertEqual(req.headers["X-Custom"], "from-mapping")

    def test_include_raw_payload(self):
        page_1 = deepcopy(TEST_PAGE_1)
        page_1["data"]["hasNextPage"] = False
        page_1["data"]["nextPage"] = None

        controller = self.connector.controller(self.connector)
        with Mocker() as mock:
            self._mock_full_sync(mock, page_1=page_1)
            controller.sync_endpoints()

        mac = Device.objects.get(identifier="C02ZN123MD6R")
        self.assertNotIn("raw", mac.facts.data["vendor"]["applivery.io"])

        self.connector.include_raw_payload = True
        self.connector.save()
        controller = self.connector.controller(self.connector)
        with Mocker() as mock:
            self._mock_full_sync(mock, page_1=page_1)
            controller.sync_endpoints()

        self.assertEqual(
            mac.facts.data["vendor"]["applivery.io"]["raw"],
            {"rawPlatformBlob": "large-apple-payload"},
        )

    def test_segments_failure_does_not_create_numeric_groups(self):
        page_1 = deepcopy(TEST_PAGE_1)
        page_1["data"]["hasNextPage"] = False
        page_1["data"]["nextPage"] = None

        controller = self.connector.controller(self.connector)
        with Mocker() as mock:
            mock.get(
                f"{DEVICES_URL}?page=1&limit=100&sort=createdAt%3Aasc&subType=device&expandTo=children",
                json=page_1,
            )
            mock.get(SEGMENTS_URL, status_code=500)
            controller.sync_endpoints()

        mac = Device.objects.get(identifier="C02ZN123MD6R")
        self.assertIsNone(mac.access_group)
        self.assertEqual(DeviceAccessGroup.objects.count(), 0)

    def test_segment_rename_and_existing_access_group_preserved(self):
        page_1 = deepcopy(TEST_PAGE_1)
        page_1["data"]["hasNextPage"] = False
        page_1["data"]["nextPage"] = None

        # Pre-existing group for segment 101 with old name
        existing_seg_group = DeviceAccessGroup.objects.create(
            name="Old Org / Mobile",
            attributes={SEGMENT_ID_ATTRIBUTE: 101},
        )
        # Pre-existing device with manually assigned access group
        manual_group = DeviceAccessGroup.objects.create(name="Manual Group")
        Device.objects.create(identifier="FVF11111AAAA", name="iPhone", access_group=manual_group)

        controller = self.connector.controller(self.connector)
        with Mocker() as mock:
            self._mock_full_sync(mock, page_1=page_1)
            controller.sync_endpoints()

        mac = Device.objects.get(identifier="C02ZN123MD6R")
        self.assertEqual(mac.access_group, existing_seg_group)
        self.assertFalse(DeviceAccessGroup.objects.filter(name="Engineering / Mobile").exists())

        iphone = Device.objects.get(identifier="FVF11111AAAA")
        self.assertEqual(iphone.access_group, manual_group)

    def test_user_mapping_reassignment_and_disabled(self):
        alice = create_test_user(email="alice@example.com")
        bob = create_test_user(email="bob@example.com")
        manual_user = create_test_user(email="manual@example.com")

        page_1 = deepcopy(TEST_PAGE_1)
        page_1["data"]["items"] = [page_1["data"]["items"][0]]
        page_1["data"]["hasNextPage"] = False
        page_1["data"]["nextPage"] = None

        controller = self.connector.controller(self.connector)
        with Mocker() as mock:
            self._mock_full_sync(mock, page_1=page_1)
            controller.sync_endpoints()

        mac = Device.objects.get(identifier="C02ZN123MD6R")
        # Add a manual binding (`connector=None`) that must never be deleted by sync
        manual_binding = DeviceUserBinding.objects.create(
            target=mac, user=manual_user, connector=None, is_primary=False, order=1
        )
        self.assertTrue(
            DeviceUserBinding.objects.filter(
                target=mac, user=alice, connector=self.connector
            ).exists()
        )

        # Reassign device to Bob in Applivery
        page_1["data"]["items"][0]["mdmUser"]["email"] = "bob@example.com"
        with Mocker() as mock:
            self._mock_full_sync(mock, page_1=page_1)
            controller.sync_endpoints()

        self.assertFalse(
            DeviceUserBinding.objects.filter(
                target=mac, user=alice, connector=self.connector
            ).exists()
        )
        self.assertTrue(
            DeviceUserBinding.objects.filter(
                target=mac, user=bob, connector=self.connector
            ).exists()
        )
        self.assertTrue(DeviceUserBinding.objects.filter(pk=manual_binding.pk).exists())

        # Unassign user in Applivery
        page_1["data"]["items"][0].pop("mdmUser")
        with Mocker() as mock:
            self._mock_full_sync(mock, page_1=page_1)
            controller.sync_endpoints()

        self.assertFalse(
            DeviceUserBinding.objects.filter(target=mac, connector=self.connector).exists()
        )
        self.assertTrue(DeviceUserBinding.objects.filter(pk=manual_binding.pk).exists())

    def test_map_users_disabled(self):
        create_test_user(email="alice@example.com")
        self.connector.map_users = False
        self.connector.map_segments_access_group = False
        self.connector.save()

        page_1 = deepcopy(TEST_PAGE_1)
        page_1["data"]["items"] = [page_1["data"]["items"][0]]
        page_1["data"]["hasNextPage"] = False
        page_1["data"]["nextPage"] = None

        controller = self.connector.controller(self.connector)
        with Mocker() as mock:
            self._mock_full_sync(mock, page_1=page_1)
            controller.sync_endpoints()

        mac = Device.objects.get(identifier="C02ZN123MD6R")
        self.assertFalse(DeviceUserBinding.objects.filter(target=mac).exists())

    def test_error_handling_and_pagination_guards(self):
        self.connector.map_segments_access_group = False
        self.connector.save()
        controller = self.connector.controller(self.connector)

        for status_code in (401, 500):
            with Mocker() as mock:
                mock.get(DEVICES_URL, status_code=status_code)
                with self.assertRaises(ConnectorSyncException):
                    controller.sync_endpoints()

        # HTTP 200 with status: false raises ConnectorSyncException
        with Mocker() as mock:
            mock.get(DEVICES_URL, json={"status": False, "error": "forbidden"})
            with self.assertRaises(ConnectorSyncException):
                controller.sync_endpoints()

        # Non-advancing nextPage stops cleanly instead of looping infinitely
        stuck_page = deepcopy(TEST_PAGE_1)
        stuck_page["data"]["items"] = [stuck_page["data"]["items"][0]]
        stuck_page["data"]["hasNextPage"] = True
        stuck_page["data"]["nextPage"] = 1
        with Mocker() as mock:
            mock.get(DEVICES_URL, json=stuck_page)
            controller.sync_endpoints()
            self.assertEqual(mock.call_count, 1)

    def test_total_docs_pagination_without_has_next_page(self):
        """Real GET /mdm/devices returns only `items` and `totalDocs` (no `hasNextPage`)."""
        self.connector.map_segments_access_group = False
        self.connector.save()
        item_1 = deepcopy(TEST_PAGE_1["data"]["items"][0])
        item_2 = deepcopy(TEST_PAGE_1["data"]["items"][1])

        controller = self.connector.controller(self.connector)
        with (
            patch(
                "authentik.enterprise.endpoints.connectors.applivery.controller.PAGE_SIZE",
                1,
            ),
            Mocker() as mock,
        ):
            mock.get(
                f"{DEVICES_URL}?page=1&limit=1&sort=createdAt%3Aasc&subType=device&expandTo=children",
                json={"status": True, "data": {"items": [item_1], "totalDocs": 2}},
            )
            mock.get(
                f"{DEVICES_URL}?page=2&limit=1&sort=createdAt%3Aasc&subType=device&expandTo=children",
                json={"status": True, "data": {"items": [item_2], "totalDocs": 2}},
            )
            controller.sync_endpoints()
            self.assertEqual(mock.call_count, 2)

        self.assertTrue(Device.objects.filter(identifier="C02ZN123MD6R").exists())
        self.assertTrue(Device.objects.filter(identifier="FVF11111AAAA").exists())

    def test_validation_error_isolation(self):
        self.connector.map_segments_access_group = False
        self.connector.save()

        page = deepcopy(TEST_PAGE_1)
        bad_item = deepcopy(page["data"]["items"][0])
        bad_item["id"] = "6601a1b2c3d4e5f600000bad"
        bad_item["summary"]["serialNumber"] = "BAD-SERIAL-1"
        bad_item["summary"]["macAddress"] = {"not": "a-string"}  # fails CharField validation
        good_item = page["data"]["items"][1]
        page["data"]["items"] = [bad_item, good_item]
        page["data"]["hasNextPage"] = False
        page["data"]["nextPage"] = None

        controller = self.connector.controller(self.connector)
        with Mocker() as mock:
            mock.get(DEVICES_URL, json=page)
            controller.sync_endpoints()

        self.assertTrue(Device.objects.filter(identifier="FVF11111AAAA").exists())

    def test_api_enterprise_write_only_token_and_org_validation(self):
        admin = create_test_admin_user()
        self.client.force_login(admin)

        url = reverse("authentik_api:appliveryconnector-list")
        payload = {
            "name": generate_id(),
            "url": "https://api.applivery.io/v1",
            "organization_id": ORG_ID,
            "token": generate_id(),
        }

        # Without enterprise license, creation is rejected
        invalid_summary = MagicMock()
        invalid_summary.status.is_valid = False
        with patch(
            "authentik.enterprise.license.LicenseKey.cached_summary",
            return_value=invalid_summary,
        ):
            res = self.client.post(url, data=payload)
            self.assertEqual(res.status_code, 400)

        # With valid enterprise license
        valid_summary = MagicMock()
        valid_summary.status.is_valid = True
        with patch(
            "authentik.enterprise.license.LicenseKey.cached_summary",
            return_value=valid_summary,
        ):
            # Reject Service Account email or path traversal in organization_id
            for bad_org in ("sa@org.iam.applivery.io", "org/../../other", "org with space", "   "):
                res = self.client.post(url, data={**payload, "organization_id": bad_org})
                self.assertEqual(res.status_code, 400, msg=f"Expected 400 for {bad_org!r}")

            res = self.client.post(url, data={**payload, "organization_id": f"  {ORG_ID}  "})
            self.assertEqual(res.status_code, 201)
            body = res.json()
            self.assertEqual(body["organization_id"], ORG_ID)
            self.assertNotIn("token", body)
