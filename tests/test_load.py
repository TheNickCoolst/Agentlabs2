import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor

from agentlab import AgentLab
from agentlab.types import Budget, Policy


class LoadTests(unittest.TestCase):
    def test_concurrent_tasks_share_one_app_and_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = AgentLab(tmp, offline_only=True, policy_override=Policy(explore={}))
            try:
                def run_one(i):
                    if i % 3 == 0:
                        goal = (
                            "Complete all parts. Report as part1=<answer> | part2=<answer> .\n"
                            f"(1) Calculate: {i} * 2 + 1.\n"
                            f"(2) Calculate: {i} * 3 + 1."
                        )
                        expected = f"part1={i * 2 + 1} | part2={i * 3 + 1}"
                    else:
                        goal = f"What is {i} * 3 + 1?"
                        expected = str(i * 3 + 1)
                    row = app.run(goal, budget=Budget(max_parallel=2, max_agents=32))
                    return row, expected

                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = list(pool.map(run_one, range(1, 13)))
                for row, expected in results:
                    self.assertEqual(row["status"], "completed", row.get("error"))
                    self.assertEqual(row["answer"], expected)
                tasks = app.store.list_tasks(limit=50)
                self.assertEqual(len(tasks), 12)
                self.assertTrue(all(t["status"] == "completed" for t in tasks))
                self.assertEqual(len({t["id"] for t in tasks}), 12)
                events = sum(len(app.store.list_events(t["id"])) for t in tasks)
                # 12 x (plan, run_started, task_completed) + 16 subtasks + 4 extra parts
                self.assertEqual(events, 56)
            finally:
                app.close()

    def test_wide_dag_with_24_parts(self):
        count = 24
        parts = "\n".join(f"({i}) Calculate: {i} * 2 + 1." for i in range(1, count + 1))
        goal = (
            "Complete all parts. Report as " + " | ".join(
                f"part{i}=<answer>" for i in range(1, count + 1)) + " .\n" + parts
        )
        with tempfile.TemporaryDirectory() as tmp:
            app = AgentLab(tmp, offline_only=True, policy_override=Policy(explore={}))
            try:
                started = time.perf_counter()
                row = app.run(goal, budget=Budget(max_parallel=8, max_agents=64,
                                                  max_tokens=100000, max_seconds=120))
                elapsed = time.perf_counter() - started
                self.assertEqual(row["status"], "completed", row.get("error"))
                self.assertEqual(row["answer"].count(" | "), count - 1)
                self.assertIn(f"part{count}={count * 2 + 1}", row["answer"])
                self.assertEqual(row["usage"]["model_calls"], count)
                self.assertEqual(row["usage"]["agents"], count + 1)
                total_tokens = row["usage"]["prompt_tokens"] + row["usage"]["completion_tokens"]
                self.assertLess(total_tokens, 4500)  # scoped prompts: linear, not O(n^2)
                self.assertLess(elapsed, 20.0)
                self.assertEqual(len(app.store.list_subtasks(row["id"])), count + 1)
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
