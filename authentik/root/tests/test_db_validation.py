"""Tests for PostgreSQL UTF8 encoding enforcement."""

from unittest import mock

from django.core.checks import Error
from django.db import connection
from django.test import TestCase

from lifecycle.migrate import ensure_utf8_encoding


class TestDatabaseValidation(TestCase):
    """Test DatabaseValidation and migration encoding checks."""

    def test_check_encoding(self):
        """Non-UTF8 server_encoding returns an Error."""
        self.assertEqual(connection.validation.check(), [])

        cursor = mock.MagicMock()
        cursor.fetchone.return_value = ("SQL_ASCII",)
        cursor_cm = mock.MagicMock()
        cursor_cm.__enter__.return_value = cursor
        with mock.patch.object(connection, "cursor", return_value=cursor_cm):
            messages = connection.validation.check()
        self.assertEqual(len(messages), 1)
        self.assertIsInstance(messages[0], Error)
        self.assertEqual(messages[0].id, "ak.db.E001")

    def test_ensure_utf8_encoding(self):
        """ensure_utf8_encoding blocks non-UTF8 databases, including SQL_ASCII bytes."""
        with connection.cursor() as cursor:
            ensure_utf8_encoding(cursor)

        cursor = mock.MagicMock()
        cursor.fetchone.return_value = (b"SQL_ASCII",)
        with self.assertRaisesMessage(RuntimeError, "not UTF8: SQL_ASCII."):
            ensure_utf8_encoding(cursor)
