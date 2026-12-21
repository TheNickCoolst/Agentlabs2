import tempfile
import unittest
from pathlib import Path

from agentlab.evolve import (
    CANDIDATE_LIBRARY, adoption_decision, compact_metrics, run_evolution, run_isolated_eval,
)
from agentlab.types import Policy


def metrics(quality=1.0, success=1.0, tokens=300.0, wall=50.0, tasks=8):
    return {"tasks": tasks, "runs": tasks, "success_rate": success, "mean_quality": quality,
            "tokens_per_task": tokens, "mean_wall_ms": wall, "error_rate": 0.0}


class PolicyValidationTests(unittest.TestCase):
    def test_valid_policies(self):
        self.assertEqual(Policy.from_dict({"explore": {"code": 3}}).explore, {"code": 3})
        self.assertEqual(Policy.from_dict({"explore": {"code": 1}}).explore, {})
        self.assertEqual(Policy.from_dict(None), Policy())
        self.assertEqual(Policy.from_dict({}).to_dict(),
                         {"explore": {}, "prompt_strategy": "ucb"})

    def test_invalid_policies_rejected(self):
        bad = [
            {"unknown": 1},
            {"explore": []},
            {"explore": {"shell": 2}},
            {"explore": {"code": 0}},
            {"explore": {"code": 6}},
            {"explore": {"code": True}},
            {"explore": {"code": 2.0}},
            {"prompt_strategy": "magic"},
            "not a dict",
        ]
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    Policy.from_dict(value)


class AdoptionGateTests(unittest.TestCase):
    def test_rejects_quality_loss(self):
        adopted, reason = adoption_decision(metrics(), metrics(quality=0.95, success=0.95, tokens=100))
        self.assertFalse(adopted)
        self.assertIn("lower", reason)

    def test_accepts_equal_quality_with_token_savings(self):
        adopted, reason = adoption_decision(metrics(tokens=400), metrics(tokens=300, wall=52))
        self.assertTrue(adopted)
        self.assertIn("fewer tokens", reason)

    def test_rejects_token_savings_with_too_much_latency(self):
        adopted, reason = adoption_decision(metrics(tokens=400, wall=50), metrics(tokens=300, wall=70))
        self.assertFalse(adopted)

    def test_rejects_tie(self):
        adopted, reason = adoption_decision(metrics(tokens=400), metrics(tokens=400))
        self.assertFalse(adopted)

    def test_quality_gain_with_token_guard(self):
        adopted, _ = adoption_decision(metrics(quality=0.8, success=0.8, tokens=100),
                                       metrics(quality=0.9, success=0.9, tokens=120))
        self.assertTrue(adopted)
        adopted, _ = adoption_decision(metrics(quality=0.8, success=0.8, tokens=100),
                                       metrics(quality=0.9, success=0.9, tokens=126))
        self.assertFalse(adopted)

    def test_task_count_mismatch_is_rejected(self):
        adopted, _ = adoption_decision(metrics(), metrics(tokens=10, tasks=7))
        self.assertFalse(adopted)

    def test_rejects_token_savings_below_two_percent(self):
        adopted, reason = adoption_decision(metrics(tokens=400), metrics(tokens=395))
        self.assertFalse(adopted)
        self.assertIn("below the 2% threshold", reason)
        adopted, _ = adoption_decision(metrics(tokens=400), metrics(tokens=392))
        self.assertTrue(adopted)

    def test_gate_uses_paired_mean_latency(self):
        base = metrics(tokens=400, wall=50.0)
        base["median_wall_ms"] = 4.0
        candidate = metrics(tokens=300, wall=57.5)  # exactly +15% of base mean
        candidate["median_wall_ms"] = 9.0  # noisy median must not override the paired mean
        adopted, reason = adoption_decision(base, candidate)
        self.assertTrue(adopted, reason)
        self.assertIn("mean latency within +15%", reason)
        candidate["median_wall_ms"] = 1.0
        candidate["mean_wall_ms"] = 57.6
        adopted, reason = adoption_decision(base, candidate)
        self.assertFalse(adopted)
        self.assertIn("mean latency", reason)

    def test_quality_gain_rejects_latency_explosion(self):
        base = metrics(quality=0.8, success=0.8, tokens=100, wall=50.0)
        candidate = metrics(quality=0.9, success=0.9, tokens=110, wall=70.0)
        adopted, reason = adoption_decision(base, candidate)
        self.assertFalse(adopted)
        self.assertIn("latency", reason)

    def test_compact_metrics_includes_medians(self):
        summary = {"tasks": 8, "runs": 24, "success_rate": 1.0, "mean_quality": 1.0,
                   "mean_tokens_per_task": 301.0, "median_tokens_per_task": 280.0,
                   "mean_wall_ms": 30.0, "median_wall_ms": 20.0, "error_rate": 0.0}
        compact = compact_metrics(summary)
        self.assertEqual(compact["median_wall_ms"], 20.0)
        self.assertEqual(compact["median_tokens_per_task"], 280.0)
        self.assertEqual(compact["mean_wall_ms"], 30.0)


