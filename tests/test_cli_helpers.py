import random
import unittest

from agentlab.cli import (
    _is_budget_text, _lease_interval, _next_step_hint, _parse_seeds,
    _parse_task_ids, _task_exit_code, _to_ascii, format_ascii_table,
)


class CliHelpersTests(unittest.TestCase):
    def test_next_step_hint_budget(self):
        self.assertIn("resume", _next_step_hint("budget reached").lower())

    def test_is_budget_text(self):
        self.assertTrue(_is_budget_text("daily cost limit reached"))
        self.assertFalse(_is_budget_text("lease lost"))

    def test_task_exit_code(self):
        self.assertEqual(_task_exit_code({"status": "completed"}), 0)
        self.assertEqual(_task_exit_code({"status": "paused", "error": "budget reached"}), 3)

    def test_to_ascii(self):
        self.assertEqual(_to_ascii("äöü"), "aeoeue")

    def test_parse_seeds(self):
        self.assertEqual(_parse_seeds("1, 2,2"), [1, 2])
        with self.assertRaises(ValueError):
            _parse_seeds("")

    def test_parse_task_ids(self):
        self.assertIsNone(_parse_task_ids(None))
        self.assertEqual(_parse_task_ids("a, b"), ["a", "b"])
        with self.assertRaises(ValueError):
            _parse_task_ids("   ")

    def test_lease_interval_range(self):
        rng = random.Random(1)
        value = _lease_interval(3.0, rng=rng)
        self.assertGreaterEqual(value, 0.02)

    def test_format_ascii_table(self):
        table = format_ascii_table(["A"], [["x"]])
        self.assertIn("| A |", table)
        self.assertIn("| x |", table)


if __name__ == "__main__":
    unittest.main()