"""Test dict utils"""

from types import MappingProxyType
from unittest import TestCase

from authentik.lib.utils.dict import get_path_from_dict


class TestDictUtils(TestCase):
    """Test dict utils"""

    def test_get_path_from_dict_nested_value(self):
        """Return nested values for valid dotted paths and custom separators"""
        self.assertEqual(
            get_path_from_dict({"office": {"city": "Paris"}}, "office.city", default="missing"),
            "Paris",
        )
        self.assertEqual(
            get_path_from_dict(
                MappingProxyType({"office": MappingProxyType({"city": "Paris"})}),
                "office/city",
                sep="/",
                default="missing",
            ),
            "Paris",
        )

    def test_get_path_from_dict_missing_key(self):
        """Return default when intermediate or final key is missing"""
        self.assertEqual(
            get_path_from_dict({"office": {}}, "office.city", default="missing"),
            "missing",
        )
        self.assertIsNone(get_path_from_dict({}, "office.city"))

    def test_get_path_from_dict_non_mapping_parent(self):
        """Return default when a parent or root value is not a mapping"""
        for parent in (0, 42, -1, 3.14, True, False, None, "city", ["city"]):
            with self.subTest(parent=parent):
                self.assertEqual(
                    get_path_from_dict({"office": parent}, "office.city", default="missing"),
                    "missing",
                )
        for root in (0, 42, None, "office"):
            with self.subTest(root=root):
                self.assertEqual(
                    get_path_from_dict(root, "office.city", default="missing"),
                    "missing",
                )

    def test_get_path_from_dict_preserves_falsy_and_none_leaf_values(self):
        """Return existing falsy or None leaf values instead of default"""
        for value in (0, False, "", [], {}, None):
            with self.subTest(value=value):
                self.assertEqual(
                    get_path_from_dict({"office": value}, "office", default="missing"),
                    value,
                )
