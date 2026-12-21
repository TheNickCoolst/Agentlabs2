import unittest

from agentlab.agents import AgentFactory, compact_feedback, retry_expectation, seed_for
from agentlab.types import Subtask


class AgentsTests(unittest.TestCase):
    def test_retry_expectation(self):
        expected, received = retry_expectation("expected 5 got 7")
        self.assertEqual((expected, received), ("5", "7"))
        self.assertEqual(retry_expectation("no match here"), ("", ""))

    def test_compact_feedback_empty_lines(self):
        text = compact_feedback("verification", "\n   \n", limit=10)
        self.assertIn("Previous attempt failed", text)

    def test_agent_factory_create(self):
        subtask = Subtask(id="s1", title="t", kind="calculate",
                          instruction="calc", inputs={}, depends_on=[])
        spec = AgentFactory().create(subtask)
        self.assertEqual(spec.role, "Quantitative Analyst")
        self.assertEqual(spec.allowed_tools, ["calculator"])

    def test_seed_for(self):
        self.assertIsInstance(seed_for(1, "a", "b"), int)


if __name__ == "__main__":
    unittest.main()