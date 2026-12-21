import json
import tempfile
import unittest
from pathlib import Path

from agentlab.engine import Engine
from agentlab.memory import Memory
from agentlab.models import ModelResponse, OfflineBackend
from agentlab.planner import parse_plan_response, plan_structured, repair_plan
from agentlab.prompts import PromptRegistry
from agentlab.router import ModelRouter
from agentlab.store import Store
from agentlab.types import Budget, ModelProfile, Policy


class RepairPlanUnitTests(unittest.TestCase):
    def test_reclassify_mislabeled_general_subtask(self):
        plan = parse_plan_response(json.dumps({"subtasks": [
            {"id": "calc", "kind": "general", "instruction": "Calculate: 6 * 7."}]}), "goal")
        self.assertEqual(plan.subtasks[0].kind, "general")
        repaired, info = repair_plan(plan, "calc")
        self.assertEqual(info["strategy"], "reclassify")
        self.assertEqual(repaired.subtask("calc").kind, "calculate")
        self.assertEqual(repaired.subtask("calc").inputs["expression"], "6 * 7")
        self.assertEqual(repaired.root_id, "calc")

    def test_split_numbered_general_root(self):
        goal = "Do both:\n(1) Calculate: 2 + 2.\n(2) Calculate: 3 * 3."
        plan = parse_plan_response(json.dumps({"subtasks": [
            {"id": "all", "kind": "general", "instruction": goal}]}), goal)
        repaired, info = repair_plan(plan, "all")
        self.assertEqual(info["strategy"], "split")
        self.assertEqual(repaired.root_id, "all_join")
        self.assertEqual([s.kind for s in repaired.subtasks],
                         ["calculate", "calculate", "synthesize"])
        self.assertEqual([s.part_label for s in repaired.subtasks], ["part1", "part2", None])
        self.assertEqual(repaired.subtask("all_join").depends_on, ["all_p1", "all_p2"])

    def test_escalate_to_general_only_when_allowed(self):
        plan = parse_plan_response(json.dumps({"subtasks": [
            {"id": "calc", "kind": "calculate", "instruction": "Calculate: 2 + * 3."}]}), "goal")
        # The planner gave no parsed inputs, so the first repair fills them from the instruction.
        filled, info = repair_plan(plan, "calc", set(), allow_general=False)
        self.assertEqual(info["strategy"], "reclassify")
        self.assertEqual(filled.subtask("calc").inputs["expression"], "2 + * 3")
        self.assertIsNone(repair_plan(filled, "calc", {"reclassify"}, allow_general=False))
        repaired, info = repair_plan(filled, "calc", {"reclassify"}, allow_general=True)
        self.assertEqual(info["strategy"], "escalate_general")
        self.assertEqual(repaired.subtask("calc").kind, "general")

    def test_tried_strategies_are_not_repeated(self):
        plan = parse_plan_response(json.dumps({"subtasks": [
            {"id": "calc", "kind": "calculate", "instruction": "Calculate: 2 + * 3."}]}), "goal")
        filled, _ = repair_plan(plan, "calc")
        general_plan, _ = repair_plan(filled, "calc", {"reclassify"}, allow_general=True)
        self.assertIsNone(repair_plan(general_plan, "calc", {"reclassify", "escalate_general"},
                                      allow_general=True))

    def test_budget_replan_limits(self):
        self.assertEqual(Budget().max_replans, 2)
        with self.assertRaises(ValueError):
            Budget(max_replans=-1)
        with self.assertRaises(ValueError):
            Budget(max_replans=9)


class PlannerScriptBackend:
    """Scripted general-purpose backend: returns a fixed plan and short general answers."""

    def __init__(self, plan_payload, general_answer="alpha"):
        self.plan_payload = plan_payload
        self.general_answer = general_answer
        self.requests = []
        self.offline = OfflineBackend()

    def complete(self, request):
        self.requests.append(request)
        if request.kind == "plan":
            text = json.dumps(self.plan_payload)
        elif request.kind == "general":
            text = "beta" if "beta" in request.instruction else self.general_answer
        else:
            return self.offline.complete(request)
        return ModelResponse(text, prompt_tokens=30, completion_tokens=20)