class IsolatedEvolutionTests(unittest.TestCase):
    def test_isolated_eval_runs_and_reports(self):
        result = run_isolated_eval(Policy(explore={}), split="dev", seed=0, repeats=1, timeout_s=60)
        self.assertTrue(result.get("ok"), result.get("error"))
        summary = result["summary"]
        self.assertEqual(summary["tasks"], 20)
        self.assertEqual(summary["success_rate"], 1.0)
        self.assertEqual(result["policy"], {"explore": {}, "prompt_strategy": "ucb"})

    def test_paired_isolated_eval_returns_baseline_and_candidate(self):
        base = Policy(explore={"code": 2}, prompt_strategy="ucb")
        candidate = Policy(explore={}, prompt_strategy="fixed_base")
        result = run_isolated_eval(candidate, split="dev", seed=0, repeats=1, timeout_s=60,
                                   baseline_policy=base)
        self.assertTrue(result.get("ok"), result.get("error"))
        self.assertEqual(result["policy"], candidate.to_dict())
        self.assertEqual(result["baseline_policy"], base.to_dict())
        self.assertEqual(result["summary"]["tasks"], 20)
        self.assertEqual(result["baseline_summary"]["tasks"], 20)
        self.assertEqual(result["summary"]["runs"], 20)
        self.assertEqual(result["baseline_summary"]["runs"], 20)
        self.assertLess(result["summary"]["mean_tokens_per_task"],
                        result["baseline_summary"]["mean_tokens_per_task"])

    def test_evolution_adopts_first_improvement(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_evolution(tmp, seed=0, split="dev", max_candidates=1, timeout_s=60)
            self.assertEqual(result["active_policy"],
                             {"explore": {}, "prompt_strategy": "ucb"})
            self.assertEqual(result["repeats"], 3)
            self.assertEqual(result["gate"]["min_token_savings"], 0.02)
            self.assertEqual(result["gate"]["max_latency_increase"], 0.15)
            self.assertEqual(result["gate"]["latency_metric"],
                             "paired mean wall latency per task")
            self.assertEqual(len(result["experiments"]), 1)
            exp = result["experiments"][0]
            self.assertTrue(exp["adopted"], exp["reason"])
            self.assertTrue(exp["paired"])
            self.assertEqual(exp["metrics"]["mean_quality"], 1.0)
            self.assertIn("paired_baseline_metrics", exp)
            self.assertEqual(exp["paired_baseline_metrics"]["runs"], 60)
            self.assertLess(result["final_metrics"]["tokens_per_task"],
                            result["initial_metrics"]["tokens_per_task"])
            self.assertIn("median_wall_ms", result["final_metrics"])
            self.assertEqual(result["initial_metrics"]["runs"], 60)
            self.assertIn("subprocess", result["isolation"])
            from agentlab.types import Policy as P
            from agentlab.store import Store
            store = Store(Path(tmp) / "agentlab.db")
            try:
                self.assertEqual(store.get_active_policy(), P(explore={}))
                self.assertEqual(len(store.list_experiments()), 1)
            finally:
                store.close()

    def test_evolution_candidate_library_is_valid(self):
        self.assertEqual(len(CANDIDATE_LIBRARY), 6)
        for item in CANDIDATE_LIBRARY:
            Policy.from_dict(item["policy"]).validate()
            self.assertTrue(item["name"])


class CompactMetricsTests(unittest.TestCase):
    def test_compact_metrics_fills_defaults(self):
        compact = compact_metrics({"tasks": 2, "runs": 2, "mean_tokens_per_task": 10.0,
                                  "mean_wall_ms": 5.0})
        self.assertEqual(compact["tasks"], 2)
        self.assertEqual(compact["median_tokens_per_task"], 10.0)
        self.assertEqual(compact["median_wall_ms"], 5.0)
        self.assertEqual(compact["error_rate"], 1.0)


class AdoptionEdgeTests(unittest.TestCase):
    def test_no_comparable_candidate(self):
        adopted, reason = adoption_decision(metrics(), {})
        self.assertFalse(adopted)
        self.assertIn("no comparable", reason)

    def test_no_token_baseline(self):
        base = metrics(tokens=0)
        candidate = metrics(tokens=0, wall=10)
        adopted, reason = adoption_decision(base, candidate)
        self.assertFalse(adopted)
        self.assertIn("no token baseline", reason)


if __name__ == "__main__":
    unittest.main()
