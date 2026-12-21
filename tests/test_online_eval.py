import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agentlab.app import AgentLab, build_router
from agentlab.benchmarks import grade_task, summarize_records
from agentlab.budget import RunGuard
from agentlab.corpus import BenchmarkTask
from agentlab.freetext import FREETEXT_TASKS, online_tasks
from agentlab.models import OpenAICompatibleBackend
from agentlab.online_eval import (
    cost_deviation, online_env, probe_openai_server, run_online_benchmark,
)
from agentlab.store import Store
from agentlab.tools import extract_python_code
from agentlab.types import Budget, BudgetPaused, ModelRequest, Subtask, Usage
from agentlab.verification import verify_subtask


class _OnlineHandler(BaseHTTPRequestHandler):
    requests = []

    def _send(self, payload, status=200):
        data = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/props":
            self._send({"build_info": "fake-build", "total_slots": 1,
                        "model_path": "/tmp/models/fake.gguf",
                        "default_generation_settings": {"n_ctx": 2048}})
        elif self.path == "/v1/models":
            self._send({"data": [{"id": "fake-model"}]})
        else:
            self._send({"error": "not found"}, 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).requests.append(body)
        system = body["messages"][0]["content"]
        user = body["messages"][1]["content"]
        if "planning component" in system or "Return the JSON plan" in user:
            content = json.dumps({"subtasks": [{
                "id": "s1", "title": "Calculate", "kind": "calculate",
                "instruction": "Calculate: 6 * 7", "depends_on": [],
            }]})
        elif "6 * 7" in user:
            content = "42"
        else:
            content = "ok"
        self._send({
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 17, "completion_tokens": 3},
        })

    def log_message(self, *args):
        pass


class RubricAndFreetextTests(unittest.TestCase):
    def test_freetext_tasks_integrity(self):
        self.assertEqual(len(FREETEXT_TASKS), 20)
        ids = [task.id for task in FREETEXT_TASKS]
        self.assertEqual(len(ids), len(set(ids)))
        for task in FREETEXT_TASKS:
            self.assertEqual(task.category, "freetext")
            self.assertEqual(task.grading, "rubric")
            self.assertTrue(task.rubric)
            self.assertTrue(task.goal.strip())
        self.assertEqual(len(online_tasks()), 100)
        self.assertEqual(len(online_tasks(include_freetext=False)), 80)

    def test_grade_rubric_full_partial_and_fail(self):
        by_id = {task.id: task for task in FREETEXT_TASKS}
        self.assertTrue(grade_task(by_id["FT-1"], "Paris", "completed")["success"])
        self.assertFalse(grade_task(by_id["FT-1"], "Lyon", "completed")["success"])
        self.assertFalse(grade_task(by_id["FT-4"], "agents work together.", "completed")["success"])
        self.assertTrue(grade_task(by_id["FT-4"], "AGENTS WORK TOGETHER.", "completed")["success"])
        good = grade_task(
            by_id["FT-10"], "Agents plan tasks, check answers, learn from mistakes.", "completed")
        self.assertTrue(good["success"], good)
        self.assertEqual(good["score"], 1.0)
        too_long = grade_task(
            by_id["FT-10"], "Agents plan tasks, check answers, and learn from mistakes.", "completed")
        self.assertFalse(too_long["success"])
        self.assertAlmostEqual(too_long["score"], 0.8)
        self.assertIn("length_1_to_8_words", too_long["detail"])
        self.assertFalse(grade_task(by_id["FT-1"], "", "completed")["success"])
        self.assertTrue(grade_task(by_id["FT-13"], "SMALL STEPS WIN.", "completed")["success"])
        self.assertFalse(grade_task(by_id["FT-13"], "Small steps win.", "completed")["success"])
        self.assertTrue(grade_task(by_id["FT-14"], "4", "completed")["success"])
        self.assertTrue(grade_task(by_id["FT-18"], "Danke schön", "completed")["success"])
        summary_ok = grade_task(by_id["FT-20"], "Agents verify answers and keep lessons.", "completed")
        self.assertTrue(summary_ok["success"], summary_ok)
        summary_long = grade_task(
            by_id["FT-20"], "Agents verify answers and keep reusable lessons for many later tasks.",
            "completed")
        self.assertFalse(summary_long["success"])
        self.assertIn("length_1_to_10_words", summary_long["detail"])

    def test_code_fence_extraction_and_grading(self):
        fenced = "```python\ndef f(x):\n    return x + 1\n```"
        self.assertEqual(extract_python_code(fenced), "def f(x):\n    return x + 1")
        self.assertEqual(extract_python_code("def f(x):\n    return x"), "def f(x):\n    return x")
        task = BenchmarkTask("c", "code", "test", "g", "code", tests=("f(1) == 2",))
        grade = grade_task(task, fenced, "completed")
        self.assertTrue(grade["success"], grade)
        subtask = Subtask(id="c", title="t", kind="code", instruction="g",
                          inputs={"function_name": "f", "tests": ["f(1) == 2"]})
        verification = verify_subtask(subtask, fenced)
        self.assertTrue(verification.passed, verification.message)


class OnlineEvaluationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        handler = type("Handler", (_OnlineHandler,), {"requests": []})
        self.handler = handler
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}/v1"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)
        self.tmp.cleanup()

    def test_online_only_router_and_missing_config(self):
        env = online_env(self.base_url, "fake-model", timeout_s=5)
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "a.db")
            try:
                names = [item["name"] for item in build_router(
                    store, env=env, include_offline=False).describe()]
                self.assertEqual(names, ["api:fake-model"])
                offline_names = [item["name"] for item in build_router(
                    store, env=env, offline_only=True).describe()]
                self.assertEqual(offline_names, ["offline-v1"])
                with self.assertRaises(ValueError):
                    build_router(store, env={}, include_offline=False)
            finally:
                store.close()
        with tempfile.TemporaryDirectory() as tmp:
            app = AgentLab(tmp, env=env, include_offline=False)
            try:
                self.assertEqual([item["name"] for item in app.router.describe()],
                                 ["api:fake-model"])
            finally:
                app.close()

    def test_price_profiles_from_env_select_tier_for_cost_guard(self):
        env = online_env(self.base_url, "fake-model", timeout_s=5,
                         prompt_cost_per_1k=0.01, completion_cost_per_1k=0.02)
        env["AGENTLAB_PRICE_PROFILES"] = (
            "cheap=0.01,0.02;standard=0.5,1.0;premium=1.5,2.5")
        env["AGENTLAB_PRICE_PROFILE"] = "premium"
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "p.db")
            try:
                router = build_router(store, env=env, include_offline=False)
                profile = router.describe()[0]
                self.assertEqual(profile["prompt_cost_per_1k"], 1.5)
                self.assertEqual(profile["completion_cost_per_1k"], 2.5)
                # The cost barrier reserves with the selected price tier.
                request = ModelRequest(
                    role="Generalist", kind="general", instruction="x", system_prompt="s",
                    user_prompt="u", goal="g", requires_general=True,
                )
                self.assertAlmostEqual(
                    router.cost_upper_bound(request, 100.0, 1000, 1000), 4.0)
                cheap_env = dict(env, AGENTLAB_PRICE_PROFILE="cheap")
                cheap = build_router(store, env=cheap_env, include_offline=False)
                self.assertAlmostEqual(
                    cheap.cost_upper_bound(request, 100.0, 1000, 1000), 0.03)
                premium_guard = RunGuard(Usage(), Budget(max_cost_usd=0.1))
                with self.assertRaises(BudgetPaused):
                    premium_guard.reserve_model_call(
                        0, 0, router.cost_upper_bound(request, 0.1, 1000, 1000))
                cheap_guard = RunGuard(Usage(), Budget(max_cost_usd=0.1))
                _, reserved = cheap_guard.reserve_model_call(
                    0, 0, cheap.cost_upper_bound(request, 0.1, 1000, 1000))
                self.assertAlmostEqual(reserved, 0.03)
                bad_env = dict(env, AGENTLAB_PRICE_PROFILE="missing")
                with self.assertRaises(ValueError):
                    build_router(store, env=bad_env, include_offline=False)
            finally:
                store.close()

    def test_backend_adds_format_and_planning_guidance(self):
        backend = OpenAICompatibleBackend(self.base_url, "fake-model", timeout_s=5)
        request = ModelRequest(
            role="Planner", kind="plan", instruction="plan", system_prompt="sys",
            user_prompt="Return the JSON plan now.", goal="g", max_output_tokens=128,
        )
        backend.complete(request)
        sent = self.handler.requests[-1]
        self.assertIn("Planning hint", sent["messages"][0]["content"])
        self.assertIn("use kind 'general'", sent["messages"][0]["content"])

    def test_run_online_benchmark_with_fake_server(self):
        task = BenchmarkTask("X-1", "single_part", "test", "What is 6 * 7?", "scalar", "42")
        out_path = Path(self.tmp.name) / "online.json"
        md_path = Path(self.tmp.name) / "ONLINE.md"
        progress = []
        result = run_online_benchmark(
            base_url=self.base_url, model="fake-model", repeats=1, seed=7,
            tasks=[task], out_path=out_path, md_path=md_path, timeout_s=5,
            model_meta={"file": "fake.gguf", "sha256": "abc", "runtime": "fake-runtime"},
            progress=progress.append,
        )
        self.assertEqual(len(progress), 4)
        self.assertEqual(result["meta"]["task_count"], 1)
        self.assertEqual(result["meta"]["corpus_task_count"], 1)
        self.assertEqual(result["meta"]["freetext_task_count"], 0)
        self.assertEqual(result["meta"]["server"]["build_info"], "fake-build")
        self.assertEqual(result["meta"]["server"]["model_path"], "fake.gguf")
        for name in ("single", "agentlab"):
            summary = result["summaries"][name]
            self.assertEqual(summary["success_rate"], 1.0)
            self.assertEqual(summary["mean_quality"], 1.0)
            self.assertEqual(summary["mean_tokens_per_task"], 20.0)
            self.assertEqual(summary["total_prompt_tokens"], 17)
            self.assertEqual(summary["total_completion_tokens"], 3)
            self.assertEqual(summary["total_cost_usd"], 0.0)
            self.assertGreater(summary["mean_backend_latency_ms"], 0.0)
            self.assertEqual(summary["total_plan_repairs"], 0)
        self.assertEqual(result["summaries"]["agentlab"]["mean_model_calls"], 1.0)
        self.assertEqual(len(result["records"]), 2)
        self.assertTrue(out_path.exists())
        self.assertTrue(md_path.exists())
        markdown = md_path.read_text(encoding="utf-8")
        for text in ("# BENCHMARKS_ONLINE", "fake-model", "`single`", "`agentlab`",
                     "Korpus und Freitext getrennt", "0.000000", "fake.gguf", "abc"):
            self.assertIn(text, markdown)
        saved = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["meta"]["model"], "fake-model")
        for record in result["records"]:
            self.assertGreater(record["prompt_chars"], 0)
            self.assertGreater(record["completion_chars"], 0)
        from scripts.calibrate_tokens import calibrate
        self.assertEqual(calibrate(out_path)["status"], "ok")
        self.assertEqual(len(self.handler.requests), 2)
        for sent in self.handler.requests:
            self.assertIn("output format", sent["messages"][0]["content"].lower())
        self.assertTrue(any("multi-part task" in sent["messages"][0]["content"].lower()
                            for sent in self.handler.requests))
        self.assertTrue(any("final number" in sent["messages"][0]["content"].lower()
                            for sent in self.handler.requests))

    def test_online_cost_deviation_percent(self):
        task = BenchmarkTask("X-1", "single_part", "test", "What is 6 * 7?", "scalar", "42")
        md_path = Path(self.tmp.name) / "cost.md"
        result = run_online_benchmark(
            base_url=self.base_url, model="fake-model", repeats=1, seed=7,
            tasks=[task], timeout_s=5, prompt_cost_per_1k=0.01,
            completion_cost_per_1k=0.02, md_path=md_path,
        )
        check = result["meta"]["cost_checks"]["agentlab"]
        self.assertEqual(check["prompt_tokens"], 17)
        self.assertEqual(check["completion_tokens"], 3)
        self.assertAlmostEqual(check["expected_cost_usd"], 0.00023, places=8)
        self.assertAlmostEqual(check["actual_cost_usd"], 0.00023, places=8)
        self.assertAlmostEqual(check["deviation_pct"], 0.0, places=2)
        markdown = md_path.read_text(encoding="utf-8")
        self.assertIn("Kostenabweichung", markdown)
        self.assertIn("0.00023000", markdown)

    def test_missing_online_config_raises(self):
        task = BenchmarkTask("X-1", "single_part", "test", "What is 6 * 7?", "scalar", "42")
        with self.assertRaises(ValueError):
            run_online_benchmark(base_url="", model="fake-model", tasks=[task])
        with self.assertRaises(ValueError):
            run_online_benchmark(base_url=self.base_url, model="", tasks=[task])

    def test_summary_extra_fields_are_backward_compatible(self):
        records = [{
            "system": "s", "task_id": "a", "category": "single_part", "repeat": 0,
            "status": "completed", "success": True, "score": 1.0, "tokens": 10,
            "prompt_tokens": 7, "completion_tokens": 3, "model_calls": 1, "tool_calls": 0,
            "agents": 1, "cost_usd": 0.0, "backend_latency_ms": 2.5, "wall_ms": 3.0,
            "cpu_ms": 1.0, "detail": "", "answer_preview": "", "error": "",
        }]
        summary = summarize_records(records)
        self.assertEqual(summary["total_prompt_tokens"], 7)
        self.assertEqual(summary["total_completion_tokens"], 3)
        self.assertEqual(summary["mean_backend_latency_ms"], 2.5)
        self.assertEqual(summary["total_plan_repairs"], 0)


class OnlineEvalHelperTests(unittest.TestCase):
    def test_online_env_timeout(self):
        env = online_env("http://example.com", "m", timeout_s=5)
        self.assertEqual(env["AGENTLAB_MODEL_TIMEOUT_S"], "5.0")

    def test_cost_deviation_none(self):
        summary = {"total_prompt_tokens": 10, "total_completion_tokens": 5,
                    "total_cost_usd": 1.0}
        result = cost_deviation(summary, prompt_cost_per_1k=0.0,
                                completion_cost_per_1k=0.0)
        self.assertIsNone(result["deviation_pct"])

    def test_probe_openai_server_failure(self):
        info = probe_openai_server("http://127.0.0.1:1/", timeout_s=0.1)
        self.assertIsInstance(info, dict)

    def test_run_online_benchmark_repeats_validation(self):
        with self.assertRaises(ValueError):
            run_online_benchmark(base_url="http://x", model="m", repeats=0)


if __name__ == "__main__":
    unittest.main()
