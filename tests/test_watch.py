import tempfile
import unittest
from pathlib import Path

from agentlab.watch import watch_goal_file


class WatchTests(unittest.TestCase):
    def test_negative_bounds_raise(self):
        with self.assertRaises(ValueError):
            watch_goal_file(None, "goal.txt", interval=-1)
        with self.assertRaises(ValueError):
            watch_goal_file(None, "goal.txt", max_jobs=-1)

    def test_missing_file_raises(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError):
                watch_goal_file(None, Path(td) / "missing.txt", max_polls=1)

    def test_no_change_returns_no_jobs(self):
        with tempfile.TemporaryDirectory() as td:
            goal = Path(td) / "goal.txt"
            goal.write_text("hello", encoding="utf-8")
            result = watch_goal_file(None, goal, interval=0.0, max_polls=2)
            self.assertEqual(result["jobs"], [])
            self.assertEqual(result["polls"], 2)


if __name__ == "__main__":
    unittest.main()