class ReplanHarness:
    def __init__(self, backend, *, profile=None, planner="llm", policy=None, seed=0):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "agentlab.db")
        self.memory = Memory(self.store)
        self.policy = policy or Policy(explore={})
        self.prompts = PromptRegistry(self.store, self.policy.prompt_strategy)
        self.router = ModelRouter(self.store)
        self.router.add(profile or ModelProfile("scripted", quality=0.9, general_purpose=True),
                        backend)
        self.engine = Engine(self.router, self.store, self.memory, self.prompts,
                             self.policy, seed=seed, planner=planner)

    def close(self):
        self.store.close()
        self.tmp.cleanup()


class ReplanEngineTests(unittest.TestCase):
    def test_reclassify_repairs_mislabeled_general_subtask(self):
        backend = PlannerScriptBackend(
            {"subtasks": [{"id": "calc", "kind": "general", "instruction": "Calculate: 6 * 7."}]},
            general_answer="")
        h = ReplanHarness(backend)
        try:
            task = h.engine.run("Calculate: 6 * 7.", budget=Budget(max_attempts=1, max_replans=2))
            self.assertEqual(task["status"], "completed", task.get("error"))
            self.assertEqual(task["answer"], "42")
            events = [e for e in h.store.list_events(task["id"]) if e["type"] == "plan_repaired"]
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["data"]["strategy"], "reclassify")
            self.assertEqual(events[0]["data"]["new_kind"], "calculate")
            signature = events[0]["data"]["signature"]
            self.assertTrue(signature)
            sig_rows = h.store.repair_signature_stats()
            self.assertEqual(len(sig_rows), 1)
            self.assertEqual(sig_rows[0]["signature"], signature)
            self.assertEqual(sig_rows[0]["strategy"], "reclassify")
            self.assertEqual((sig_rows[0]["repairs"], sig_rows[0]["successes"],
                              sig_rows[0]["success_rate"]), (1, 1, 1.0))
            attempts = h.store.list_attempts(task["id"])
            self.assertEqual([a["subtask_id"] for a in attempts], ["planner", "calc", "calc"])
            self.assertEqual(task["usage"]["model_calls"], 3)
        finally:
            h.close()

    def test_split_repairs_single_general_plan_for_numbered_goal(self):
        goal = "Complete both parts.\n(1) Calculate: 2 + 2.\n(2) Calculate: 3 * 3."
        backend = PlannerScriptBackend(
            {"subtasks": [{"id": "all", "kind": "general", "instruction": goal}]},
            general_answer="")
        h = ReplanHarness(backend)
        try:
            task = h.engine.run(goal, budget=Budget(max_attempts=1, max_replans=2))
            self.assertEqual(task["status"], "completed", task.get("error"))
            self.assertEqual(task["answer"], "part1=4 | part2=9")
            events = [e for e in h.store.list_events(task["id"]) if e["type"] == "plan_repaired"]
            self.assertEqual([e["data"]["strategy"] for e in events], ["split"])
            self.assertEqual(task["plan"]["root_id"], "all_join")
            self.assertEqual(len(h.store.list_subtasks(task["id"])), 3)
        finally:
            h.close()

    def test_reclassify_fills_missing_inputs_for_llm_structured_subtask(self):
        backend = PlannerScriptBackend(
            {"subtasks": [{"id": "calc", "kind": "calculate",
                           "instruction": "Calculate: 6 * 7."}]},
            general_answer="unexpected")
        h = ReplanHarness(backend)
        try:
            task = h.engine.run("Calculate: 6 * 7.", budget=Budget(max_attempts=1, max_replans=2))
            self.assertEqual(task["status"], "completed", task.get("error"))
            self.assertEqual(task["answer"], "42")
            events = [e for e in h.store.list_events(task["id"]) if e["type"] == "plan_repaired"]
            self.assertEqual([e["data"]["strategy"] for e in events], ["reclassify"])
            self.assertIn("filled parsed", events[0]["data"]["detail"])
        finally:
            h.close()

    def test_escalate_general_after_structured_failure(self):
        backend = PlannerScriptBackend(
            {"subtasks": [{"id": "calc", "kind": "calculate",
                           "instruction": "Calculate: 2 + * 3."}]},
            general_answer="5")
        h = ReplanHarness(backend)
        try:
            task = h.engine.run("Calculate: 2 + * 3.", budget=Budget(max_attempts=1, max_replans=2))
            self.assertEqual(task["status"], "completed", task.get("error"))
            self.assertEqual(task["answer"], "5")
            events = [e for e in h.store.list_events(task["id"]) if e["type"] == "plan_repaired"]
            self.assertEqual([e["data"]["strategy"] for e in events],
                             ["reclassify", "escalate_general"])
        finally:
            h.close()

    def test_replan_cap_prevents_endless_repair(self):
        backend = PlannerScriptBackend(
            {"subtasks": [{"id": "calc", "kind": "general",
                           "instruction": "Calculate: 2 + * 3."}]},
            general_answer="")
        h = ReplanHarness(backend)
        try:
            task = h.engine.run("Calculate: 2 + * 3.", budget=Budget(max_attempts=1, max_replans=1))
            self.assertEqual(task["status"], "failed")
            events = [e for e in h.store.list_events(task["id"]) if e["type"] == "plan_repaired"]
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0]["data"]["strategy"], "reclassify")
            no_repair = h.engine.run("Calculate: 2 + * 3.",
                                     budget=Budget(max_attempts=1, max_replans=0))
            self.assertEqual(no_repair["status"], "failed")
            self.assertEqual(
                [e for e in h.store.list_events(no_repair["id"]) if e["type"] == "plan_repaired"],
                [])
        finally:
            h.close()


