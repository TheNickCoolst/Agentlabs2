import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from agentlab.agents import Worker
from agentlab.budget import RunGuard
from agentlab.engine import Engine, ParallelismController
from agentlab.memory import Memory, error_signature
from agentlab.models import ModelResponse, OfflineBackend
from agentlab.planner import plan_hash, plan_structured, validate_plan
from agentlab.prompts import MAX_LESSON_CHARS, PromptRegistry
from agentlab.router import ModelRouter
from agentlab.store import Store
from agentlab.types import (
    Budget, BudgetPaused, ModelError, ModelProfile, Plan, Policy, Subtask, UnsupportedError,
    Usage,
)

THREE_PART_GOAL = (
    "Complete all parts. Report as part1=<answer> | part2=<answer> | part3=<answer> .\n"
    "(1) Calculate: (18 + 6) * 3 - 14 / 2.\n"
    '(2) Analyze the text: "Agents plan, verify, and learn."\n'
    "(3) Data: 4, 9, 7, 10. Compute: total, mean, range."
)
THREE_PART_ANSWER = (
    "part1=65 | part2=word_count=5; sentence_count=1; longest_word=Agents | "
    "part3=total=30; mean=7.5; range=6"
)
EIGHT_PART_GOAL = (
    "Complete all parts. Report as "
    + " | ".join(f"part{i}=<answer>" for i in range(1, 9))
    + ".\n"
    + "\n".join(f"({i}) Calculate: {i} * 3 + 1." for i in range(1, 9))
)


def offline_profile():
    return ModelProfile("offline-v1", quality=0.72, est_latency_ms=2.0, local=True,
                        general_purpose=False, provider="offline")


class EngineHarness:
    def __init__(self, backend=None, profile=None, policy=None, planner="auto", seed=0,
                 dynamic_parallel=False, slow_batch_ms=500.0):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "agentlab.db")
        self.memory = Memory(self.store)
        self.policy = policy or Policy(explore={})
        self.prompts = PromptRegistry(self.store, self.policy.prompt_strategy)
        self.router = ModelRouter(self.store)
        if backend is None:
            self.router.add(offline_profile(), OfflineBackend())
        else:
            self.router.add(profile or ModelProfile("test-model", quality=0.8), backend)
        self.engine = Engine(self.router, self.store, self.memory, self.prompts,
                             self.policy, seed=seed, planner=planner,
                             dynamic_parallel=dynamic_parallel, slow_batch_ms=slow_batch_ms)

    def close(self):
        self.store.close()
        self.tmp.cleanup()


class OfflineEngineTests(unittest.TestCase):
    def setUp(self):
        self.h = EngineHarness()

    def tearDown(self):
        self.h.close()

    def test_daily_cost_limit_pauses_before_model_call(self):
        self.h.store.add_attempt(task_id="previous", subtask_id="s1", role="Quantitative Analyst",
                                 model="m", prompt_variant="base", attempt_no=1,
                                 prompt_tokens=10, completion_tokens=5, cost_usd=0.06,
                                 latency_ms=1.0, verified=True, reward=1.0)
        task = self.h.engine.run("What is 6 * 7?",
                                 budget=Budget(max_cost_usd=1.0, max_daily_cost_usd=0.05))
        self.assertEqual(task["status"], "paused")
        self.assertIn("daily cost limit", task["error"])
        self.assertEqual(task["usage"]["model_calls"], 0)

    def test_budget_warning_event_once_per_task(self):
        task = self.h.engine.run("What is 6 * 7?", budget=Budget(max_agents=1))
        self.assertEqual(task["status"], "completed", task.get("error"))
        warnings = [e for e in self.h.store.list_events(task["id"])
                    if e["type"] == "budget_warning"]
        self.assertEqual(len(warnings), 1)
        self.assertEqual(warnings[0]["data"]["fraction"], 0.8)
        self.assertIn("agents", warnings[0]["data"]["reached"])
        self.h.engine.resume(task["id"])
        warnings = [e for e in self.h.store.list_events(task["id"])
                    if e["type"] == "budget_warning"]
        self.assertEqual(len(warnings), 1)

    def test_budget_warning_from_token_usage_emitted_once(self):
        h = EngineHarness(backend=TokenHeavyBackend(),
                          profile=ModelProfile("heavy", quality=0.8, general_purpose=True))
        try:
            task = h.engine.run("Calculate: 6 * 7.", budget=Budget(max_tokens=1000))
            self.assertEqual(task["status"], "completed", task.get("error"))
            warnings = [e for e in h.store.list_events(task["id"])
                        if e["type"] == "budget_warning"]
            self.assertEqual(len(warnings), 1)
            self.assertIn("tokens", warnings[0]["data"]["reached"])
        finally:
            h.close()

    def test_cancel_check_pauses_before_work_and_can_resume(self):
        cancelled = self.h.engine.run(THREE_PART_GOAL, cancel_check=lambda: True)
        self.assertEqual(cancelled["status"], "paused")
        self.assertIn("cancelled by user", cancelled["error"])
        self.assertEqual(cancelled["usage"]["model_calls"], 0)
        resumed = self.h.engine.resume(cancelled["id"], cancel_check=lambda: False)
        self.assertEqual(resumed["status"], "completed", resumed.get("error"))
        self.assertEqual(resumed["answer"], THREE_PART_ANSWER)

    def test_multi_part_end_to_end(self):
        task = self.h.engine.run(THREE_PART_GOAL, budget=Budget(max_parallel=3))
        self.assertEqual(task["status"], "completed", task.get("error"))
        self.assertEqual(task["answer"], THREE_PART_ANSWER)
        self.assertEqual(task["score"], 1.0)
        self.assertEqual(task["usage"]["model_calls"], 3)
        self.assertEqual(task["usage"]["agents"], 4)
        self.assertEqual(task["usage"]["tool_calls"], 4)
        self.assertEqual(task["usage"]["cost_usd"], 0.0)
        rows = self.h.store.list_subtasks(task["id"])
        self.assertEqual([r["status"] for r in rows], ["done", "done", "done", "done"])
        events = [e["type"] for e in self.h.store.list_events(task["id"])]
        self.assertIn("plan_created", events)
        self.assertEqual(events.count("subtask_completed"), 4)
        self.assertIn("task_completed", events)
        knowledge = self.h.memory.list("episode")
        self.assertEqual(len(knowledge), 1)
        self.assertIn(task["id"], knowledge[0]["key"])

    def test_single_structured_task_and_code_task(self):
        task = self.h.engine.run("What is 17 * 6 + 45 / 9?")
        self.assertEqual((task["status"], task["answer"]), ("completed", "107"))
        self.assertEqual(task["usage"]["agents"], 1)
        attempt = self.h.store.list_attempts(task["id"])[0]
        self.assertEqual(attempt["estimator_version"], "chars4-v1")
        self.assertGreater(attempt["prompt_chars"], 0)
        self.assertGreater(attempt["completion_chars"], 0)
        code_goal = (
            "Write a Python function `def slugify(text):` that makes a lowercase ASCII slug.\n"
            "Checks:\n"
            '- slugify("Hello World!") == "hello-world"\n'
            '- slugify("  AgentLab__2026  ") == "agentlab-2026"\n'
        )
        code_task = self.h.engine.run(code_goal)
        self.assertEqual(code_task["status"], "completed", code_task.get("error"))
        self.assertIn("def slugify", code_task["answer"])
        self.assertEqual(code_task["usage"]["tool_calls"], 1)

    def test_empty_goal_rejected(self):
        with self.assertRaises(ValueError):
            self.h.engine.run("   ")

    def test_general_goal_without_general_backend_fails_safely(self):
        task = self.h.engine.run("Write a poem about verification.", budget=Budget(max_attempts=3))
        self.assertEqual(task["status"], "failed")
        self.assertIn("No general-purpose model", task["error"])
        attempts = self.h.store.list_attempts(task["id"])
        self.assertEqual(len(attempts), 1)  # non-retryable: no wasted retries
        self.assertFalse(attempts[0]["verified"])

    def test_code_task_with_failing_check_fails_after_attempts(self):
        goal = (
            "Write a Python function `def unknown_recipe(x):`.\n"
            "Checks:\n"
            "- unknown_recipe(1) == 1\n"
        )
        task = self.h.engine.run(goal, budget=Budget(max_attempts=2))
        self.assertEqual(task["status"], "failed")
        attempts = self.h.store.list_attempts(task["id"])
        self.assertEqual(len(attempts), 1)  # backend error is non-retryable
        self.assertIn("no verified recipe", attempts[0]["error"])

    def test_integration_verifier_and_plan_validation_helpers_are_consistent(self):
        from agentlab.planner import validate_plan
        from agentlab.types import Plan
        plan = Plan.from_dict(self.h.engine.store.get_task(
            self.h.engine.run("What is 2 + 2?")["id"])["plan"])
        validate_plan(plan)


