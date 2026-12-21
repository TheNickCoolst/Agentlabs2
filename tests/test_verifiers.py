import unittest

from agentlab.agents import compact_feedback
from agentlab.planner import plan_structured
from agentlab.tools import convert_units, date_solve, percent_solve, regex_solve
from agentlab.types import Budget, BudgetPaused, Subtask, ToolError, Usage, VerificationResult
from agentlab.budget import RunGuard
from agentlab.verification import (
    VERIFIER_REGISTRY, register_verifier, registered_verifiers, verify_subtask,
    metrics_equal,
)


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

    def test_statistics_csv_and_regex_verifiers(self):
        stats = plan_structured("Stats: 1, 2, 3, 4. Compute: variance, stddev, p50, p90.").subtasks[0]
        self.assertEqual(stats.kind, "statistics")
        self.assertTrue(verify_subtask(
            stats, "variance=1.25; stddev=1.118034; p50=2.5; p90=3.7").passed)
        wrong = verify_subtask(stats, "variance=1.25; stddev=1.118034; p50=2.6; p90=3.7")
        self.assertFalse(wrong.passed)
        self.assertIn("metric p50", wrong.message)

        csv_goal = (
            "CSV: name,score\nAnn,10\nBob,20\nCid,30\n"
            "Compute: rows, columns, sum(score), count(score>15)."
        )
        csv_sub = plan_structured(csv_goal).subtasks[0]
        self.assertEqual(csv_sub.kind, "csv")
        self.assertTrue(verify_subtask(
            csv_sub, "rows=3; columns=2; sum_score=60; count_score_gt_15=2").passed)
        bad_csv = verify_subtask(csv_sub, "rows=2; columns=2; sum_score=60; count_score_gt_15=2")
        self.assertFalse(bad_csv.passed)
        self.assertIn("metric rows", bad_csv.message)

        regex_sub = plan_structured('Regex: Count "\\d+" in "Order 12 and 345".').subtasks[0]
        self.assertEqual(regex_sub.kind, "regex")
        self.assertTrue(verify_subtask(regex_sub, "2").passed)
        bad_regex = verify_subtask(regex_sub, "3")
        self.assertFalse(bad_regex.passed)
        self.assertIn("expected '2', got '3'", bad_regex.message)
        replace_sub = plan_structured(
            'Regex: Replace "\\d+" with "#" in "Order 12 and 345".').subtasks[0]
        self.assertEqual(replace_sub.inputs["mode"], "replace")
        self.assertTrue(verify_subtask(replace_sub, "Order # and #").passed)

    def test_statistics_tolerance_csv_filter_and_regex_length_limit(self):
        stats = plan_structured(
            "Stats: 1, 2, 3, 4. Compute: variance, stddev, p50, p90, p95.").subtasks[0]
        self.assertTrue(verify_subtask(
            stats,
            "variance=1.2500004; stddev=1.1180344; p50=2.5; p90=3.7; p95=3.85").passed)
        self.assertFalse(verify_subtask(
            stats,
            "variance=1.26; stddev=1.118034; p50=2.5; p90=3.7; p95=3.85").passed)
        csv_goal = (
            "CSV: name,score\nAnn,10\nBob,20\nCid,30\n"
            "Compute: rows, columns, sum(score), count(score>15), filter(score>=20)."
        )
        csv_sub = plan_structured(csv_goal).subtasks[0]
        self.assertTrue(verify_subtask(
            csv_sub,
            "rows=3; columns=2; sum_score=60; count_score_gt_15=2; "
            "count_score_gte_20=2").passed)
        regex_sub = plan_structured(
            'Regex: Replace "\\d+" with "#" in "Order 12 and 345".').subtasks[0]
        self.assertTrue(verify_subtask(regex_sub, "Order # and #").passed)
        with self.assertRaises(ToolError) as ctx:
            regex_solve("count", "a" * 201, "abc")
        self.assertIn("pattern is too long", str(ctx.exception))
        with self.assertRaises(ToolError) as ctx:
            regex_solve("count", "".join(["(a+", ")+$"]), "a" * 80 + "!")
        self.assertIn("unsafe regex rejected", str(ctx.exception))

    def test_verifier_registry_allows_new_kind_without_editing_dispatch(self):
        builtin = ("calculate", "text_stats", "text_transform", "dataset", "logic",
                   "units", "datetime", "percent", "statistics", "csv", "regex",
                   "hash", "sort", "code", "synthesize", "general")
        for kind in builtin:
            self.assertIn(kind, registered_verifiers())
        kind = "echo_registry_test"
        self.assertNotIn(kind, registered_verifiers())

        @register_verifier(kind)
        def _echo(subtask, text, plan, dep_results):
            expected = str(subtask.inputs.get("expected", ""))
            ok = text == expected
            return VerificationResult(ok, 1.0 if ok else 0.0,
                                      "echo matched" if ok else f"expected {expected!r}")

        def _other(subtask, text, plan, dep_results):
            return VerificationResult(False, 0.0, "unused")

        try:
            self.assertIn(kind, registered_verifiers())
            subtask = Subtask(id="check", title="check", kind=kind, instruction="echo",
                              inputs={"expected": "hello"})
            self.assertTrue(verify_subtask(subtask, "hello").passed)
            self.assertFalse(verify_subtask(subtask, "nope").passed)
            with self.assertRaises(ValueError):
                register_verifier(kind)(_other)
        finally:
            VERIFIER_REGISTRY.pop(kind, None)
        self.assertNotIn(kind, registered_verifiers())

    def test_units_timezone_percent_hash_sort_verifiers(self):
        units = plan_structured("Convert: 2 GB to MB.").subtasks[0]
        self.assertEqual(units.kind, "units")
        self.assertTrue(verify_subtask(units, "2000 MB").passed)
        self.assertFalse(verify_subtask(units, "2000 KB").passed)
        micro = plan_structured("Convert: 2 ms to µs.").subtasks[0]
        self.assertEqual(micro.inputs["to_unit"], "µs")
        self.assertTrue(verify_subtask(micro, "2000 us").passed)
        self.assertFalse(verify_subtask(micro, "2 us").passed)

        tz = plan_structured(
            "Timezone: Offset difference between 2026-01-01T12:00:00+01:00 and "
            "2026-07-01T12:00:00+02:00.").subtasks[0]
        self.assertEqual(tz.inputs["mode"], "tz_offset_difference")
        self.assertTrue(verify_subtask(tz, "1").passed)
        self.assertFalse(verify_subtask(tz, "0").passed)

        compound = plan_structured(
            "Interest: principal 1000 at 5% for 3 years (compound).").subtasks[0]
        self.assertEqual(compound.inputs["mode"], "compound_interest")
        self.assertTrue(verify_subtask(compound, "1157.625").passed)
        self.assertFalse(verify_subtask(compound, "1150").passed)

        sha = plan_structured('Hash: SHA-256 of "abc".').subtasks[0]
        self.assertEqual(sha.kind, "hash")
        self.assertTrue(verify_subtask(
            sha, "BA7816BF8F01CFEA414140DE5DAE2223B00361A396177A9CB410FF61F20015AD").passed)
        self.assertFalse(verify_subtask(sha, "00").passed)
        crc = plan_structured('Hash: crc32 of "123456789".').subtasks[0]
        self.assertTrue(verify_subtask(crc, "cbf43926").passed)

        sort_sub = plan_structured("Sort: 3, -1, 2, 2. Compute: sorted, median.").subtasks[0]
        self.assertEqual(sort_sub.kind, "sort")
        self.assertTrue(verify_subtask(sort_sub, "sorted=-1, 2, 2, 3; median=2").passed)
        bad = verify_subtask(sort_sub, "sorted=-1, 2, 3, 3; median=2")
        self.assertFalse(bad.passed)
        self.assertIn("metric sorted", bad.message)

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

    def test_register_verifier_rejects_empty_kind(self):
        with self.assertRaises(ValueError):
            register_verifier("")

    def test_synthesize_verifier_requires_all_parts(self):
        plan = plan_structured("(1) Calculate: 1 + 1.\n(2) Calculate: 2 + 2.\n")
        synth = plan.subtask(plan.root_id)
        self.assertTrue(verify_subtask(synth, "part1=2 | part2=4", plan).passed)
        missing = verify_subtask(synth, "part1=2", plan)
        self.assertFalse(missing.passed)
        self.assertIn("missing parts", missing.message)

    def test_metrics_equal_reports_malformed(self):
        ok, msg = metrics_equal("a=1", "not a pair")
        self.assertFalse(ok)
        self.assertIn("malformed", msg)

    def test_code_verifier_syntax_error(self):
        subtask = Subtask("code", "code", "code", "", inputs={"function_name": "solve"})
        result = verify_subtask(subtask, "def solve(:\n    return 1")
        self.assertFalse(result.passed)
        self.assertIn("syntax error", result.message.lower())

    def test_code_verifier_checks_must_be_list(self):
        subtask = Subtask("code", "code", "code", "", inputs={"function_name": "solve", "tests": "bad"})
        result = verify_subtask(subtask, "def solve(x):\n    return x")
        self.assertFalse(result.passed)
        self.assertEqual(result.message, "code checks must be a list")


if __name__ == "__main__":
    unittest.main()
