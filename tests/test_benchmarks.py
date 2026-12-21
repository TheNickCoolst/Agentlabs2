import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from agentlab.benchmarks import (
    SingleAgentRunner, SystemSpec, aggregate_seed_summaries, canonical_compare,
    compare_summaries, evaluate_system, grade_rubric, grade_task, intervals_overlap, percentile,
    permutation_test, permutation_tests, render_multiseed_markdown,
    run_full_benchmark, run_multi_seed_benchmark, run_scalability, summarize_records,
    validate_benchmark_result,
)
from agentlab.corpus import CORPUS, BenchmarkTask, select_tasks, tasks_for_split
from agentlab.types import Policy, Usage
from agentlab.verification import parse_part_answers


class GradingTests(unittest.TestCase):
    def test_canonical_compare(self):
        self.assertTrue(canonical_compare("65", "65"))
        self.assertTrue(canonical_compare("65.0000001", "65"))
        self.assertFalse(canonical_compare("65.1", "65"))
        self.assertTrue(canonical_compare("TRUE", "true"))
        self.assertFalse(canonical_compare("false", "true"))
        self.assertTrue(canonical_compare("total=30; mean=7.5; range=6", "total=30; mean=7.50; range=6"))
        self.assertTrue(canonical_compare("mean=7.5; total=30; range=6", "total=30; mean=7.5; range=6"))
        self.assertFalse(canonical_compare("total=30; mean=7.5; range=7", "total=30; mean=7.5; range=6"))
        self.assertTrue(canonical_compare("ALPHA BETA", "ALPHA BETA"))
        self.assertFalse(canonical_compare("alpha beta", "ALPHA BETA"))
        self.assertFalse(canonical_compare("", "x"))

    def test_parse_part_answers(self):
        answer = "part1=65 | part2=word_count=5; sentence_count=1 | part3=total=30; mean=7.5"
        parsed = parse_part_answers(answer)
        self.assertEqual(parsed["part1"], "65")
        self.assertEqual(parsed["part2"], "word_count=5; sentence_count=1")
        self.assertEqual(parsed["part3"], "total=30; mean=7.5")
        self.assertEqual(parse_part_answers("no labels"), {})

    def test_grade_parts_partial_and_failed(self):
        task = BenchmarkTask("x", "multi_part", "test", "g", "parts",
                             {"part1": "65", "part2": "total=30; mean=7.5"})
        grade = grade_task(task, "part1=65 | part2=total=30; mean=8", "completed")
        self.assertFalse(grade["success"])
        self.assertAlmostEqual(grade["score"], 0.5)
        self.assertIn("part2", grade["detail"])
        failed = grade_task(task, "", "paused", "paused: step slice")
        self.assertEqual((failed["success"], failed["score"]), (False, 0.0))
        self.assertIn("paused", failed["detail"])

    def test_grade_code_partial(self):
        task = BenchmarkTask("c", "code", "test", "g", "code", tests=("f(1) == 2", "f(1) == 3"))
        grade = grade_task(task, "def f(x):\n    return x + 1", "completed")
        self.assertFalse(grade["success"])
        self.assertEqual(grade["score"], 0.5)
        grade_bad = grade_task(task, "def f(x):\n    return __import__('os')", "completed")
        self.assertFalse(grade_bad["success"])
        self.assertEqual(grade_bad["score"], 0.0)

    def test_t_c3_accepts_model_print_demos(self):
        task = next(t for t in CORPUS if t.id == "T-C3")
        answer = (
            "```python\ndef slugify(text):\n"
            "    import re\n"
            "    return re.sub(r'[^a-z0-9]+', '-', text.lower()).strip('-')\n\n"
            "print(slugify(\"Agent Lab\"))\n"
            "print(slugify(\"Hello, World!\"))\n"
            "print(slugify(\"---\"))\n"
            "print(slugify(\"Version 2.0\"))\n```"
        )
        grade = grade_task(task, answer, "completed")
        self.assertTrue(grade["success"], grade)
        self.assertEqual(grade["score"], 1.0)
        self.assertEqual(grade["detail"], "code checks 4/4")