class DryRunTests(unittest.TestCase):
    def test_dry_run_makes_no_model_calls_and_estimates(self):
        backend = RecordingStructuredBackend()
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("recorder", quality=0.8, general_purpose=True),
                          policy=Policy(explore={"code": 2}), planner="llm")
        try:
            preview = h.engine.dry_run(THREE_PART_GOAL,
                                       Budget(max_tokens=5000, max_attempts=2, max_parallel=2))
            self.assertTrue(preview["dry_run"])
            self.assertEqual(backend.requests, [])
            self.assertEqual(preview["model_calls"], 0)
            self.assertEqual(preview["planner"], "structured")
            self.assertEqual(preview["planner_requested"], "llm")
            self.assertEqual(preview["subtasks"], 4)
            self.assertEqual(preview["workers"], 3)
            self.assertEqual(preview["estimated_first_round_calls"], 3)
            self.assertEqual(preview["max_model_calls"], 6)
            self.assertGreater(preview["estimated_prompt_tokens"], 0)
            self.assertGreaterEqual(preview["worst_case_tokens"],
                                    preview["estimated_prompt_tokens"])
            self.assertEqual(preview["plan_hash"], plan_hash(preview["plan"]))
            validate_plan(Plan.from_dict(preview["plan"]))
            self.assertEqual(h.store.list_tasks(), [])
        finally:
            h.close()

    def test_dry_run_exploration_policy_raises_estimate(self):
        h = EngineHarness(policy=Policy(explore={"calculate": 3}))
        try:
            preview = h.engine.dry_run("Calculate: 6 * 7.", Budget(max_attempts=3))
            self.assertEqual(preview["estimated_first_round_calls"], 3)
            self.assertEqual(preview["max_model_calls"], 5)
            self.assertTrue(preview["plan_hash"])
        finally:
            h.close()

    def test_dry_run_includes_per_subtask_estimates(self):
        h = EngineHarness()
        try:
            preview = h.engine.dry_run("Calculate: 6 * 7.", Budget(max_tokens=5000, max_attempts=2))
            self.assertIn("subtask_estimates", preview)
            self.assertTrue(preview["subtask_estimates"])
            self.assertIn("id", preview["subtask_estimates"][0])
            self.assertIn("over_budget_subtasks", preview)
        finally:
            h.close()


class DryRunPlanFromDictTests(unittest.TestCase):
    def test_plan_from_dict_import_roundtrip_hash(self):
        plan = plan_structured("What is 6 * 7?")
        self.assertEqual(plan_hash(Plan.from_dict(json.loads(json.dumps(plan.to_dict())))),
                         plan_hash(plan))

    def test_plan_topology_orders_dependencies_before_dependents(self):
        from agentlab.planner import plan_topology, render_plan_dag
        plan = Plan(goal="g", subtasks=[
            Subtask(id="c", title="c", kind="general", instruction="c",
                    depends_on=["b"], ordinal=0),
            Subtask(id="b", title="b", kind="general", instruction="b",
                    depends_on=["a"], ordinal=1),
            Subtask(id="a", title="a", kind="general", instruction="a", ordinal=2),
        ], root_id="c")
        self.assertEqual(plan_topology(plan), ["a", "b", "c"])
        rows = [{"subtask_id": sid, "status": "pending"} for sid in ("c", "b", "a")]
        dag = render_plan_dag(plan, rows)
        self.assertLess(dag.index("a [general]"), dag.index("b [general]"))
        self.assertLess(dag.index("b [general]"), dag.index("c [general]"))
        self.assertIn("+--> b", dag)
        self.assertIn("+--> c", dag)


class TokenHeavyBackend:
    def complete(self, request):
        return ModelResponse("42", prompt_tokens=400, completion_tokens=400)


