"""Controlled lesson-transfer experiment (I-58/I-59).

This uses a deterministic simulated model, not a real LLM. It isolates the effect of lesson
injection: a new failure type returns a wrong answer until the injected lesson is present.
It also measures temporal decay of lesson ranking with old versus fresh successful lessons.

Writes `benchmarks/results/iteration15_lessons_transfer.json`.
"""
from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agentlab.engine import Engine  # noqa: E402
from agentlab.memory import Memory  # noqa: E402
from agentlab.models import ModelResponse, OfflineBackend, estimate_tokens  # noqa: E402
from agentlab.prompts import PromptRegistry  # noqa: E402
from agentlab.router import ModelRouter  # noqa: E402
from agentlab.store import Store  # noqa: E402
from agentlab.types import Budget, ModelProfile, Policy, Usage  # noqa: E402

LESSON_MARKER = "Use decimal division instead of integer truncation."


class LessonAwareBackend:
    """Simulated model for a new failure type: wrong answer unless the lesson is injected."""

    def __init__(self):
        self.offline = OfflineBackend()

    def complete(self, request):
        prompt = request.system_prompt + "\n" + request.user_prompt
        if request.kind == "calculate":
            text = "2.5" if LESSON_MARKER in prompt else "2"
            return ModelResponse(
                text=text,
                prompt_tokens=estimate_tokens(prompt),
                completion_tokens=estimate_tokens(text),
            )
        return self.offline.complete(request)


def seed_lesson(memory: Memory, store: Store) -> None:
    sig = memory.record_failure(
        "lesson-seed", "calculate", "verification", "expected 2.5, got truncated 2")
    memory.record_recovery("lesson-seed", "calculate", sig, LESSON_MARKER)


def run_trial(with_lesson: bool, index: int) -> dict:
    with tempfile.TemporaryDirectory(prefix="agentlab-lesson-transfer-") as tmp:
        store = Store(Path(tmp) / "agentlab.db")
        memory = Memory(store)
        try:
            if with_lesson:
                seed_lesson(memory, store)
            policy = Policy(explore={})
            prompts = PromptRegistry(store, policy.prompt_strategy)
            router = ModelRouter(store)
            router.add(ModelProfile("lesson-aware-sim", quality=0.8, general_purpose=False),
                       LessonAwareBackend())
            engine = Engine(router, store, memory, prompts, policy, seed=index)
            task = engine.run("What is 10 / 4?", budget=Budget(max_attempts=2, max_tokens=5000))
            usage = Usage.from_dict(task.get("usage"))
            return {
                "trial": index,
                "with_lesson": with_lesson,
                "status": task["status"],
                "answer": task.get("answer") or "",
                "success": task["status"] == "completed" and task.get("answer") == "2.5",
                "tokens": usage.total_tokens,
                "model_calls": usage.model_calls,
            }
        finally:
            store.close()


def run_transfer(trials: int = 20) -> dict:
    rows = []
    for with_lesson in (False, True):
        for index in range(trials):
            rows.append(run_trial(with_lesson, index))
    summary = {}
    for mode, flag in (("without_lesson", False), ("with_lesson", True)):
        subset = [row for row in rows if row["with_lesson"] is flag]
        summary[mode] = {
            "trials": len(subset),
            "success_rate": round(sum(row["success"] for row in subset) / len(subset), 4),
            "mean_tokens": round(sum(row["tokens"] for row in subset) / len(subset), 2),
            "mean_model_calls": round(sum(row["model_calls"] for row in subset) / len(subset), 3),
        }
    base = summary["without_lesson"]["mean_tokens"]
    saved = (base - summary["with_lesson"]["mean_tokens"]) / base * 100 if base else 0.0
    return {
        "hypothesis": "Injecting a stored lesson for a new failure type removes the repeated "
                      "wrong attempt and reduces tokens.",
        "metric": "success rate, mean tokens, mean model calls (with vs without lesson)",
        "model": "deterministic lesson-aware simulated backend (not an LLM)",
        "lesson_marker": LESSON_MARKER,
        "summary": summary,
        "token_savings_pct": round(saved, 2),
        "records": rows,
    }


def run_decay_comparison() -> dict:
    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    with tempfile.TemporaryDirectory(prefix="agentlab-lesson-decay-") as tmp:
        store = Store(Path(tmp) / "agentlab.db")
        memory = Memory(store)
        try:
            old_sig = memory.record_failure("old", "calculate", "verification", "old error")
            memory.record_recovery("old", "calculate", old_sig, "Old proven fix")
            fresh_sig = memory.record_failure("fresh", "calculate", "verification", "fresh error")
            memory.record_recovery("fresh", "calculate", fresh_sig, "Fresh moderate fix")
            old_row = store._conn.execute(
                "SELECT id FROM reflections WHERE resolution='Old proven fix'").fetchone()
            fresh_row = store._conn.execute(
                "SELECT id FROM reflections WHERE resolution='Fresh moderate fix'").fetchone()
            old_key = f"r:{old_row['id']}"
            fresh_key = f"r:{fresh_row['id']}"
            for _ in range(10):
                store.record_lesson_outcomes([old_key], "calculate", True)
            for _ in range(3):
                store.record_lesson_outcomes([fresh_key], "calculate", True)
                store.record_lesson_outcomes([fresh_key], "calculate", False)
            old_stamp = (now - timedelta(days=60)).isoformat(timespec="seconds")
            fresh_stamp = (now - timedelta(days=1)).isoformat(timespec="seconds")
            store._conn.execute(
                "UPDATE lesson_stats SET last_used=? WHERE lesson_key=?", (old_stamp, old_key))
            store._conn.execute(
                "UPDATE reflections SET created_at=? WHERE id=?",
                (old_stamp, old_row["id"]))
            store._conn.execute(
                "UPDATE lesson_stats SET last_used=? WHERE lesson_key=?", (fresh_stamp, fresh_key))
            store._conn.execute(
                "UPDATE reflections SET created_at=? WHERE id=?",
                (fresh_stamp, fresh_row["id"]))
            store._conn.commit()
            no_decay = [key for key, _ in store.lessons_with_keys(
                "calculate", limit=2, half_life_days=0, now=now)]
            decayed = [key for key, _ in store.lessons_with_keys(
                "calculate", limit=2, half_life_days=7, now=now)]
            return {
                "hypothesis": "With a 7-day half-life an old perfect lesson loses against a "
                              "fresh moderately successful lesson.",
                "old_key": old_key, "fresh_key": fresh_key,
                "order_without_decay": no_decay, "order_with_decay": decayed,
                "old_loses_with_decay": decayed and decayed[0] == fresh_key,
            }
        finally:
            store.close()


def main() -> int:
    result = {
        "iteration": 15,
        "lessons_transfer": run_transfer(),
        "lessons_decay": run_decay_comparison(),
    }
    out = Path("benchmarks/results/iteration15_lessons_transfer.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "transfer": result["lessons_transfer"]["summary"],
        "token_savings_pct": result["lessons_transfer"]["token_savings_pct"],
        "decay": {k: result["lessons_decay"][k] for k in (
            "order_without_decay", "order_with_decay", "old_loses_with_decay")},
    }, indent=2))
    print(f"written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
