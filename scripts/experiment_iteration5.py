"""Controlled experiments for Iteration 5 (replanning and lesson usefulness).

Writes measured results to benchmarks/results/iteration5_experiments.json.
No hand-entered numbers: every value is computed from an actual run.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agentlab.benchmarks import grade_task
from agentlab.corpus import tasks_for_split
from agentlab.engine import Engine
from agentlab.memory import Memory, error_signature
from agentlab.models import ModelResponse, OfflineBackend, estimate_tokens
from agentlab.prompts import PromptRegistry
from agentlab.router import ModelRouter
from agentlab.store import Store
from agentlab.types import Budget, ModelProfile, Policy, Usage


class MislabelingPlannerBackend:
    """Simulated LLM planner: returns one `general` subtask for the whole goal and empty
    general answers, so every task fails unless the deterministic replanner repairs the plan."""

    def __init__(self, goal: str):
        self.goal = goal
        self.offline = OfflineBackend()
        self.plan_calls = 0
        self.general_calls = 0

    def complete(self, request):
        if request.kind == "plan":
            self.plan_calls += 1
            payload = {"subtasks": [{"id": "whole", "kind": "general",
                                     "instruction": self.goal}]}
            return ModelResponse(json.dumps(payload), prompt_tokens=30, completion_tokens=20)
        if request.kind == "general":
            self.general_calls += 1
            return ModelResponse("", prompt_tokens=20, completion_tokens=0)
        return self.offline.complete(request)


def run_replan_experiment() -> dict:
    tasks = [t for t in tasks_for_split("test") if t.grading != "code"]
    rows = []
    for mode, max_replans in (("without_replan", 0), ("with_replan", 2)):
        for task in tasks:
            backend = MislabelingPlannerBackend(task.goal)
            with tempfile.TemporaryDirectory(prefix="agentlab-replan-") as tmp:
                store = Store(Path(tmp) / "agentlab.db")
                memory = Memory(store)
                policy = Policy(explore={})
                prompts = PromptRegistry(store, policy.prompt_strategy)
                router = ModelRouter(store)
                router.add(ModelProfile("mislabeling-planner", quality=0.9,
                                        general_purpose=True), backend)
                engine = Engine(router, store, memory, prompts, policy, seed=0,
                                planner="llm")
                try:
                    row = engine.run(task.goal, budget=Budget(
                        max_attempts=1, max_tokens=30000, max_parallel=4,
                        max_replans=max_replans))
                    repairs = [e["data"] for e in store.list_events(row["id"], limit=10000)
                               if e["type"] == "plan_repaired"]
                finally:
                    store.close()
            grade = grade_task(task, row.get("answer") or "", row["status"],
                               row.get("error") or "")
            usage = Usage.from_dict(row.get("usage"))
            rows.append({
                "mode": mode, "task_id": task.id, "category": task.category,
                "status": row["status"], "success": bool(grade["success"]),
                "score": float(grade["score"]),
                "tokens": usage.total_tokens,
                "model_calls": usage.model_calls,
                "general_calls": backend.general_calls,
                "repairs": [r.get("strategy") for r in repairs],
                "detail": grade["detail"],
            })
    summary = {}
    for mode in ("without_replan", "with_replan"):
        subset = [r for r in rows if r["mode"] == mode]
        summary[mode] = {
            "runs": len(subset),
            "success_rate": round(sum(1 for r in subset if r["success"]) / len(subset), 4),
            "mean_quality": round(sum(r["score"] for r in subset) / len(subset), 4),
            "mean_tokens": round(sum(r["tokens"] for r in subset) / len(subset), 2),
            "mean_model_calls": round(sum(r["model_calls"] for r in subset) / len(subset), 3),
            "repairs": sum(len(r["repairs"]) for r in subset),
            "repair_strategies": sorted({s for r in subset for s in r["repairs"]}),
        }
    return {
        "hypothesis": "Deterministic plan repair recovers tasks whose LLM planner mislabeled "
                      "all structured work as `general` without additional model calls.",
        "metric": "task success rate, mean tokens, mean model calls, repairs used",
        "tasks": len(tasks), "summary": summary, "records": rows,
    }


def run_lesson_experiment() -> dict:
    with tempfile.TemporaryDirectory(prefix="agentlab-lessons-") as tmp:
        store = Store(Path(tmp) / "agentlab.db")
        memory = Memory(store)
        try:
            sig_a = error_signature("calculate", "verification", "expected 16, got 0")
            sig_b = error_signature("calculate", "verification", "expected 25, got prose")
            memory.record_failure("t1", "calculate", "verification", "expected 16, got 0")
            memory.record_recovery("t1", "calculate", sig_a, "retry with verifier feedback")
            memory.record_failure("t2", "calculate", "verification", "expected 25, got prose")
            memory.record_recovery("t2", "calculate", sig_b, "retry without changes")
            before = memory.lessons_with_keys("calculate", limit=3)
            key_a = next(k for k, text in before if "retry with verifier feedback" in text)
            key_b = next(k for k, text in before if "retry without changes" in text)
            for _ in range(3):
                memory.record_lesson_outcomes([key_a], "calculate", True)
            for _ in range(4):
                memory.record_lesson_outcomes([key_b], "calculate", False)
            after = memory.lessons_with_keys("calculate", limit=3)
            stats = store.get_lesson_stats("calculate")
            tokens_before = estimate_tokens("\n".join(text for _, text in before))
            tokens_after = estimate_tokens("\n".join(text for _, text in after))
            return {
                "hypothesis": "Outcome-weighted lessons rank helpful advice first and retire "
                              "advice that repeatedly fails to help, reducing prompt overhead.",
                "metric": "lesson order, retired lessons, estimated lesson prompt tokens",
                "order_before": [k for k, _ in before],
                "order_after": [k for k, _ in after],
                "helpful_key": key_a, "harmful_key": key_b,
                "harmful_retired": key_b not in [k for k, _ in after],
                "lesson_tokens_before": tokens_before,
                "lesson_tokens_after": tokens_after,
                "stats": stats,
            }
        finally:
            store.close()


def main() -> int:
    result = {
        "iteration": 5,
        "replan": run_replan_experiment(),
        "lesson_usefulness": run_lesson_experiment(),
    }
    out = Path("benchmarks/results/iteration5_experiments.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({"replan": result["replan"]["summary"],
                      "lessons": {k: result["lesson_usefulness"][k] for k in (
                          "order_before", "order_after", "harmful_retired",
                          "lesson_tokens_before", "lesson_tokens_after")}},
                     indent=2))
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