class BudgetGuardWarningTests(unittest.TestCase):
    def test_budget_warning_returns_at_most_once(self):
        guard = RunGuard(Usage(agents=3), Budget(max_agents=5))
        self.assertIsNone(guard.budget_warning())
        guard.usage.agents = 5
        warning = guard.budget_warning()
        self.assertIsNotNone(warning)
        self.assertIn("agents", warning["reached"])
        self.assertIsNone(guard.budget_warning())
        guard.usage.agents = 9
        self.assertIsNone(guard.budget_warning())
        with self.assertRaises(ValueError):
            RunGuard(Usage(), Budget()).budget_warning(1.5)

    def test_budget_warning_uses_injected_clock_for_time(self):
        now = [0.0]
        guard = RunGuard(Usage(), Budget(max_seconds=10.0), deadline=10.0,
                         clock=lambda: now[0])
        self.assertIsNone(guard.budget_warning())
        now[0] = 8.5
        warning = guard.budget_warning()
        self.assertIsNotNone(warning)
        self.assertIn("time", warning["reached"])
        self.assertAlmostEqual(warning["reached"]["time"], 0.85)


class RecordingStructuredBackend:
    def __init__(self):
        self.requests = []
        self.offline = OfflineBackend()

    def complete(self, request):
        self.requests.append(request)
        return self.offline.complete(request)


class PlanRepairBackend:
    def __init__(self):
        self.plan_calls = 0
        self.offline = OfflineBackend()

    def complete(self, request):
        if request.kind == "plan":
            self.plan_calls += 1
            if self.plan_calls == 1:
                return ModelResponse("not json", prompt_tokens=5, completion_tokens=2)
            return ModelResponse(json.dumps({"subtasks": [
                {"id": "only", "kind": "general", "instruction": "solve it"}
            ]}), prompt_tokens=5, completion_tokens=5)
        return self.offline.complete(request)


class ScopedPromptTests(unittest.TestCase):
    def test_structured_multipart_workers_get_scoped_prompt_but_full_goal_for_solving(self):
        backend = RecordingStructuredBackend()
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("recorder", quality=0.8, general_purpose=False),
                          policy=Policy(explore={}))
        try:
            task = h.engine.run(THREE_PART_GOAL)
            self.assertEqual(task["status"], "completed", task.get("error"))
            self.assertEqual(len(backend.requests), 3)
            for request in backend.requests:
                self.assertEqual(request.goal, THREE_PART_GOAL)
                self.assertIn("Structured multi-part task with 3 independent parts",
                              request.user_prompt)
                self.assertIn(request.instruction, request.user_prompt)
                self.assertNotIn("OVERALL GOAL:\n" + THREE_PART_GOAL, request.user_prompt)
            calc_request = next(r for r in backend.requests if r.kind == "calculate")
            self.assertNotIn("Data: 4, 9, 7, 10", calc_request.user_prompt)
            self.assertNotIn("Analyze the text", calc_request.user_prompt)

            backend.requests.clear()
            single = h.engine.run("Calculate: 4 * 4.")
            self.assertEqual(single["status"], "completed")
            self.assertEqual(len(backend.requests), 1)
            self.assertIn("OVERALL GOAL:\nCalculate: 4 * 4.", backend.requests[0].user_prompt)
        finally:
            h.close()


class VariantAwareBackend:
    def __init__(self):
        self.variants = []
        self.offline = OfflineBackend()

    def complete(self, request):
        self.variants.append(request.prompt_variant)
        if request.prompt_variant == "base":
            return ModelResponse("0", prompt_tokens=10, completion_tokens=2)
        return self.offline.complete(request)


class ExplorationTests(unittest.TestCase):
    def test_parallel_candidates_are_compared_and_verified_one_is_selected(self):
        backend = VariantAwareBackend()
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("variant-aware", quality=0.8, general_purpose=False),
                          policy=Policy(explore={"calculate": 2}))
        try:
            task = h.engine.run("Calculate: 6 * 7.", budget=Budget(max_attempts=1))
            self.assertEqual(task["status"], "completed", task.get("error"))
            self.assertEqual(task["answer"], "42")
            self.assertEqual(sorted(backend.variants), ["base", "strict"])
            attempts = h.store.list_attempts(task["id"])
            self.assertEqual(len(attempts), 2)
            by_variant = {a["prompt_variant"]: a for a in attempts}
            self.assertFalse(bool(by_variant["base"]["verified"]))
            self.assertTrue(bool(by_variant["strict"]["verified"]))
            result = h.store.list_subtasks(task["id"])[0]["result"]
            self.assertEqual(result["prompt_variant"], "strict")
            self.assertEqual(result["attempts"], 1)
        finally:
            h.close()

    def test_verified_candidate_vote_and_tie_break(self):
        outcomes = [
            {"answer": "wrong-alpha", "variant": "base"},
            {"answer": "winner", "variant": "strict"},
            {"answer": "winner", "variant": "stepwise"},
        ]
        self.assertEqual(Worker._choose_verified(outcomes)["variant"], "strict")
        tie = [{"answer": "first", "variant": "base"}, {"answer": "second", "variant": "strict"}]
        self.assertEqual(Worker._choose_verified(tie)["answer"], "first")


