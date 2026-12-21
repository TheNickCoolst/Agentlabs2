import json
import tempfile
import unittest
from pathlib import Path

from agentlab.paths import MAX_JSON_IMPORT_BYTES, read_json_file, validate_io_path


class PathsTests(unittest.TestCase):
    def test_empty_path_raises(self):
        with self.assertRaises(ValueError):
            validate_io_path("   ")

    def test_parent_traversal_raises(self):
        with self.assertRaises(ValueError):
            validate_io_path("../secret.json")

    def test_root_escape_raises(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / "root"
            base.mkdir()
            with self.assertRaises(ValueError):
                validate_io_path(base.parent / "outside.json", root=base)

    def test_read_json_file_missing_and_non_file(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "missing.json"
            with self.assertRaises(ValueError):
                read_json_file(missing)
            directory = Path(td) / "dir"
            directory.mkdir()
            with self.assertRaises(ValueError):
                read_json_file(directory)

    def test_read_json_file_too_large_and_invalid_json(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "bad.json"
            path.write_bytes(b"{not json}")
            with self.assertRaises(ValueError):
                read_json_file(path)
            oversized = Path(td) / "big.json"
            oversized.write_bytes(b" " * (MAX_JSON_IMPORT_BYTES + 1))
            with self.assertRaises(ValueError):
                read_json_file(oversized)

    def test_read_json_file_success(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "ok.json"
            path.write_text(json.dumps({"a": 1}), encoding="utf-8")
            self.assertEqual(read_json_file(path), {"a": 1})


if __name__ == "__main__":
    unittest.main()