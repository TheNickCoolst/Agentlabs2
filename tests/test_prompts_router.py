import json
import random
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from agentlab.models import ModelResponse, OpenAICompatibleBackend
from agentlab.prompts import (
    MAX_LESSON_CHARS, PromptRegistry, build_user_prompt, compose_system_prompt,
)
from agentlab.router import ModelRouter, RetryBackoff, check_models
from agentlab.store import Store
from agentlab.types import (
    AgentSpec, BudgetPaused, ModelError, ModelProfile, ModelRequest, Subtask, UnsupportedError,
)


def make_request(kind="calculate", requires_general=False, role="Quantitative Analyst"):
    return ModelRequest(
        role=role, kind=kind, instruction="x", system_prompt="sys", user_prompt="user",
        goal="g", requires_general=requires_general,
    )


class FakeBackend:
    def __init__(self, text="ok", error=None, prompt_tokens=10, completion_tokens=5):
        self.text = text
        self.error = error
        self.prompt_tokens = prompt_tokens
        self.completion_tokens = completion_tokens
        self.calls = []

    def complete(self, request):
        self.calls.append(request)
        if self.error is not None:
            raise self.error
        return ModelResponse(text=self.text, prompt_tokens=self.prompt_tokens,
                             completion_tokens=self.completion_tokens)


class PromptTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "p.db")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_ucb_explores_then_exploits_best(self):
        registry = PromptRegistry(self.store, "ucb")
        rng = random.Random(3)
        chosen = []
        for _ in range(4):
            variant = registry.choose("Quantitative Analyst", rng)
            chosen.append(variant)
            registry.update("Quantitative Analyst", variant, variant == "stepwise",
                            1.0 if variant == "stepwise" else 0.0)
        self.assertEqual(chosen, ["base", "strict", "stepwise", "concise"])
        for _ in range(4):
            registry.update("Quantitative Analyst", "stepwise", True, 1.0)
        self.assertEqual(registry.choose("Quantitative Analyst", rng, exploit=True), "stepwise")
        self.assertNotEqual(registry.choose("Quantitative Analyst", rng, exclude={"stepwise"},
                                            exploit=True), "stepwise")
        stats = registry.stats("Quantitative Analyst")
        self.assertEqual(stats["stepwise"]["successes"], 5)

    def test_fixed_base_strategy(self):
        registry = PromptRegistry(self.store, "fixed_base")
        rng = random.Random(1)
        registry.update("r", "stepwise", True, 1.0)
        self.assertEqual(registry.choose("r", rng), "base")
        self.assertEqual(registry.choose("r", rng, exclude={"base"}), "strict")
        with self.assertRaises(ValueError):
            registry.set_strategy("unknown")

    def test_prompt_composition(self):
        spec = AgentSpec("n", "Quantitative Analyst", "calculate", "", ["calculator"], "s1")
        strict = compose_system_prompt(spec, "strict")
        base = compose_system_prompt(spec, "base")
        self.assertIn("exactly", strict)
        self.assertNotEqual(strict, base)
        sub = Subtask(id="s1", title="t", kind="calculate", instruction="Compute 2+2",
                      inputs={"expression": "2+2"})
        prompt = build_user_prompt(goal="goal", subtask=sub,
                                   context=[{"id": "d", "kind": "calculate", "answer": "4"}],
                                   feedback="expected 4, got 5", lessons=["check twice"])
        for text in ("OVERALL GOAL", "PARSED INPUTS", "DEPENDENCY RESULTS",
                     "KNOWN PITFALLS", "FEEDBACK FROM PREVIOUS ATTEMPT", "expected 4, got 5"):
            self.assertIn(text, prompt)

    def test_lesson_prompt_hard_character_limit(self):
        spec = AgentSpec("n", "Quantitative Analyst", "calculate", "", ["calculator"], "s1")
        sub = Subtask(id="s1", title="t", kind="calculate", instruction="Compute 2+2",
                      inputs={"expression": "2+2"})
        lessons = ["A" * 400, "B" * 400, "C" * 400]
        prompt = build_user_prompt(goal="goal", subtask=sub, context=[], lessons=lessons)
        self.assertIn("KNOWN PITFALLS (bounded memory):\n", prompt)
        block = prompt.split("KNOWN PITFALLS (bounded memory):\n", 1)[1].split("\n\n", 1)[0]
        lines = [line[2:] for line in block.splitlines() if line.startswith("- ")]
        self.assertEqual(len(lines), 2)
        self.assertLessEqual(sum(len(line) for line in lines), MAX_LESSON_CHARS)
        self.assertEqual(lines[0], "A" * 400)
        self.assertEqual(len(lines[1]), MAX_LESSON_CHARS - 400)
        self.assertTrue(lines[1].endswith("..."))
        self.assertNotIn("C" * 10, prompt)

class RouterTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "r.db")

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def _router(self, entries):
        router = ModelRouter(self.store, lambda_cost=10.0, lambda_latency=0.0001)
        for profile, backend in entries:
            router.add(profile, backend)
        return router

    def test_budget_aware_selection_and_cost(self):
        free_backend = FakeBackend(text="free")
        paid_backend = FakeBackend(text="paid")
        free = ModelProfile("free", quality=0.6, est_latency_ms=1, general_purpose=False)
        paid = ModelProfile("paid", quality=0.9, prompt_cost_per_1k=1.0,
                            completion_cost_per_1k=1.0, est_latency_ms=10, local=False,
                            general_purpose=True)
        router = self._router([(free, free_backend), (paid, paid_backend)])
        request = make_request()
        self.assertEqual(router.select(request, remaining_cost_usd=0.0).name, "free")
        self.assertEqual(router.select(request, remaining_cost_usd=1.0).name, "paid")
        response = router.complete(request, remaining_cost_usd=1.0)
        self.assertEqual(response.model, "paid")
        self.assertEqual(response.text, "paid")
        self.assertAlmostEqual(response.cost_usd, 10 * 1.0 / 1000 + 5 * 1.0 / 1000)
        self.assertGreaterEqual(response.latency_ms, 0.0)

    def test_cost_upper_bound_covers_affordable_models(self):
        free = ModelProfile("free", quality=0.6, est_latency_ms=1, general_purpose=False)
        paid = ModelProfile("paid", quality=0.9, prompt_cost_per_1k=1.0,
                            completion_cost_per_1k=1.0, est_latency_ms=10, local=False,
                            general_purpose=True)
        router = self._router([(free, FakeBackend("free")), (paid, FakeBackend("paid"))])
        request = make_request()
        self.assertAlmostEqual(router.cost_upper_bound(request, 1.0, 100, 50), 0.15)
        self.assertEqual(router.cost_upper_bound(request, 0.0, 100, 50), 0.0)

    def test_requires_general_and_budget(self):
        free_backend = FakeBackend()
        paid_backend = FakeBackend()
        free = ModelProfile("offline", quality=0.7, general_purpose=False)
        paid = ModelProfile("paid-general", quality=0.9, prompt_cost_per_1k=5.0,
                            completion_cost_per_1k=5.0, local=False, general_purpose=True)
        router = self._router([(free, free_backend), (paid, paid_backend)])
        request = make_request(kind="general", requires_general=True, role="Generalist")
        with self.assertRaises(BudgetPaused):
            router.complete(request, remaining_cost_usd=0.0)
        self.assertEqual(len(paid_backend.calls), 0)
        response = router.complete(request, remaining_cost_usd=10.0)
        self.assertEqual(response.model, "paid-general")
        only_offline = self._router([(free, free_backend)])
        with self.assertRaises(UnsupportedError):
            only_offline.complete(request, remaining_cost_usd=0.0)

    def test_selection_adapts_to_observed_failures(self):
        a_backend, b_backend = FakeBackend("a"), FakeBackend("b")
        a = ModelProfile("a", quality=0.8, general_purpose=True, est_latency_ms=1)
        b = ModelProfile("b", quality=0.65, general_purpose=True, est_latency_ms=1)
        router = self._router([(a, a_backend), (b, b_backend)])
        request = make_request(kind="general", requires_general=True, role="Generalist")
        self.assertEqual(router.select(request).name, "a")
        for _ in range(5):
            self.store.record_model_trial("a", "Generalist", False, 0.0, 1.0)
        self.assertEqual(router.select(request).name, "b")
        for _ in range(3):
            self.store.record_model_trial("b", "Generalist", True, 0.0, 1.0)
        self.assertEqual(router.select(request).name, "b")

    def test_retryable_fallback_and_nonretryable_stop(self):
        error = ModelError("temporary outage", retryable=True)
        first, second = FakeBackend(error=error), FakeBackend("fallback")
        p1 = ModelProfile("first", quality=0.9, general_purpose=True, est_latency_ms=1)
        p2 = ModelProfile("second", quality=0.6, general_purpose=True, est_latency_ms=10)
        router = self._router([(p1, first), (p2, second)])
        request = make_request(kind="general", requires_general=True, role="Generalist")
        response = router.complete(request)
        self.assertEqual(response.text, "fallback")
        self.assertEqual((len(first.calls), len(second.calls)), (1, 1))
        fatal = ModelError("bad request", retryable=False)
        first2, second2 = FakeBackend(error=fatal), FakeBackend("fallback-after-fatal")
        router2 = self._router([
            (ModelProfile("first", quality=0.9, general_purpose=True), first2),
            (ModelProfile("second", quality=0.6, general_purpose=True), second2),
        ])
        self.assertEqual(router2.complete(request).text, "fallback-after-fatal")
        self.assertEqual((len(first2.calls), len(second2.calls)), (1, 1))
        first3 = FakeBackend(error=fatal)
        second3 = FakeBackend(error=ModelError("also fatal", retryable=False))
        router3 = self._router([
            (ModelProfile("first", quality=0.9, general_purpose=True), first3),
            (ModelProfile("second", quality=0.6, general_purpose=True), second3),
        ])
        with self.assertRaises(ModelError) as ctx:
            router3.complete(request)
        self.assertEqual(ctx.exception.model, "second")
        self.assertEqual((len(first3.calls), len(second3.calls)), (1, 1))

    def test_models_healthcheck_reports_latency_and_errors_without_crashing(self):
        good = FakeBackend("ok")
        bad = FakeBackend(error=RuntimeError("boom"))
        router = self._router([
            (ModelProfile("good", quality=0.9, general_purpose=True), good),
            (ModelProfile("bad", quality=0.5, general_purpose=True), bad),
        ])
        times = iter([0.0, 0.25, 1.0, 1.5])
        results = check_models(router, clock=lambda: next(times))
        self.assertEqual([r["profile"] for r in results], ["good", "bad"])
        self.assertTrue(results[0]["ok"])
        self.assertAlmostEqual(results[0]["latency_ms"], 250.0)
        self.assertFalse(results[1]["ok"])
        self.assertAlmostEqual(results[1]["latency_ms"], 500.0)
        self.assertIn("RuntimeError: boom", results[1]["error"])

    def test_retry_backoff_uses_injected_clock(self):
        class FakeClock:
            def __init__(self):
                self.now = 0.0
                self.sleeps = []

            def clock(self):
                return self.now

            def sleep(self, seconds):
                self.sleeps.append(seconds)
                self.now += seconds

        fake = FakeClock()
        backoff = RetryBackoff(base_s=0.1, factor=2.0, max_s=0.15,
                               clock=fake.clock, sleep=fake.sleep)
        self.assertEqual([backoff.delay_for(i) for i in range(4)], [0.1, 0.15, 0.15, 0.15])
        self.assertEqual(backoff.wait(0), 0.1)
        self.assertEqual(fake.sleeps, [0.1])
        self.assertAlmostEqual(fake.now, 0.1)
        error = ModelError("temporary outage", retryable=True)
        first, second = FakeBackend(error=error), FakeBackend("fallback")
        router = ModelRouter(self.store, lambda_cost=10.0, lambda_latency=0.0001,
                             backoff=backoff)
        router.add(ModelProfile("first", quality=0.9, general_purpose=True, est_latency_ms=1),
                   first)
        router.add(ModelProfile("second", quality=0.6, general_purpose=True, est_latency_ms=10),
                   second)
        request = make_request(kind="general", requires_general=True, role="Generalist")
        response = router.complete(request)
        self.assertEqual(response.text, "fallback")
        self.assertEqual(fake.sleeps, [0.1, 0.1])
        self.assertAlmostEqual(fake.now, 0.2)

    def test_empty_router(self):
        router = ModelRouter(self.store)
        with self.assertRaises(UnsupportedError):
            router.select(make_request())


