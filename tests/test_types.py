import unittest

from agentlab.types import Budget, Plan, Subtask, Usage, VerificationResult


class TypesTests(unittest.TestCase):
    def test_usage_add(self):
        a = Usage(prompt_tokens=2, completion_tokens=3, cost_usd=0.1,
                  model_calls=1, tool_calls=2, latency_ms=5.0, agents=1)
        b = Usage(prompt_tokens=4, completion_tokens=1, cost_usd=0.2,
                  model_calls=2, tool_calls=1, latency_ms=3.0, agents=2)
        a.add(b)
        self.assertEqual(a.prompt_tokens, 6)
        self.assertEqual(a.completion_tokens, 4)
        self.assertAlmostEqual(a.cost_usd, 0.3)
        self.assertEqual(a.model_calls, 3)
        self.assertEqual(a.tool_calls, 3)
        self.assertAlmostEqual(a.latency_ms, 8.0)
        self.assertEqual(a.agents, 3)

    def test_budget_validation_errors(self):
        cases = {
            "max_cost_usd": -1,
            "max_daily_cost_usd": -1,
            "max_seconds": 0,
            "max_agents": 0,
            "max_parallel": 0,
            "max_attempts": 0,
            "max_steps": -1,
        }
        for field, value in cases.items():
            with self.subTest(field=field):
                with self.assertRaises(ValueError):
                    Budget(**{field: value})

    def test_plan_subtask_missing_raises(self):
        plan = Plan(goal="g", subtasks=[], root_id="r")
        with self.assertRaises(KeyError):
            plan.subtask("missing")

    def test_verification_result_to_dict(self):
        result = VerificationResult(passed=True, score=0.5, message="ok")
        self.assertEqual(result.to_dict(), {"passed": True, "score": 0.5, "message": "ok"})


if __name__ == "__main__":
    unittest.main()