import csv

from django.contrib.contenttypes.models import ContentType
from django.test.testcases import TestCase

from authentik.admin.files.tests.utils import FileTestFileBackendMixin
from authentik.core.models import User
from authentik.core.tests.utils import create_test_user
from authentik.enterprise.reports.models import DataExport, _ordered_chunked_queryset
from authentik.enterprise.tests import enterprise_test


@enterprise_test()
class TestUserExport(FileTestFileBackendMixin, TestCase):
    def setUp(self) -> None:
        super().setUp()

        self.u1 = create_test_user(username="a")
        self.u1.assign_perms_to_managed_role("authentik_core.view_user")
        self.u2 = create_test_user(username="b", path="abcd")
        self.u1.assign_perms_to_managed_role("authentik_core.view_user")

    def _read_export(self, filename):
        with open(f"{self.reports_backend_path}/reports/public/{filename}") as f:
            reader = csv.DictReader(f)
            return list(reader)

    def test_generate_user_export(self):
        export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(User),
            requested_by=self.u1,
            query_params={"email": str(self.u1.email)},
        )
        export.generate()

        self.assertEqual(export.completed, True)
        data = self._read_export(export.file)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["Username"], self.u1.username)

    def test_path_filter(self):
        export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(User),
            requested_by=self.u1,
            query_params={"path": str(self.u2.path)},
        )
        records = list(export.get_queryset())
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0], self.u2)

    def test_search_filter(self):
        export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(User),
            requested_by=self.u1,
            query_params={"search": f'username = "{self.u2.username}"'},
        )
        records = list(export.get_queryset())
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0], self.u2)

    def test_ordering(self):
        export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(User),
            requested_by=self.u1,
            query_params={"ordering": "-username"},
        )
        records = list(export.get_queryset())
        self.assertGreaterEqual(records[0].username, records[-1].username)
        export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(User),
            requested_by=self.u1,
            query_params={"ordering": "username"},
        )
        records = list(export.get_queryset())
        self.assertLess(records[0].username, records[-1].username)

    def test_generate_preserves_ordering(self):
        create_test_user(username="c")

        desc_export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(User),
            requested_by=self.u1,
            query_params={"ordering": "-username"},
        )
        desc_export.generate()
        desc_usernames = [row["Username"] for row in self._read_export(desc_export.file)]
        self.assertEqual(
            desc_usernames,
            [user.username for user in desc_export.get_queryset()],
        )
        self.assertGreater(desc_usernames.index("a"), desc_usernames.index("c"))

        asc_export = DataExport.objects.create(
            content_type=ContentType.objects.get_for_model(User),
            requested_by=self.u1,
            query_params={"ordering": "username"},
        )
        asc_export.generate()
        asc_usernames = [row["Username"] for row in self._read_export(asc_export.file)]
        self.assertEqual(
            asc_usernames,
            [user.username for user in asc_export.get_queryset()],
        )
        self.assertLess(asc_usernames.index("a"), asc_usernames.index("c"))

    def test_ordered_chunked_queryset_across_chunks(self):
        create_test_user(username="c")
        qs = User.objects.order_by("-username")
        self.assertEqual(
            list(_ordered_chunked_queryset(qs, chunk_size=1)),
            list(qs.order_by("-username", "pk")),
        )