class CorpusTests(unittest.TestCase):
    def test_corpus_integrity(self):
        ids = [t.id for t in CORPUS]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(len(set(t.goal for t in CORPUS)), len(CORPUS))
        self.assertEqual(len(CORPUS), 100)
        self.assertEqual(len(tasks_for_split("dev")), 20)
        self.assertEqual(len(tasks_for_split("test")), 80)
        self.assertEqual(len(tasks_for_split("all")), 100)
        for task in CORPUS:
            self.assertIn(task.category, ("multi_part", "single_part", "code",
                                          "units", "datetime", "percent"))
            self.assertTrue(task.goal.strip())
            if task.grading == "parts":
                self.assertIsInstance(task.expected, dict)
                self.assertGreaterEqual(len(task.expected), 2)
                for idx in range(1, len(task.expected) + 1):
                    self.assertIn(f"part{idx}", task.expected)
            elif task.grading == "code":
                self.assertGreaterEqual(len(task.tests), 3)
                self.assertIsNone(task.expected)
            else:
                self.assertIsInstance(task.expected, str)
        categories = {t.category for t in tasks_for_split("test")}
        self.assertEqual(categories, {"multi_part", "single_part", "code",
                                      "units", "datetime", "percent"})

    def test_corpus_ground_truth_is_solved_by_offline_agent(self):
        records = evaluate_system(SystemSpec("agentlab", "agentlab", Policy(explore={})),
                                  CORPUS, seed=7, repeats=1)
        failures = [(r["task_id"], r["status"], r["detail"]) for r in records if not r["success"]]
        self.assertEqual(failures, [])
        self.assertTrue(all(r["score"] == 1.0 for r in records))