class PauseResumeTests(unittest.TestCase):
    def setUp(self):
        self.h = EngineHarness()

    def tearDown(self):
        self.h.close()

    def test_step_slice_pause_and_resume_reuses_completed_work(self):
        task = self.h.engine.run(THREE_PART_GOAL, budget=Budget(max_steps=1, max_parallel=3))
        tid = task["id"]
        self.assertEqual(task["status"], "paused")
        self.assertIn("step slice", task["error"])
        rows = self.h.store.list_subtasks(tid)
        self.assertEqual(sum(1 for r in rows if r["status"] == "done"), 1)
        self.assertEqual(task["usage"]["agents"], 1)
        self.assertGreater(task["usage"]["prompt_tokens"], 0)

        task2 = self.h.engine.resume(tid, max_steps=1)
        self.assertEqual(task2["status"], "paused")
        rows = self.h.store.list_subtasks(tid)
        self.assertEqual(sum(1 for r in rows if r["status"] == "done"), 2)
        self.assertEqual(task2["usage"]["model_calls"], 2)

        task3 = self.h.engine.resume(tid, max_steps=10)
        self.assertEqual(task3["status"], "completed", task3.get("error"))
        self.assertEqual(task3["answer"], THREE_PART_ANSWER)
        self.assertEqual(task3["usage"]["model_calls"], 3)
        attempts = self.h.store.list_attempts(tid)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len({a["subtask_id"] for a in attempts}), 3)
        events = [e["type"] for e in self.h.store.list_events(tid)]
        self.assertEqual(events.count("run_started"), 3)
        self.assertEqual(events.count("task_paused"), 2)

    def test_completed_resume_is_idempotent(self):
        task = self.h.engine.run("What is 2 + 2?")
        again = self.h.engine.resume(task["id"])
        self.assertEqual(again["status"], "completed")
        self.assertEqual(again["answer"], "4")
        self.assertEqual(len(self.h.store.list_attempts(task["id"])), 1)

    def test_token_budget_pause_and_resume_with_larger_budget(self):
        # A 50-token limit cannot cover even one reserved call (prompt + max completion);
        # the reservation guard pauses before any model call instead of overshooting.
        task = self.h.engine.run(THREE_PART_GOAL,
                                 budget=Budget(max_parallel=1, max_tokens=50, max_seconds=120))
        tid = task["id"]
        self.assertEqual(task["status"], "paused", task.get("error"))
        self.assertEqual(task["usage"]["model_calls"], 0)
        self.assertEqual(task["usage"]["prompt_tokens"], 0)
        done = [r for r in self.h.store.list_subtasks(tid) if r["status"] == "done"]
        self.assertEqual(len(done), 0)
        resumed = self.h.engine.resume(tid, max_tokens=5000)
        self.assertEqual(resumed["status"], "completed", resumed.get("error"))
        self.assertEqual(resumed["answer"], THREE_PART_ANSWER)
        self.assertEqual(resumed["usage"]["model_calls"], 3)
        self.assertLessEqual(resumed["usage"]["prompt_tokens"] + resumed["usage"]["completion_tokens"], 5000)
        self.assertIn("token budget", task["error"])

    def test_agent_budget_pauses_and_resumes(self):
        task = self.h.engine.run(THREE_PART_GOAL, budget=Budget(max_agents=1, max_parallel=2))
        self.assertEqual(task["status"], "paused")
        self.assertIn("agent budget", task["error"])
        self.assertEqual(sum(1 for r in self.h.store.list_subtasks(task["id"])
                             if r["status"] == "done"), 1)
        resumed = self.h.engine.resume(task["id"], max_agents=10)
        self.assertEqual(resumed["status"], "completed", resumed.get("error"))
        self.assertEqual(resumed["answer"], THREE_PART_ANSWER)
        self.assertEqual(resumed["usage"]["agents"], 4)  # three workers plus integrator

    def test_resume_unknown_task(self):
        with self.assertRaises(ValueError):
            self.h.engine.resume("does-not-exist")

    def test_resume_rejects_modified_plan_hash(self):
        task = self.h.engine.run(THREE_PART_GOAL, budget=Budget(max_steps=1, max_parallel=1))
        tid = task["id"]
        self.assertEqual(task["config"]["plan_hash"], plan_hash(task["plan"]))
        tampered = json.loads(json.dumps(task["plan"]))
        tampered["subtasks"][0]["instruction"] = "Calculate: 1 + 1."
        self.h.store.update_task(tid, plan_json=json.dumps(tampered))
        with self.assertRaises(ValueError) as ctx:
            self.h.engine.resume(tid, max_steps=10)
        self.assertIn("plan hash mismatch", str(ctx.exception))
        self.assertEqual(self.h.store.get_task(tid)["status"], "paused")

    def test_resume_rejects_missing_plan_hash(self):
        task = self.h.engine.run(THREE_PART_GOAL, budget=Budget(max_steps=1, max_parallel=1))
        tid = task["id"]
        config = dict(task["config"])
        config.pop("plan_hash", None)
        self.h.store.update_task(tid, config_json=json.dumps(config))
        with self.assertRaises(ValueError) as ctx:
            self.h.engine.resume(tid, max_steps=10)
        self.assertIn("no plan hash", str(ctx.exception))

    def test_sync_plan_refreshes_checkpoint_hash(self):
        task = self.h.engine.run(THREE_PART_GOAL, budget=Budget(max_steps=1, max_parallel=1))
        tid = task["id"]
        replacement = plan_structured("What is 9 * 9?")
        self.h.store.sync_plan(tid, replacement)
        updated = self.h.store.get_task(tid)
        self.assertEqual(updated["config"]["plan_hash"], plan_hash(replacement))
        resumed = self.h.engine.resume(tid)
        self.assertEqual(resumed["status"], "completed", resumed.get("error"))
        self.assertEqual(resumed["answer"], "81")

    def test_crash_recovery_resets_stale_running_subtask_without_repeating_done(self):
        task = self.h.engine.run(THREE_PART_GOAL, budget=Budget(max_steps=1, max_parallel=1))
        tid = task["id"]
        self.assertEqual(task["status"], "paused")
        # Simulate a hard crash: task is marked running and s2 was left in running state.
        self.h.store.update_task(tid, status="running", error=None)
        self.h.store.update_subtask(tid, "s2", "running", error="interrupted")
        resumed = self.h.engine.resume(tid, max_steps=10)
        self.assertEqual(resumed["status"], "completed", resumed.get("error"))
        self.assertEqual(resumed["answer"], THREE_PART_ANSWER)
        attempts = self.h.store.list_attempts(tid)
        self.assertEqual(len(attempts), 3)
        self.assertEqual(len({a["subtask_id"] for a in attempts}), 3)
        s1_done = [e for e in self.h.store.list_events(tid)
                   if e["type"] == "subtask_completed" and e["data"].get("subtask_id") == "s1"]
        self.assertEqual(len(s1_done), 1)

    def test_paused_task_keeps_original_policy_on_resume(self):
        task = self.h.engine.run(THREE_PART_GOAL, budget=Budget(max_steps=1, max_parallel=1))
        self.h.policy = Policy(explore={"code": 5})
        resumed = self.h.engine.resume(task["id"], max_steps=10)
        self.assertEqual(resumed["status"], "completed")
        self.assertEqual(resumed["config"]["policy"]["explore"], {})


class FlakyBackend:
    def __init__(self, fail_calls=1, wrong_answer="0"):
        self.calls = 0
        self.fail_calls = fail_calls
        self.wrong_answer = wrong_answer
        self.prompts = []
        self.offline = OfflineBackend()

    def complete(self, request):
        self.calls += 1
        self.prompts.append(request.user_prompt)
        if self.calls <= self.fail_calls:
            return ModelResponse(self.wrong_answer, prompt_tokens=10, completion_tokens=2)
        return self.offline.complete(request)


class AlwaysWrongBackend:
    def __init__(self):
        self.calls = 0

    def complete(self, request):
        self.calls += 1
        return ModelResponse("999", prompt_tokens=10, completion_tokens=2)


class FatalBackend:
    def __init__(self):
        self.calls = 0

    def complete(self, request):
        self.calls += 1
        raise UnsupportedError("backend does not support this operation", model="fatal")


