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


class IsolatedEvolutionTests(unittest.TestCase):
    def test_isolated_eval_runs_and_reports(self):
        result = run_isolated_eval(Policy(explore={}), split="dev", seed=0, repeats=1, timeout_s=60)
        self.assertTrue(result.get("ok"), result.get("error"))
        summary = result["summary"]
        self.assertEqual(summary["tasks"], 8)
        self.assertEqual(summary["success_rate"], 1.0)
        self.assertEqual(result["policy"], {"explore": {}, "prompt_strategy": "ucb"})

    def test_evolution_adopts_first_improvement(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = run_evolution(tmp, seed=0, split="dev", max_candidates=1, timeout_s=60)
            self.assertEqual(result["active_policy"],
                             {"explore": {}, "prompt_strategy": "ucb"})
            self.assertEqual(len(result["experiments"]), 1)
            exp = result["experiments"][0]
            self.assertTrue(exp["adopted"], exp["reason"])
            self.assertEqual(exp["metrics"]["mean_quality"], 1.0)
            self.assertLess(result["final_metrics"]["tokens_per_task"],
                            result["initial_metrics"]["tokens_per_task"])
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


if __name__ == "__main__":
    unittest.main()