class RunnerTests(unittest.TestCase):
    def test_single_agent_runner(self):
        runner = SingleAgentRunner()
        failed = runner.run("Complete all parts.\n(1) Calculate: 1 + 1.\n(2) Calculate: 2 + 2.\n")
        self.assertEqual(failed["status"], "failed")
        self.assertIn("multi-part", failed["error"])
        self.assertEqual(failed["usage"]["model_calls"], 1)
        calc = runner.run("What is 17 * 6 + 45 / 9?")
        self.assertEqual((calc["status"], calc["answer"]), ("completed", "107"))
        self.assertGreater(calc["usage"]["prompt_tokens"], 0)
        self.assertEqual(calc["usage"]["tool_calls"], 0)

    def test_evaluate_system_and_summary(self):
        task = next(t for t in CORPUS if t.id == "T-M1")
        single_records = evaluate_system(SystemSpec("single", "single", None), [task], seed=1, repeats=1)
        multi_records = evaluate_system(SystemSpec("agentlab", "agentlab", Policy(explore={})),
                                        [task], seed=1, repeats=1)
        self.assertFalse(single_records[0]["success"])
        self.assertEqual(single_records[0]["score"], 0.0)
        self.assertTrue(multi_records[0]["success"], multi_records[0]["detail"])
        self.assertEqual(multi_records[0]["score"], 1.0)
        self.assertEqual(multi_records[0]["model_calls"], 3)
        summary = summarize_records(multi_records)
        self.assertEqual(summary["success_rate"], 1.0)
        self.assertEqual(summary["mean_quality"], 1.0)
        self.assertEqual(summary["error_rate"], 0.0)
        self.assertIn("multi_part", summary["categories"])

    def test_summary_pass_all_repeats(self):
        def rec(task_id, repeat, success, tokens=100):
            return {"system": "s", "task_id": task_id, "category": "multi_part",
                    "repeat": repeat, "status": "completed" if success else "failed",
                    "success": success, "score": 1.0 if success else 0.0, "tokens": tokens,
                    "prompt_tokens": tokens, "completion_tokens": 0, "model_calls": 1,
                    "tool_calls": 0, "agents": 1, "cost_usd": 0.0, "backend_latency_ms": 0.0,
                    "wall_ms": 10.0, "cpu_ms": 1.0, "detail": "", "answer_preview": "", "error": ""}
        records = [rec("a", 0, True), rec("a", 1, True), rec("b", 0, True), rec("b", 1, False),
                   rec("c", 0, False), rec("c", 1, False)]
        summary = summarize_records(records)
        self.assertEqual(summary["success_rate"], 0.5)
        self.assertAlmostEqual(summary["pass_all_repeats_rate"], 1 / 3, places=4)
        self.assertAlmostEqual(summary["pass_any_repeat_rate"], 2 / 3, places=4)
        self.assertAlmostEqual(summary["repeat_consistency"], 2 / 3, places=4)
        self.assertEqual(summary["error_rate"], 0.5)
        self.assertEqual(summary["tokens_per_success"], 200.0)  # 600 tokens / 3 successes
        ci = summary["ci95"]
        self.assertIn("bootstrap", ci["method"])
        self.assertLessEqual(ci["success_rate"][0], 0.5)
        self.assertGreaterEqual(ci["success_rate"][1], 0.5)
        self.assertLessEqual(ci["mean_tokens_per_task"][0], 100.0)
        self.assertGreaterEqual(ci["mean_tokens_per_task"][1], 100.0)
        self.assertEqual(summary["p50_wall_ms"], 10.0)
        self.assertEqual(summary["p90_wall_ms"], 10.0)
        self.assertEqual(summary["p95_wall_ms"], 10.0)

    def test_compare_summaries_flags_regressions_and_ignores_improvements(self):
        previous = {
            "agentlab": {"success_rate": 1.0, "mean_quality": 1.0, "mean_tokens_per_task": 300.0},
            "single": {"success_rate": 0.5, "mean_quality": 0.5, "mean_tokens_per_task": 100.0},
        }
        current = {
            "agentlab": {"success_rate": 1.0, "mean_quality": 1.0, "mean_tokens_per_task": 301.0},
            "single": {"success_rate": 0.4, "mean_quality": 0.5, "mean_tokens_per_task": 110.0},
        }
        result = compare_summaries(current, previous)
        self.assertFalse(result["ok"])
        by_name = {row["system"]: row for row in result["rows"]}
        self.assertTrue(by_name["agentlab"]["ok"])
        self.assertFalse(by_name["single"]["ok"])
        self.assertEqual(by_name["single"]["success_delta"], -0.1)
        self.assertEqual(by_name["single"]["tokens_delta_pct"], 10.0)
        self.assertEqual(len(result["regressions"]), 1)
        shorter = compare_summaries(
            {"agentlab": {"success_rate": 1.0, "mean_quality": 1.0, "mean_tokens_per_task": 100.0}},
            {"agentlab": {"success_rate": 1.0, "mean_quality": 1.0, "mean_tokens_per_task": 300.0}})
        self.assertTrue(shorter["ok"])
        self.assertEqual(shorter["rows"][0]["tokens_delta_pct"], -66.67)
        quality_drop = compare_summaries(
            {"agentlab": {"success_rate": 1.0, "mean_quality": 0.9, "mean_tokens_per_task": 300.0}},
            previous)
        self.assertFalse(quality_drop["ok"])
        self.assertIn("quality dropped", quality_drop["regressions"][0])

    def test_aggregate_seed_summaries_reports_variance_and_ci(self):
        per_seed = [
            {"seed": 1, "summaries": {"agentlab": {"success_rate": 1.0,
                                                "mean_quality": 1.0,
                                                "mean_tokens_per_task": 300.0}}},
            {"seed": 2, "summaries": {"agentlab": {"success_rate": 0.9,
                                                "mean_quality": 0.95,
                                                "mean_tokens_per_task": 320.0}}},
        ]
        agg = aggregate_seed_summaries(per_seed)
        self.assertEqual(agg["seeds"], 2)
        cell = agg["systems"]["agentlab"]["metrics"]["mean_tokens_per_task"]
        self.assertEqual(cell["mean"], 310.0)
        self.assertGreater(cell["std"], 0.0)
        self.assertEqual(cell["min"], 300.0)
        self.assertEqual(cell["max"], 320.0)
        lo, hi = cell["ci95"]
        self.assertLess(lo, 310.0)
        self.assertGreater(hi, 310.0)

    def test_percentile_interpolation_and_bounds(self):
        self.assertEqual(percentile([], 0.5), 0.0)
        self.assertEqual(percentile([7.0], 0.95), 7.0)
        values = [10.0, 20.0, 30.0, 40.0]
        self.assertEqual(percentile(values, 0.0), 10.0)
        self.assertEqual(percentile(values, 1.0), 40.0)
        self.assertEqual(percentile(values, 0.5), 25.0)
        self.assertAlmostEqual(percentile(values, 0.9), 37.0)
        summary = summarize_records([
            {"system": "s", "task_id": f"t{i}", "category": "single_part", "repeat": 0,
             "status": "completed", "success": True, "score": 1.0, "tokens": 10,
             "prompt_tokens": 10, "completion_tokens": 0, "model_calls": 1, "tool_calls": 0,
             "agents": 1, "cost_usd": 0.0, "backend_latency_ms": 0.0, "wall_ms": wall,
             "cpu_ms": 1.0, "detail": "", "answer_preview": "", "error": ""}
            for i, wall in enumerate([10.0, 20.0, 30.0, 40.0])
        ])
        self.assertEqual(summary["p50_wall_ms"], 25.0)
        self.assertEqual(summary["p90_wall_ms"], 37.0)
        self.assertEqual(summary["p95_wall_ms"], 38.5)

    def test_bootstrap_ci_is_deterministic_and_brackets_mean(self):
        from agentlab.benchmarks import bootstrap_ci
        values = [1.0, 0.0, 1.0, 1.0, 0.0, 1.0]
        first = bootstrap_ci(values, resamples=200, seed=7)
        second = bootstrap_ci(values, resamples=200, seed=7)
        self.assertEqual(first, second)
        mean = sum(values) / len(values)
        self.assertLessEqual(first[0], mean)
        self.assertGreaterEqual(first[1], mean)
        self.assertEqual(bootstrap_ci([]), [0.0, 0.0])

    def test_only_selection_and_jsonl_partial_report(self):
        selected = select_tasks("test", ["T-S1", "T-M1"])
        self.assertEqual([t.id for t in selected], ["T-S1", "T-M1"])
        with self.assertRaises(ValueError):
            select_tasks("test", ["NOPE"])
        with tempfile.TemporaryDirectory() as tmp:
            jsonl = Path(tmp) / "records.jsonl"
            fake_evolution = {"active_policy": Policy().to_dict()}
            with patch("agentlab.evolve.run_evolution", return_value=fake_evolution):
                result = run_full_benchmark(only=["T-S1"], repeats=1, include_scalability=False,
                                            jsonl_path=jsonl)
            self.assertEqual(result["meta"]["task_count"], 1)
            self.assertEqual(result["meta"]["only"], ["T-S1"])
            self.assertEqual({r["task_id"] for r in result["records"]}, {"T-S1"})
            lines = [line for line in jsonl.read_text(encoding="utf-8").splitlines()
                     if line.strip()]
            self.assertEqual(len(lines), len(result["records"]))
            decoded = [json.loads(line) for line in lines]
            self.assertEqual([row["task_id"] for row in decoded],
                             [row["task_id"] for row in result["records"]])

    def test_benchmark_json_schema_accepts_run_and_rejects_missing_keys(self):
        fake_evolution = {"active_policy": Policy().to_dict()}
        with patch("agentlab.evolve.run_evolution", return_value=fake_evolution):
            result = run_full_benchmark(only=["T-S1"], repeats=1, include_scalability=False)
        self.assertEqual(validate_benchmark_result(result), [])
        profile = result["verifier_profile"]
        self.assertGreater(profile["repeats"], 0)
        for kind, entry in profile["verifiers"].items():
            with self.subTest(kind=kind):
                self.assertTrue(entry["ok"])
                self.assertGreater(entry["cpu_ms"], 0.0)
                self.assertGreater(entry["peak_rss_kb"], 0.0)
                self.assertEqual(entry["calls"], profile["repeats"])
        broken = json.loads(json.dumps(result))
        del broken["meta"]
        self.assertTrue(validate_benchmark_result(broken))
        broken = json.loads(json.dumps(result))
        del broken["records"][0]["success"]
        self.assertTrue(validate_benchmark_result(broken))
        broken = json.loads(json.dumps(result))
        broken["verifier_profile"]["verifiers"]["calculate"].pop("peak_rss_kb")
        self.assertTrue(validate_benchmark_result(broken))
        broken = json.loads(json.dumps(result))
        broken["records"][0]["model_calls"] = "many"
        self.assertTrue(validate_benchmark_result(broken))

    def test_category_bootstrap_ci_and_overlap(self):
        def rec(task_id, category, success):
            return {"system": "s", "task_id": task_id, "category": category,
                    "repeat": 0, "status": "completed" if success else "failed",
                    "success": success, "score": 1.0 if success else 0.0, "tokens": 10,
                    "prompt_tokens": 10, "completion_tokens": 0, "model_calls": 1,
                    "tool_calls": 0, "agents": 1, "cost_usd": 0.0,
                    "backend_latency_ms": 0.0, "wall_ms": 10.0, "cpu_ms": 1.0,
                    "detail": "", "answer_preview": "", "error": ""}
        records = [rec("a", "code", True), rec("b", "code", False),
                   rec("c", "code", True), rec("d", "units", True)]
        summary = summarize_records(records)
        ci = summary["categories"]["code"]["ci95"]
        self.assertIn("bootstrap", ci["method"])
        mean = 2 / 3
        self.assertLessEqual(ci["success_rate"][0], mean + 1e-9)
        self.assertGreaterEqual(ci["success_rate"][1], mean - 1e-9)
        self.assertIn("ci95", summary["categories"]["units"])
        self.assertTrue(intervals_overlap([0.1, 0.5], [0.4, 0.8]))
        self.assertFalse(intervals_overlap([0.1, 0.5], [0.6, 0.8]))

    def test_task_and_total_timeout_abort_under_two_seconds(self):
        task = BenchmarkTask("slow", "single_part", "test", "What is 1 + 1?", "scalar", "2")
        task2 = BenchmarkTask("slow2", "single_part", "test", "What is 2 + 2?", "scalar", "4")

        def slow_run(runner, goal):
            time.sleep(3.0)
            return {"status": "completed", "answer": "2", "error": "",
                    "usage": Usage().to_dict()}

        started = time.perf_counter()
        with patch.object(SingleAgentRunner, "run", slow_run):
            records = evaluate_system(SystemSpec("single", "single", None), [task], seed=1,
                                      repeats=1, task_timeout_s=0.1)
        self.assertLess(time.perf_counter() - started, 2.0)
        self.assertEqual(records[0]["status"], "timeout")
        self.assertFalse(records[0]["success"])
        self.assertIn("timeout after", records[0]["error"])
        started = time.perf_counter()
        with patch.object(SingleAgentRunner, "run", slow_run):
            records = evaluate_system(SystemSpec("single", "single", None), [task, task2],
                                      seed=1, repeats=1, total_timeout_s=0.1)
        self.assertLess(time.perf_counter() - started, 2.0)
        self.assertEqual([row["status"] for row in records], ["timeout", "timeout"])
        self.assertIn("total benchmark timeout", records[1]["error"])

    def test_freetext_leakage_check_fails_on_leak(self):
        from agentlab.freetext import check_freetext_leakage, validate_no_leakage
        rubric = ({"name": "exact_answer", "type": "fullmatch", "pattern": r"42[.!]?"},)
        leaky = BenchmarkTask("leaky", "freetext", "online", "What is 42? Answer with the number.",
                              "rubric", rubric=rubric)
        clean = BenchmarkTask("clean", "freetext", "online", "What is 6 multiplied by 7?",
                              "rubric", rubric=rubric)
        self.assertTrue(check_freetext_leakage(leaky)["leaked"])
        self.assertFalse(check_freetext_leakage(clean)["leaked"])
        with self.assertRaises(ValueError):
            validate_no_leakage([leaky])
        self.assertEqual(validate_no_leakage([clean]), ["clean"])

    def test_permutation_test_is_deterministic_and_notes_multiple_testing(self):
        first = [1.0] * 10
        second = [0.0] * 10
        a = permutation_test(first, second, resamples=200, seed=7)
        b = permutation_test(first, second, resamples=200, seed=7)
        self.assertEqual(a, b)
        self.assertEqual(a["observed_diff"], 1.0)
        self.assertLess(a["p_value"], 0.05)
        self.assertTrue(a["significant"])
        self.assertFalse(permutation_test([], [], seed=1)["ok"])
        records = [
            {"system": "a", "task_id": f"t{i}", "score": 1.0} for i in range(5)
        ] + [
            {"system": "b", "task_id": f"t{i}", "score": 0.0} for i in range(5)
        ] + [
            {"system": "c", "task_id": f"t{i}", "score": 1.0 if i % 2 else 0.0}
            for i in range(5)
        ]
        report = permutation_tests(records, resamples=100, seed=11)
        self.assertEqual(report["tests"], 3)
        self.assertEqual(len(report["pairs"]), 3)
        self.assertIn("Bonferroni", report["multiple_testing_note"])
        self.assertEqual((report["pairs"][0]["first"], report["pairs"][0]["second"]),
                         ("a", "b"))
        self.assertAlmostEqual(report["corrected_alpha"], round(0.05 / 3, 6))
        self.assertIn("significant_bonferroni", report["pairs"][0])
        self.assertEqual(report, permutation_tests(records, resamples=100, seed=11))

    def test_multi_seed_with_repeats_counts_all_runs(self):
        calls = []

        def fake_full(**kwargs):
            calls.append(kwargs)
            runs = kwargs["repeats"] * 2
            return {
                "meta": {"task_count": 2, "systems": [
                    {"name": "agentlab", "kind": "agentlab", "parallel": 4,
                     "policy": None, "description": ""}]},
                "evolution": {"active_policy": {}},
                "summaries": {"agentlab": {"success_rate": 1.0, "mean_quality": 1.0,
                                           "mean_tokens_per_task": 100.0, "runs": runs}},
            }

        with patch("agentlab.benchmarks.run_full_benchmark", side_effect=fake_full):
            result = run_multi_seed_benchmark(seeds=[1, 2], repeats=2, split="test")
        self.assertEqual([call["repeats"] for call in calls], [2, 2])
        self.assertEqual(result["meta"]["repeats"], 2)
        self.assertEqual(result["meta"]["total_runs"], 8)
        self.assertEqual(result["variance"]["systems"]["agentlab"]["runs"], 8)
        self.assertEqual(result["variance"]["seeds"], 2)
        self.assertEqual(result["per_seed"][0]["runs"], 4)
        markdown = render_multiseed_markdown(result)
        self.assertIn("Läufe gesamt:** 8", markdown)
        self.assertIn("| 1 |", markdown)

    def test_small_scalability_run(self):
        result = run_scalability(parts=(2, 4), parallel=(1, 4), repeats=1, seed=1)
        self.assertEqual(result["summary"]["1"]["success_rate"], 1.0)
        self.assertEqual(result["summary"]["4"]["success_rate"], 1.0)
        self.assertEqual(len(result["records"]), 4)
        self.assertEqual(result["summary"]["4"]["by_parts"]["4"]["mean_tokens"] > 0, True)

    def test_cost_calibration_reports_deviation(self):
        from agentlab.benchmarks import cost_calibration
        records = [{"cost_usd": 0.1, "prompt_tokens": 100, "completion_tokens": 0}]
        result = cost_calibration(records, prompt_cost_per_1k=1.0)
        self.assertEqual(result["records"], 1)
        self.assertAlmostEqual(result["estimated_cost_usd"], 0.1)
        self.assertAlmostEqual(result["deviation_usd"], 0.0)


class RubricAndValidationTests(unittest.TestCase):
    def test_grade_rubric_contains_and_word_count(self):
        checks = [{"type": "contains", "pattern": "plan"},
                  {"type": "word_count", "min": 2, "max": 10}]
        result = grade_rubric("Agents plan and verify", checks)
        self.assertTrue(result["success"])
        self.assertEqual(result["score"], 1.0)
        empty = grade_rubric("", checks)
        self.assertFalse(empty["success"])
        self.assertEqual(empty["score"], 0.0)

    def test_validate_benchmark_result_root_and_missing_key(self):
        self.assertEqual(validate_benchmark_result("bad"), ["root must be an object"])
        result = validate_benchmark_result({})
        self.assertTrue(any("missing top-level key" in msg for msg in result))


if __name__ == "__main__":
    unittest.main()