class _Handler(BaseHTTPRequestHandler):
    requests = []
    fail_next = False

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = json.loads(self.rfile.read(length).decode("utf-8"))
        type(self).requests.append({"path": self.path, "body": body,
                                    "auth": self.headers.get("Authorization")})
        if type(self).fail_next:
            type(self).fail_next = False
            self.send_response(503)
            self.end_headers()
            self.wfile.write(b"busy")
            return
        payload = {"choices": [{"message": {"content": "  42 "}}],
                   "usage": {"prompt_tokens": 11, "completion_tokens": 3}}
        data = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class OpenAICompatibleBackendTests(unittest.TestCase):
    def test_http_roundtrip_and_retryable_error(self):
        handler = type("Handler", (_Handler,), {"requests": [], "fail_next": False})
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            backend = OpenAICompatibleBackend(
                f"http://127.0.0.1:{server.server_port}/v1", "test-model",
                api_key="secret-test-key", timeout_s=5)
            request = ModelRequest(role="r", kind="general", instruction="i",
                                   system_prompt="sys", user_prompt="hello", goal="g",
                                   max_output_tokens=123, temperature=0.1)
            response = backend.complete(request)
            self.assertEqual(response.text, "42")
            self.assertEqual((response.prompt_tokens, response.completion_tokens), (11, 3))
            sent = handler.requests[-1]
            self.assertEqual(sent["path"], "/v1/chat/completions")
            self.assertEqual(sent["auth"], "Bearer secret-test-key")
            self.assertEqual(sent["body"]["model"], "test-model")
            self.assertEqual(sent["body"]["max_tokens"], 123)
            self.assertEqual([m["role"] for m in sent["body"]["messages"]], ["system", "user"])
            self.assertIn("output format", sent["body"]["messages"][0]["content"].lower())
            handler.fail_next = True
            with self.assertRaises(ModelError) as ctx:
                backend.complete(request)
            self.assertTrue(ctx.exception.retryable)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_model_timeout_reports_limit_and_elapsed(self):
        from unittest.mock import patch
        backend = OpenAICompatibleBackend("http://127.0.0.1:9/v1", "m", timeout_s=0.25)
        request = ModelRequest(role="r", kind="general", instruction="i",
                               system_prompt="sys", user_prompt="hello", goal="g")
        with patch("agentlab.models.urllib.request.urlopen",
                   side_effect=TimeoutError("timed out")):
            with self.assertRaises(ModelError) as ctx:
                backend.complete(request)
        self.assertTrue(ctx.exception.retryable)
        self.assertIn("model request timed out after", str(ctx.exception))
        self.assertIn("(limit 0.250s)", str(ctx.exception))


class RouterErrorTests(unittest.TestCase):
    def test_empty_router_raises(self):
        router = ModelRouter.__new__(ModelRouter)
        router.entries = []
        router.lambda_cost = 0.0
        router.lambda_latency = 0.0
        router.backoff = RetryBackoff()
        router.store = None
        request = ModelRequest(role="worker", kind="calculate", instruction="",
                               system_prompt="", user_prompt="", goal="x")
        with self.assertRaises(UnsupportedError):
            router.select(request)
        with self.assertRaises(UnsupportedError):
            router.complete(request)


if __name__ == "__main__":
    unittest.main()
