import unittest

from agentlab.agents import compact_feedback
from agentlab.planner import plan_structured
from agentlab.tools import convert_units, date_solve, percent_solve
from agentlab.types import Budget, BudgetPaused, ToolError, Usage
from agentlab.budget import RunGuard
from agentlab.verification import verify_subtask


class NewVerifierTests(unittest.TestCase):
    def test_units_conversion_and_dimension_mismatch(self):
        self.assertEqual(convert_units("2.5", "km", "m"), "2500 m")
        self.assertEqual(convert_units("90", "min", "h"), "1.5 h")
        with self.assertRaises(ToolError) as ctx:
            convert_units("1", "km", "kg")
        self.assertIn("dimension mismatch", str(ctx.exception))
        with self.assertRaises(ToolError):
            convert_units("1", "parsec", "m")

    def test_units_verifier_rejects_wrong_dimension_and_accepts_correct(self):
        subtask = plan_structured("Convert: 2.5 km to m.").subtasks[0]
        self.assertTrue(verify_subtask(subtask, "2500 m").passed)
        wrong = verify_subtask(subtask, "2500 kg")
        self.assertFalse(wrong.passed)
        self.assertIn("incorrect unit", wrong.message)
        self.assertFalse(verify_subtask(subtask, "2500").passed)
        self.assertFalse(verify_subtask(subtask, "2.5 km").passed)

    def test_date_difference_shift_and_weekday(self):
        self.assertEqual(date_solve("difference", {"start": "2026-01-01", "end": "2026-02-01"}), "31")
        self.assertEqual(date_solve("difference", {"start": "2024-02-28", "end": "2024-03-01"}), "2")
        self.assertEqual(date_solve("add_days", {"start": "2024-02-28", "days": "1"}), "2024-02-29")
        self.assertEqual(date_solve("weekday", {"date": "2026-01-01"}), "Thursday")
        with self.assertRaises(ToolError):
            date_solve("weekday", {"date": "2026-13-40"})
        subtask = plan_structured("Date: Weekday of 2026-07-04.").subtasks[0]
        self.assertTrue(verify_subtask(subtask, "Saturday").passed)
        self.assertFalse(verify_subtask(subtask, "Friday").passed)
        diff = plan_structured(
            "Date: Days between 2026-01-01 and 2026-02-01.").subtasks[0]
        self.assertTrue(verify_subtask(diff, "31").passed)
        self.assertFalse(verify_subtask(diff, "30").passed)

    def test_percent_discount_and_interest(self):
        self.assertEqual(percent_solve("of", {"percent": "15", "value": "200"}), "30")
        self.assertEqual(percent_solve("discount", {"price": "120", "percent": "25"}), "90")
        self.assertEqual(percent_solve(
            "simple_interest", {"principal": "1000", "rate": "5", "years": "3"}), "150")
        with self.assertRaises(ToolError):
            percent_solve("discount", {"price": "120", "percent": "150"})
        with self.assertRaises(ToolError):
            percent_solve("unknown", {})
        subtask = plan_structured("Discount: price 80 with discount 10%.").subtasks[0]
        self.assertTrue(verify_subtask(subtask, "72").passed)
        self.assertFalse(verify_subtask(subtask, "8").passed)

    def test_compact_feedback_shrinks_retry_text(self):
        detail = "passed 1/3 code checks; failed check numbers 2, 3\n" + "expected 16, got 15 " * 60
        legacy = (f"Previous attempt failed (verification): {detail[:500]}\n"
                  "Correct the specific issue and satisfy verification before answering.")
        compact = compact_feedback("verification", detail)
        self.assertLess(len(compact), len(legacy))
        self.assertIn("Previous attempt failed (verification):", compact)
        self.assertIn("expected 16, got 15", compact)
        self.assertNotIn("\n", compact.splitlines()[0])
        self.assertLessEqual(len(compact.splitlines()[0]), 200)

    def test_daily_cost_reservation_blocks_parallel_overshoot(self):
        guard = RunGuard(Usage(), Budget(max_cost_usd=1.0, max_daily_cost_usd=0.10),
                         daily_cost_usd=0.06)
        reservation = guard.reserve_model_call(10, 0, cost_usd=0.04)
        with self.assertRaises(BudgetPaused) as ctx:
            guard.reserve_model_call(10, 0, cost_usd=0.02)
        self.assertIn("daily cost limit", str(ctx.exception))
        guard.settle_model_call(reservation, prompt_tokens=10, completion_tokens=0,
                                cost_usd=0.04, latency_ms=1.0)
        with self.assertRaises(BudgetPaused):
            guard.ensure_model_call()
        self.assertAlmostEqual(guard.snapshot().cost_usd, 0.04)


if __name__ == "__main__":
    unittest.main()
