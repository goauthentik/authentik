import csv

from django.contrib.contenttypes.models import ContentType
from django.test.testcases import TestCase

from authentik.admin.files.tests.utils import FileTestFileBackendMixin
from authentik.core.tests.utils import create_test_user
from authentik.enterprise.reports.models import DataExport
from authentik.enterprise.tests import enterprise_test
from authentik.events.models import Event, EventAction


@enterprise_test()
class TestEventExport(FileTestFileBackendMixin, TestCase):
    def setUp(self) -> None:
        super().setUp()
        self.user = create_test_user()
        self.user.assign_perms_to_managed_role("authentik_events.view_event")

        self.e1 = Event.new(EventAction.LOGIN, user=self.user)
        self.e1.save()
        self.e2 = Event.new(EventAction.LOGIN_FAILED, user=self.user)
        self.e2.save()

    def _read_export(self, filename: str) -> list[list[str]]:
        with open(
            f"{self.reports_backend_path}/reports/public/{filename}",
            encoding="utf-8",
            newline="",
        ) as f:
            return list(csv.reader(f))

    def test_type_filter(self):
        export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(Event),
            requested_by=self.user,
            query_params={"actions": [EventAction.LOGIN]},
        )
        records = list(export.get_queryset())
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0], self.e1)

    def test_generate_event_export_preserves_columns(self):
        client_ip = "192.0.2.1"
        snapshots = [
            {"pk": 7, "username": "demo", "email": "a@example.com"},
            {"username": "demo", "email": "a@example.com"},
            {},
            {"pk": 7, "email": "a@example.com"},
            {"pk": 7, "username": "demo"},
        ]
        events = []
        for snapshot in snapshots:
            event = Event.new(EventAction.LOGOUT)
            event.user = snapshot
            event.client_ip = client_ip
            event.save()
            events.append(event)

        export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(Event),
            requested_by=self.user,
            query_params={"client_ip": client_ip},
        )
        export.generate()

        self.assertTrue(export.completed)
        rows = self._read_export(export.file)
        header = rows[0]
        self.assertEqual(len(header), 11)
        self.assertEqual(header[-3:], ["User pk", "Username", "Email"])
        self.assertEqual(len(rows), len(snapshots) + 1)

        pk_idx = header.index("Event uuid")
        user_pk_idx = header.index("User pk")
        username_idx = header.index("Username")
        email_idx = header.index("Email")
        rows_by_pk = {row[pk_idx]: row for row in rows[1:]}
        expected_by_pk = {
            str(events[0].pk): ("7", "demo", "a@example.com"),
            str(events[1].pk): ("", "demo", "a@example.com"),
            str(events[2].pk): ("", "", ""),
            str(events[3].pk): ("7", "", "a@example.com"),
            str(events[4].pk): ("7", "demo", ""),
        }
        for event_pk, expected in expected_by_pk.items():
            row = rows_by_pk[event_pk]
            self.assertEqual(len(row), len(header))
            self.assertEqual(
                (row[user_pk_idx], row[username_idx], row[email_idx]),
                expected,
            )