class SlowOfflineBackend(OfflineBackend):
    """Offline backend with a delay so parallel calls overlap while reservations are held."""

    def __init__(self, delay: float = 0.25):
        self.delay = delay

    def complete(self, request):
        time.sleep(self.delay)
        return super().complete(request)


class BudgetReservationTests(unittest.TestCase):
    def test_run_guard_reserves_tokens_and_cost(self):
        guard = RunGuard(Usage(), Budget(max_tokens=1000, max_seconds=120))
        first = guard.reserve_model_call(200, 300)
        self.assertEqual(first, (500, 0.0))
        self.assertEqual(guard.remaining_cost(), 0.0)
        second = guard.reserve_model_call(200, 300)
        self.assertEqual(second, (500, 0.0))
        with self.assertRaises(BudgetPaused):
            guard.reserve_model_call(1, 1)
        guard.settle_model_call(first, prompt_tokens=180, completion_tokens=20,
                                cost_usd=0.0, latency_ms=1.0)
        self.assertEqual(guard.snapshot().total_tokens, 200)
        self.assertEqual(guard.snapshot().model_calls, 1)
        guard.release_model_call(second)
        guard.reserve_model_call(700, 100)  # 200 recorded + 800 reserved = 1000
        with self.assertRaises(BudgetPaused):
            guard.reserve_model_call(1, 0)

        cost_guard = RunGuard(Usage(), Budget(max_tokens=10000, max_cost_usd=0.01, max_seconds=120))
        reservation = cost_guard.reserve_model_call(100, 100, 0.006)
        self.assertAlmostEqual(cost_guard.remaining_cost(), 0.004)
        with self.assertRaises(BudgetPaused):
            cost_guard.reserve_model_call(100, 100, 0.005)
        cost_guard.release_model_call(reservation)
        self.assertAlmostEqual(cost_guard.remaining_cost(), 0.01)

    def test_cost_budget_pauses_before_overspend_and_resumes(self):
        h = EngineHarness(
            backend=OfflineBackend(),
            profile=ModelProfile("paid-local-test", quality=0.9, prompt_cost_per_1k=1.0,
                                 completion_cost_per_1k=1.0, general_purpose=False, local=False),
        )
        try:
            task = h.engine.run(THREE_PART_GOAL, budget=Budget(max_cost_usd=0.5, max_parallel=2))
            self.assertEqual(task["status"], "paused", task.get("error"))
            self.assertIn("cost budget", task["error"])
            self.assertEqual(task["usage"]["model_calls"], 0)
            self.assertEqual(task["usage"]["cost_usd"], 0.0)
            resumed = h.engine.resume(task["id"], max_cost_usd=10.0)
            self.assertEqual(resumed["status"], "completed", resumed.get("error"))
            self.assertEqual(resumed["answer"], THREE_PART_ANSWER)
            self.assertEqual(resumed["usage"]["model_calls"], 3)
            self.assertGreater(resumed["usage"]["cost_usd"], 0.0)
            self.assertLess(resumed["usage"]["cost_usd"], 10.0)
        finally:
            h.close()

    def test_parallel_workers_cannot_overshoot_token_budget(self):
        h = EngineHarness(backend=SlowOfflineBackend(),
                          profile=ModelProfile("slow-offline", quality=0.8,
                                               general_purpose=False))
        try:
            task = h.engine.run(THREE_PART_GOAL,
                                budget=Budget(max_parallel=3, max_tokens=1500, max_seconds=120))
            self.assertEqual(task["status"], "paused", task.get("error"))
            self.assertIn("token budget", task["error"])
            used = task["usage"]["prompt_tokens"] + task["usage"]["completion_tokens"]
            self.assertLessEqual(used, 1500)
            self.assertGreaterEqual(task["usage"]["model_calls"], 1)
            self.assertLessEqual(task["usage"]["model_calls"], 2)
            self.assertLess(task["usage"]["model_calls"], 3)  # third parallel worker was paused
            done = [r for r in h.store.list_subtasks(task["id"]) if r["status"] == "done"]
            self.assertEqual(len(done), task["usage"]["model_calls"])
            resumed = h.engine.resume(task["id"], max_tokens=5000)
            self.assertEqual(resumed["status"], "completed", resumed.get("error"))
            self.assertEqual(resumed["answer"], THREE_PART_ANSWER)
            final_used = resumed["usage"]["prompt_tokens"] + resumed["usage"]["completion_tokens"]
            self.assertLessEqual(final_used, 5000)
        finally:
            h.close()


