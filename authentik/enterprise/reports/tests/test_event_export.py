from contextlib import contextmanager
from tempfile import SpooledTemporaryFile
from unittest.mock import patch

from django.contrib.contenttypes.models import ContentType
from django.test.testcases import TestCase

from authentik.core.tests.utils import create_test_user
from authentik.enterprise.reports.models import DataExport
from authentik.enterprise.tests import enterprise_test
from authentik.events.models import Event, EventAction


@enterprise_test()
class TestEventExport(TestCase):
    def setUp(self) -> None:
        self.user = create_test_user()
        self.user.assign_perms_to_managed_role("authentik_events.view_event")

        self.e1 = Event.new(EventAction.LOGIN, user=self.user)
        self.e1.save()
        self.e2 = Event.new(EventAction.LOGIN_FAILED, user=self.user)
        self.e2.save()

    def test_type_filter(self):
        export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(Event),
            requested_by=self.user,
            query_params={"actions": [EventAction.LOGIN]},
        )
        records = list(export.get_queryset())
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0], self.e1)

    def test_generate_leaves_underlying_stream_open_for_backend_upload(self):
        """TextIOWrapper must detach instead of closing the backend stream before upload."""
        export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(Event),
            requested_by=self.user,
            query_params={"actions": [EventAction.LOGIN]},
        )
        uploaded_bytes = bytearray()

        @contextmanager
        def fake_save_file_stream(name: str):
            with SpooledTemporaryFile(mode="w+b") as tmp:
                yield tmp
                self.assertFalse(tmp.closed)
                tmp.seek(0)
                uploaded_bytes.extend(tmp.read())

        class FakeFileManager:
            save_file_stream = staticmethod(fake_save_file_stream)
            file_url = staticmethod(lambda name: f"https://example.invalid/{name}")

        with patch(
            "authentik.enterprise.reports.models.get_file_manager",
            return_value=FakeFileManager(),
        ):
            export.generate()

        self.assertTrue(export.completed)
        self.assertIn(b"Event", uploaded_bytes)

