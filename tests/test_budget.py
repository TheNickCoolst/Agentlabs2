import unittest

from agentlab.budget import RunGuard
from agentlab.types import Budget, BudgetPaused, Usage


class BudgetTests(unittest.TestCase):
    def test_budget_warning_invalid_fraction(self):
        guard = RunGuard(Usage(), Budget())
        with self.assertRaises(ValueError):
            guard.budget_warning(0.0)

    def test_budget_warning_rejects_fraction_one(self):
        guard = RunGuard(Usage(), Budget())
        with self.assertRaises(ValueError):
            guard.budget_warning(1.0)

    def test_ensure_model_call_token_budget(self):
        usage = Usage(prompt_tokens=10)
        guard = RunGuard(usage, Budget(max_tokens=10))
        with self.assertRaises(BudgetPaused):
            guard.ensure_model_call()

    def test_add_agents_over_limit_reverts(self):
        guard = RunGuard(Usage(), Budget(max_agents=1))
        guard.add_agents(1)
        with self.assertRaises(BudgetPaused):
            guard.add_agents(1)
        self.assertEqual(guard.usage.agents, 1)

    def test_reserve_daily_cost_limit(self):
        usage = Usage(cost_usd=0.0)
        budget = Budget(max_cost_usd=10.0, max_daily_cost_usd=0.5)
        guard = RunGuard(usage, budget, daily_cost_usd=0.4)
        with self.assertRaises(BudgetPaused):
            guard.reserve_model_call(1, 1, cost_usd=0.2)

    def test_release_reservation(self):
        guard = RunGuard(Usage(), Budget(max_tokens=100))
        reservation = guard.reserve_model_call(5, 5)
        guard.release_model_call(reservation)
        self.assertEqual(guard._reserved_tokens, 0)

    def test_budget_warning_once(self):
        usage = Usage(prompt_tokens=9)
        guard = RunGuard(usage, Budget(max_tokens=10))
        first = guard.budget_warning(0.8)
        second = guard.budget_warning(0.8)
        self.assertIsNotNone(first)
        self.assertIsNone(second)


if __name__ == "__main__":
    unittest.main()