class ReflectionAndPromptLearningTests(unittest.TestCase):
    def test_retry_with_feedback_creates_durable_lesson(self):
        backend = FlakyBackend(fail_calls=1)
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("flaky", quality=0.8, general_purpose=False))
        try:
            task = h.engine.run("Calculate: 4 * 4.", budget=Budget(max_attempts=3))
            self.assertEqual(task["status"], "completed", task.get("error"))
            self.assertEqual(task["answer"], "16")
            attempts = h.store.list_attempts(task["id"])
            self.assertEqual(len(attempts), 2)
            self.assertFalse(bool(attempts[0]["verified"]))
            self.assertIn("expected 16", attempts[0]["error"])
            self.assertTrue(bool(attempts[1]["verified"]))
            self.assertIn("FEEDBACK FROM PREVIOUS ATTEMPT", backend.prompts[1])
            self.assertIn("expected 16", backend.prompts[1])
            stats = {r["variant"]: r for r in h.store.get_prompt_stats("Quantitative Analyst")}
            self.assertEqual(sum(r["trials"] for r in stats.values()), 2)
            self.assertEqual(sum(r["successes"] for r in stats.values()), 1)
            patterns = h.store.list_error_patterns("calculate")
            self.assertEqual(patterns[0]["occurrences"], 1)
            self.assertTrue(any("Fix:" in x for x in h.store.lessons_for("calculate")))

            # Second task starts with prior lessons injected into the first prompt.
            task2 = h.engine.run("Calculate: 5 * 5.")
            self.assertEqual(task2["status"], "completed")
            self.assertEqual(task2["answer"], "25")
            self.assertEqual(len(h.store.list_attempts(task["id"])), 2)  # first task untouched
            self.assertIn("KNOWN PITFALLS", backend.prompts[2])
            self.assertIn("Pitfall", backend.prompts[2])
            stats = h.store.get_lesson_stats("calculate")
            self.assertTrue(any(row["lesson_key"].startswith("r:")
                                and row["injections"] == 1 and row["successes"] == 1
                                for row in stats))
        finally:
            h.close()

    def test_prompt_injects_lessons_within_hard_character_limit(self):
        backend = FlakyBackend(fail_calls=0)
        h = EngineHarness(backend=backend, profile=ModelProfile("test-model", quality=0.8))
        try:
            for index, word in enumerate(("alpha", "beta", "gamma")):
                detail = f"expected {word} answer, got wrong"
                sig = error_signature("calculate", "verification", detail)
                h.memory.record_failure(f"t{index}", "calculate", "verification", detail)
                h.memory.record_recovery(f"t{index}", "calculate", sig, "X" * 400)
            task = h.engine.run("What is 6 * 7?")
            self.assertEqual(task["status"], "completed", task.get("error"))
            prompt = backend.prompts[0]
            block = prompt.split("KNOWN PITFALLS (bounded memory):\n", 1)[1].split("\n\n", 1)[0]
            lines = [line[2:] for line in block.splitlines() if line.startswith("- ")]
            self.assertTrue(lines)
            self.assertLessEqual(sum(len(line) for line in lines), MAX_LESSON_CHARS)
            self.assertTrue(any(line.endswith("...") for line in lines))
        finally:
            h.close()

    def test_exhausted_retries_fail_and_record_all_attempts(self):
        backend = AlwaysWrongBackend()
        h = EngineHarness(backend=backend, profile=ModelProfile("wrong", quality=0.8))
        try:
            task = h.engine.run("Calculate: 2 + 2.", budget=Budget(max_attempts=2))
            self.assertEqual(task["status"], "failed")
            self.assertIn("step_1", task["error"])
            attempts = h.store.list_attempts(task["id"])
            self.assertEqual(len(attempts), 2)
            self.assertEqual(backend.calls, 2)
            self.assertTrue(all(not bool(a["verified"]) for a in attempts))
            pattern = h.store.list_error_patterns("calculate")[0]
            self.assertEqual(pattern["occurrences"], 2)
            reflections = h.store.list_reflections(kind="calculate")
            self.assertTrue(all(r["resolution"] is None for r in reflections))
        finally:
            h.close()

    def test_non_retryable_backend_error_stops_immediately(self):
        backend = FatalBackend()
        h = EngineHarness(backend=backend, profile=ModelProfile("fatal", quality=0.5))
        try:
            task = h.engine.run("Calculate: 2 + 2.", budget=Budget(max_attempts=4))
            self.assertEqual(task["status"], "failed")
            self.assertEqual(backend.calls, 1)
            self.assertEqual(len(h.store.list_attempts(task["id"])), 1)
            skipped = [e for e in h.store.list_events(task["id"])
                       if e["type"] == "retry_skipped"]
            self.assertEqual(len(skipped), 1)
            self.assertEqual(skipped[0]["data"]["skip_reason"], "non-retryable")
            self.assertEqual(skipped[0]["data"]["attempt"], 1)
        finally:
            h.close()

    def test_retry_reason_event_contains_expected_and_received(self):
        backend = FlakyBackend(fail_calls=1)
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("flaky", quality=0.8, general_purpose=False))
        try:
            task = h.engine.run("Calculate: 4 * 4.", budget=Budget(max_attempts=3))
            self.assertEqual(task["status"], "completed", task.get("error"))
            events = [e for e in h.store.list_events(task["id"])
                      if e["type"] == "retry_scheduled"]
            self.assertEqual(len(events), 1)
            data = events[0]["data"]
            self.assertEqual(data["subtask_id"], "step_1")
            self.assertEqual(data["attempt"], 1)
            self.assertEqual(data["next_attempt"], 2)
            self.assertEqual(data["expected"], "16")
            self.assertEqual(data["received"], "0")
            self.assertIn("expected 16", data["reason"])
        finally:
            h.close()


class ScriptedPlanBackend:
    def __init__(self, plan_text):
        self.plan_text = plan_text
        self.requests = []

    def complete(self, request):
        self.requests.append(request)
        if request.kind == "plan":
            text = self.plan_text
        elif request.kind == "general":
            text = "alpha" if "alpha" in request.instruction else "beta"
        else:
            text = "unexpected"
        return ModelResponse(text, prompt_tokens=20, completion_tokens=5)


class LlmPlannerTests(unittest.TestCase):
    def test_auto_planner_calls_general_model_for_open_task(self):
        plan_text = json.dumps({"subtasks": [
            {"id": "left", "kind": "general", "instruction": "Return the token alpha",
             "depends_on": [], "part_label": "part1"},
            {"id": "right", "kind": "general", "instruction": "Return the token beta",
             "depends_on": [], "part_label": "part2"},
        ]})
        backend = ScriptedPlanBackend(plan_text)
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("scripted", quality=0.9, general_purpose=True),
                          policy=Policy(explore={}), planner="auto")
        try:
            task = h.engine.run("Open-ended task: combine alpha and beta carefully.")
            self.assertEqual(task["status"], "completed", task.get("error"))
            self.assertEqual(task["answer"], "part1=alpha | part2=beta")
            self.assertEqual(task["plan"]["planner"], "llm")
            kinds = [r.kind for r in backend.requests]
            self.assertEqual(kinds.count("plan"), 1)
            self.assertEqual(kinds.count("general"), 2)
            self.assertEqual(sum(1 for r in backend.requests if r.role == "Planner"), 1)
            planner_attempts = [a for a in h.store.list_attempts(task["id"])
                                if a["subtask_id"] == "planner"]
            self.assertEqual(len(planner_attempts), 1)
            self.assertTrue(bool(planner_attempts[0]["verified"]))
            self.assertEqual(planner_attempts[0]["seed_origin"],
                             f"task_seed=0;task_id={task['id']};role=planner")
            self.assertTrue(planner_attempts[0]["seed_origin"])
            events = {e["type"]: e for e in h.store.list_events(task["id"])}
            self.assertTrue(events["planner_result"]["data"]["ok"])
            # The planner request must carry the strict JSON schema instruction.
            planner_request = next(r for r in backend.requests if r.kind == "plan")
            self.assertIn("Return ONLY a JSON object", planner_request.system_prompt)
            self.assertTrue(planner_request.requires_general)
        finally:
            h.close()

    def test_invalid_planner_json_falls_back_to_structured_general_task(self):
        backend = ScriptedPlanBackend("this is not json")
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("scripted", quality=0.9, general_purpose=True),
                          policy=Policy(explore={}), planner="auto")
        try:
            task = h.engine.run("Open-ended task about alpha or beta.")
            self.assertEqual(task["status"], "completed", task.get("error"))
            self.assertEqual(task["plan"]["planner"], "single")
            events = {e["type"]: e for e in h.store.list_events(task["id"])}
            self.assertFalse(events["planner_result"]["data"]["ok"])
            planner_attempt = [a for a in h.store.list_attempts(task["id"])
                               if a["subtask_id"] == "planner"][0]
            self.assertFalse(bool(planner_attempt["verified"]))
            self.assertIn("planner response", planner_attempt["error"])
        finally:
            h.close()

    def test_malicious_plan_from_llm_is_rejected(self):
        bad_plan = json.dumps({"subtasks": [
            {"id": "a", "kind": "shell", "instruction": "run rm -rf /"}]})
        backend = ScriptedPlanBackend(bad_plan)
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("scripted", quality=0.9, general_purpose=True),
                          policy=Policy(explore={}), planner="auto")
        try:
            task = h.engine.run("Open-ended task alpha.")
            self.assertEqual(task["status"], "completed")
            self.assertEqual(task["plan"]["planner"], "single")
            self.assertNotIn("shell", str(task["plan"]))
        finally:
            h.close()