class PlannerBudgetTests(unittest.TestCase):
    def test_planner_call_reserves_tokens_and_pauses_before_call(self):
        plan_payload = {"subtasks": [
            {"id": "left", "kind": "general", "instruction": "Return alpha", "part_label": "part1"},
            {"id": "right", "kind": "general", "instruction": "Return beta", "part_label": "part2"},
        ]}
        backend = PlannerScriptBackend(plan_payload, general_answer="alpha")
        h = ReplanHarness(backend)
        try:
            task = h.engine.run("Open-ended task alpha beta.",
                                budget=Budget(max_tokens=100, max_attempts=1))
            self.assertEqual(task["status"], "paused", task.get("error"))
            self.assertIn("token budget", task["error"])
            self.assertEqual(task["usage"]["model_calls"], 0)
            self.assertEqual(task["usage"]["prompt_tokens"], 0)
            self.assertTrue(task["config"]["planner_pending"])
            self.assertEqual(backend.requests, [])
            resumed = h.engine.resume(task["id"], max_tokens=10000)
            self.assertEqual(resumed["status"], "completed", resumed.get("error"))
            self.assertEqual(resumed["plan"]["planner"], "llm")
            self.assertFalse(resumed["config"]["planner_pending"])
            self.assertEqual(resumed["answer"], "part1=alpha | part2=beta")
            planner_attempts = [a for a in h.store.list_attempts(task["id"])
                                if a["subtask_id"] == "planner"]
            self.assertEqual(len(planner_attempts), 1)
            self.assertEqual(resumed["usage"]["model_calls"], 3)
        finally:
            h.close()

    def test_planner_call_reserves_cost_and_pauses_before_call(self):
        plan_payload = {"subtasks": [{"id": "only", "kind": "general",
                                      "instruction": "Return alpha"}]}
        backend = PlannerScriptBackend(plan_payload, general_answer="alpha")
        paid = ModelProfile("paid-scripted", quality=0.9, prompt_cost_per_1k=1.0,
                            completion_cost_per_1k=1.0, general_purpose=True, local=False)
        h = ReplanHarness(backend, profile=paid)
        try:
            task = h.engine.run("Open-ended task alpha.",
                                budget=Budget(max_cost_usd=0.001, max_attempts=1))
            self.assertEqual(task["status"], "paused", task.get("error"))
            self.assertIn("cost budget", task["error"])
            self.assertEqual(task["usage"]["model_calls"], 0)
            self.assertEqual(backend.requests, [])
            resumed = h.engine.resume(task["id"], max_cost_usd=10.0)
            self.assertEqual(resumed["status"], "completed", resumed.get("error"))
            self.assertGreater(resumed["usage"]["cost_usd"], 0.0)
            self.assertLess(resumed["usage"]["cost_usd"], 10.0)
        finally:
            h.close()


if __name__ == "__main__":
    unittest.main()
