import unittest

from agentlab.reporting import render_benchmark_markdown


class ReportingTests(unittest.TestCase):
    def test_render_benchmark_markdown_includes_systems_and_totals(self):
        result = {
            "meta": {
                "backend": "offline-v1",
                "split": "test",
                "task_count": 1,
                "repeats": 1,
                "seed": 7,
                "systems": [{"name": "agentlab", "kind": "multi", "parallel": 2,
                             "description": "test system"}],
            },
            "summaries": {
                "agentlab": {
                    "success_rate": 1.0, "mean_quality": 1.0, "mean_tokens_per_task": 10.0,
                    "tokens_per_success": 10.0, "error_rate": 0.0, "mean_wall_ms": 1.0,
                    "median_wall_ms": 1.0, "mean_cpu_ms": 0.5, "mean_model_calls": 1.0,
                    "mean_agents": 1.0, "pass_all_repeats_rate": 1.0, "repeat_consistency": 1.0,
                    "ci95": {"success_rate": [1.0, 1.0], "mean_tokens_per_task": [10.0, 10.0]},
                }
            },
        }
        text = render_benchmark_markdown(result)
        self.assertIn("# BENCHMARKS", text)
        self.assertIn("agentlab", text)
        self.assertIn("Gesamtergebnisse", text)


if __name__ == "__main__":
    unittest.main()