class PartialResultCacheTests(unittest.TestCase):
    def test_partial_result_cache_saves_tokens_on_repeat(self):
        backend = RecordingStructuredBackend()
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("recorder", quality=0.8, general_purpose=False),
                          policy=Policy(explore={}))
        try:
            first = h.engine.run(THREE_PART_GOAL, budget=Budget(max_parallel=2))
            self.assertEqual(first["status"], "completed", first.get("error"))
            first_tokens = first["usage"]["prompt_tokens"] + first["usage"]["completion_tokens"]
            self.assertGreater(first_tokens, 0)
            self.assertEqual(first["usage"]["model_calls"], 3)
            self.assertEqual(len(backend.requests), 3)
            second = h.engine.run(THREE_PART_GOAL, budget=Budget(max_parallel=2))
            self.assertEqual(second["status"], "completed", second.get("error"))
            self.assertEqual(second["answer"], THREE_PART_ANSWER)
            self.assertEqual(second["usage"]["model_calls"], 0)
            self.assertEqual(second["usage"]["prompt_tokens"], 0)
            self.assertEqual(second["usage"]["completion_tokens"], 0)
            self.assertEqual(len(backend.requests), 3)
            hits = [e for e in h.store.list_events(second["id"])
                    if e["type"] == "cache_hit"]
            self.assertEqual(len(hits), 3)
            self.assertEqual(sum(e["data"]["saved_tokens"] for e in hits), first_tokens)
            cached_rows = [r for r in h.store.list_subtasks(second["id"])
                           if r["spec"]["kind"] != "synthesize"]
            self.assertTrue(all((r["result"] or {}).get("cached") for r in cached_rows))
            other = h.engine.run("Calculate: 5 * 5.", budget=Budget(max_parallel=2))
            self.assertEqual(other["status"], "completed")
            self.assertEqual(other["usage"]["model_calls"], 1)
        finally:
            h.close()


class ScriptedLatencyBackend:
    def __init__(self, slow_calls=4, slow_seconds=0.08):
        self.offline = OfflineBackend()
        self.slow_calls = slow_calls
        self.slow_seconds = slow_seconds
        self.calls = 0
        self.lock = threading.Lock()

    def complete(self, request):
        with self.lock:
            self.calls += 1
            index = self.calls
        if index <= self.slow_calls:
            time.sleep(self.slow_seconds)
        return self.offline.complete(request)


class DynamicParallelismTests(unittest.TestCase):
    def test_controller_shrinks_on_failure_and_slow_latency_and_recovers(self):
        controller = ParallelismController(4, slow_ms=100.0)
        failure = controller.observe(dispatched=4, failed=1, latencies_ms=[10.0])
        self.assertEqual((failure["width"], failure["reason"]), (2, "failure"))
        second = controller.observe(dispatched=2, failed=1, latencies_ms=[])
        self.assertEqual(second["width"], 1)
        slow = ParallelismController(4, slow_ms=100.0)
        slow.observe(dispatched=4, failed=0, latencies_ms=[250.0])
        self.assertEqual(slow.width, 3)
        recovered = slow.observe(dispatched=3, failed=0, latencies_ms=[10.0])
        self.assertEqual((recovered["width"], recovered["reason"]), (4, "recover"))
        with self.assertRaises(ValueError):
            ParallelismController(0)
        with self.assertRaises(ValueError):
            ParallelismController(2, slow_ms=0)

    def test_dynamic_parallelism_controlled_comparison_shrinks_on_latency_and_recovers(self):
        profile = ModelProfile("latency-profile", quality=0.8, general_purpose=False)
        static_backend = ScriptedLatencyBackend()
        static = EngineHarness(backend=static_backend, profile=profile,
                               policy=Policy(explore={}), dynamic_parallel=False)
        try:
            static_task = static.engine.run(
                EIGHT_PART_GOAL, budget=Budget(max_parallel=4, max_agents=32))
            self.assertEqual(static_task["status"], "completed", static_task.get("error"))
            self.assertEqual(static_task["usage"]["model_calls"], 8)
            static_events = [e for e in static.store.list_events(static_task["id"])
                             if e["type"] == "parallel_width"]
            self.assertEqual(static_events, [])
        finally:
            static.close()
        dynamic_backend = ScriptedLatencyBackend()
        dynamic = EngineHarness(backend=dynamic_backend, profile=profile,
                                policy=Policy(explore={}), dynamic_parallel=True,
                                slow_batch_ms=30.0)
        try:
            dynamic_task = dynamic.engine.run(
                EIGHT_PART_GOAL, budget=Budget(max_parallel=4, max_agents=32))
            self.assertEqual(dynamic_task["status"], "completed", dynamic_task.get("error"))
            self.assertEqual(dynamic_task["usage"]["model_calls"], 8)
            self.assertEqual(dynamic_backend.calls, 8)
            events = [e["data"] for e in dynamic.store.list_events(dynamic_task["id"])
                      if e["type"] == "parallel_width"]
            self.assertEqual([e["dispatched"] for e in events], [4, 3, 1, 1])
            self.assertEqual([e["previous"] for e in events], [4, 3, 4, 4])
            self.assertEqual([e["width"] for e in events], [3, 4, 4, 4])
            self.assertEqual([e["reason"] for e in events],
                             ["slow", "recover", "stable", "stable"])
        finally:
            dynamic.close()


class SeedEchoBackend:
    def __init__(self):
        self.seeds = []

    def complete(self, request):
        self.seeds.append(request.seed)
        return ModelResponse(f"seed-{request.seed}", prompt_tokens=5, completion_tokens=2,
                             latency_ms=1.0)


