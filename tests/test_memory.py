import tempfile
import unittest
from pathlib import Path

from agentlab.memory import Memory, error_signature
from agentlab.store import Store


class MemoryTests(unittest.TestCase):
    def test_error_signature_normalizes_numbers(self):
        a = error_signature("calculate", "ToolError", "bad 42 and 3.5")
        b = error_signature("calculate", "ToolError", "bad 7 and 9.1")
        self.assertEqual(a, b)

    def test_lessons_invalid_sort_raises(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "agentlab.db")
            try:
                memory = Memory(store)
                with self.assertRaises(ValueError):
                    memory.lessons("calculate", sort="rawish")
            finally:
                store.close()

    def test_add_knowledge_requires_fields(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "agentlab.db")
            try:
                memory = Memory(store)
                with self.assertRaises(ValueError):
                    memory.add_knowledge("", "key", "content")
            finally:
                store.close()

    def test_record_failure_and_recover(self):
        with tempfile.TemporaryDirectory() as td:
            store = Store(Path(td) / "agentlab.db")
            try:
                memory = Memory(store)
                sig = memory.record_failure("task1", "calculate", "ToolError", "bad 42")
                self.assertIn("calculate:ToolError:", sig)
                memory.record_recovery("task1", "calculate", sig, "retry")
                lessons = memory.lessons("calculate")
                self.assertTrue(lessons)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()