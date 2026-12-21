import tempfile
import unittest
from pathlib import Path

from agentlab.archive import import_task_archive, move_task_archive


class ArchiveTests(unittest.TestCase):
    def test_move_requires_completed_status(self):
        with self.assertRaises(ValueError):
            move_task_archive(None, "out.jsonl", status="queued")

    def test_import_empty_file_raises(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "empty.jsonl"
            path.write_text("", encoding="utf-8")
            with self.assertRaises(ValueError):
                import_task_archive(None, path)

    def test_import_non_object_line_raises(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "bad.jsonl"
            path.write_text("[1, 2, 3]\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                import_task_archive(None, path)

    def test_import_missing_file_raises(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                import_task_archive(None, Path(td) / "missing.jsonl")


if __name__ == "__main__":
    unittest.main()