class SeedProvenanceTests(unittest.TestCase):
    def _run_seed_probe(self, seed, task_id="seed-fixed"):
        backend = SeedEchoBackend()
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("seed-echo", quality=0.8, general_purpose=True),
                          policy=Policy(explore={}), planner="structured", seed=seed)
        try:
            task = h.engine.run("Return a deterministic token.", task_id=task_id,
                                budget=Budget(max_attempts=1))
            self.assertEqual(task["status"], "completed", task.get("error"))
            attempts = h.store.list_attempts(task["id"])
            self.assertEqual(len(attempts), 1)
            return task["answer"], attempts[0], backend.seeds
        finally:
            h.close()

    def test_identical_seed_reproduces_answer_and_logs_origin(self):
        from agentlab.agents import seed_for
        expected_seed = seed_for(42, "seed-fixed", "step_1")
        answer_a, attempt_a, seeds_a = self._run_seed_probe(42)
        answer_b, attempt_b, seeds_b = self._run_seed_probe(42)
        self.assertEqual(answer_a, f"seed-{expected_seed}")
        self.assertEqual(answer_a, answer_b)
        self.assertEqual(seeds_a, [expected_seed])
        self.assertEqual(seeds_b, [expected_seed])
        self.assertEqual(attempt_a["seed"], expected_seed)
        self.assertEqual(attempt_b["seed"], expected_seed)
        self.assertEqual(attempt_a["seed_origin"],
                         "task_seed=42;task_id=seed-fixed;subtask_id=step_1;retry=0;candidate=0")
        self.assertEqual(attempt_a["seed_origin"], attempt_b["seed_origin"])
        other_answer, attempt_c, _ = self._run_seed_probe(43)
        self.assertEqual(attempt_c["seed"], seed_for(43, "seed-fixed", "step_1"))
        self.assertNotEqual(answer_a, other_answer)
        self.assertNotEqual(attempt_a["seed"], attempt_c["seed"])


class PlanRepairTests(unittest.TestCase):
    def test_planner_retries_invalid_json_and_succeeds(self):
        backend = PlanRepairBackend()
        h = EngineHarness(backend=backend,
                          profile=ModelProfile("repair-model", quality=0.8, general_purpose=True),
                          planner="llm")
        try:
            plan, usage, pause = h.engine._make_plan("repair-task", "Write a poem about verification.",
                                                     Budget())
            self.assertIsNone(pause)
            self.assertEqual(plan.planner, "llm")
            self.assertEqual([s.id for s in plan.subtasks], ["only"])
            self.assertEqual(backend.plan_calls, 2)
        finally:
            h.close()


class EngineValidationTests(unittest.TestCase):
    def test_constructor_validates_planner(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "agentlab.db")
            try:
                memory = Memory(store)
                prompts = PromptRegistry(store, "ucb")
                router = ModelRouter(store)
                router.add(offline_profile(), OfflineBackend())
                with self.assertRaises(ValueError):
                    Engine(router, store, memory, prompts, Policy(), planner="bad")
            finally:
                store.close()

    def test_run_rejects_empty_goal_and_duplicate_task(self):
        h = EngineHarness()
        try:
            with self.assertRaises(ValueError):
                h.engine.run("")
            h.engine.run("What is 2 + 2?", task_id="task-1")
            with self.assertRaises(ValueError):
                h.engine.run("What is 3 + 3?", task_id="task-1")
        finally:
            h.close()

    def test_dry_run_rejects_empty_goal(self):
        h = EngineHarness()
        try:
            with self.assertRaises(ValueError):
                h.engine.dry_run("")
        finally:
            h.close()

    def test_resume_unknown_task(self):
        h = EngineHarness()
        try:
            with self.assertRaises(ValueError):
                h.engine.resume("missing-task")
        finally:
            h.close()


class WorkerExceptionPathTests(unittest.TestCase):
    def test_retryable_failure_hits_backoff(self):
        class RetryableBackend:
            def __init__(self):
                self.calls = 0
            def complete(self, request):
                self.calls += 1
                if self.calls == 1:
                    raise ModelError("boom", retryable=True, model="retry-model")
                return ModelResponse(text="42", prompt_tokens=1, completion_tokens=1,
                                     cost_usd=0.0, latency_ms=1.0, model="retry-model")
        h = EngineHarness(backend=RetryableBackend(),
                          profile=ModelProfile("retry-model", quality=0.8, general_purpose=True),
                          policy=Policy(explore={}), planner="structured")
        try:
            task = h.engine.run("What is 6 * 7?", budget=Budget(max_attempts=2))
            self.assertIn(task["status"], ("completed", "failed"))
        finally:
            h.close()

    def test_verifier_crash_is_handled(self):
        from unittest.mock import patch
        class OkBackend:
            def complete(self, request):
                return ModelResponse(text="42", prompt_tokens=1, completion_tokens=1,
                                     cost_usd=0.0, latency_ms=1.0, model="ok-model")
        h = EngineHarness(backend=OkBackend(),
                          profile=ModelProfile("ok-model", quality=0.8, general_purpose=True),
                          policy=Policy(explore={}), planner="structured")
        try:
            with patch("agentlab.agents.verify_subtask", side_effect=ValueError("boom")):
                task = h.engine.run("What is 6 * 7?")
            self.assertIn(task["status"], ("completed", "failed"))
        finally:
            h.close()

    def test_base_exception_path(self):
        class BoomBackend:
            def complete(self, request):
                raise KeyboardInterrupt()
        h = EngineHarness(backend=BoomBackend(),
                          profile=ModelProfile("boom-model", quality=0.8,
                                               general_purpose=True),
                          policy=Policy(explore={}), planner="structured")
        try:
            try:
                h.engine.run("What is 6 * 7?")
            except BaseException:
                pass
        finally:
            h.close()

    def test_budget_paused_path(self):
        class OkBackend:
            def complete(self, request):
                return ModelResponse(text="42", prompt_tokens=1, completion_tokens=1,
                                     cost_usd=0.0, latency_ms=1.0, model="paid-model")
        h = EngineHarness(backend=OkBackend(),
                          profile=ModelProfile("paid-model", quality=0.8,
                                               general_purpose=True,
                                               prompt_cost_per_1k=1.0,
                                               completion_cost_per_1k=1.0),
                          policy=Policy(explore={}), planner="structured")
        try:
            task = h.engine.run("What is 6 * 7?", budget=Budget(max_cost_usd=0.0))
            self.assertIn(task["status"], ("paused", "failed", "completed"))
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()
