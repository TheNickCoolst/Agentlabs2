"""Objective grading, single-agent baseline, benchmark runner and scalability tests."""
from __future__ import annotations

import json
import os
import random
import re
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .corpus import BenchmarkTask, select_tasks
from .models import ModelBackend, OfflineBackend, estimate_tokens
from .prompts import ROLE_PROMPTS
from .tools import extract_python_code, run_code_tests
from .types import Budget, ModelError, ModelRequest, Policy, Usage
from .verification import metrics_equal, parse_key_values, parse_part_answers


# ------------------------------------------------------------------ grading
def canonical_compare(got: str, expected: str) -> bool:
    """Compare a scalar answer to ground truth without seeing agent internals."""
    got_clean, exp_clean = (got or "").strip(), (expected or "").strip()
    if not got_clean:
        return False
    if "=" in exp_clean and parse_key_values(exp_clean) is not None:
        ok, _ = metrics_equal(got_clean, exp_clean)
        return ok
    if exp_clean.lower() in ("true", "false"):
        return got_clean.lower() == exp_clean.lower()
    try:
        return abs(float(got_clean) - float(exp_clean)) <= 1e-6
    except ValueError:
        return " ".join(got_clean.split()) == " ".join(exp_clean.split())


def grade_rubric(answer: str, checks: tuple[dict[str, Any], ...] | list[dict[str, Any]]) -> dict[str, Any]:
    """Grade free text against deterministic, pre-declared rubric checks."""
    text = (answer or "").strip()
    if not text:
        return {"success": False, "score": 0.0, "detail": "empty answer"}
    passed = 0
    failed: list[str] = []
    for index, check in enumerate(checks):
        name = str(check.get("name", f"check{index + 1}"))
        kind = str(check.get("type", ""))
        flags = 0 if check.get("ignore_case") is False else re.I
        ok = False
        if kind == "fullmatch":
            ok = re.fullmatch(str(check.get("pattern", "")), text, flags=flags) is not None
        elif kind == "regex":
            ok = re.search(str(check.get("pattern", "")), text, flags=flags | re.M) is not None
        elif kind == "contains":
            ok = re.search(str(check.get("pattern", "")), text, flags=flags) is not None
        elif kind == "word_count":
            words = len(text.split())
            low = int(check.get("min", 1))
            high = int(check.get("max", 10**9))
            ok = low <= words <= high
        elif kind == "equals":
            ok = text.lower() == str(check.get("value", "")).strip().lower()
        if ok:
            passed += 1
        else:
            failed.append(name)
    total = len(checks)
    score = passed / total if total else 0.0
    detail = f"rubric {passed}/{total}" + (f"; failed: {','.join(failed)}" if failed else "")
    return {"success": total > 0 and passed == total, "score": round(score, 4), "detail": detail}


def grade_task(task: BenchmarkTask, answer: str, status: str, error: str = "") -> dict[str, Any]:
    """Deterministic benchmark grading, independent of AgentLab's internal verifiers."""
    if status != "completed":
        return {"success": False, "score": 0.0, "detail": (error or f"status={status}")[:300]}
    if task.grading == "rubric":
        return grade_rubric(answer, task.rubric)
    if task.grading == "code":
        result = run_code_tests(extract_python_code(answer), list(task.tests))
        if not result.ok:
            return {"success": False, "score": 0.0, "detail": result.error[:300]}
        if result.total == 0:
            return {"success": True, "score": 1.0, "detail": "compiled; no checks"}
        score = result.passed / result.total
        return {"success": result.all_passed, "score": round(score, 4),
                "detail": f"code checks {result.passed}/{result.total}"}
    if task.grading == "parts":
        expected = task.expected if isinstance(task.expected, dict) else {}
        parsed = parse_part_answers(answer)
        correct = 0
        wrong: list[str] = []
        for label, exp_value in expected.items():
            got = parsed.get(label, "")
            if got and canonical_compare(got, exp_value):
                correct += 1
            else:
                wrong.append(label)
        score = correct / len(expected) if expected else 0.0
        return {"success": correct == len(expected), "score": round(score, 4),
                "detail": f"parts {correct}/{len(expected)}" + (f"; wrong: {','.join(wrong)}" if wrong else "")}
    ok = canonical_compare(answer, str(task.expected))
    return {"success": ok, "score": 1.0 if ok else 0.0, "detail": "scalar matched" if ok else "scalar mismatch"}


# ------------------------------------------------------------ single baseline
class SingleAgentRunner:
    """Conventional single-pass baseline: one prompt, one model call, no planner or tools."""

    def __init__(self, backend: ModelBackend | None = None, *, prompt_cost_per_1k: float = 0.0,
                 completion_cost_per_1k: float = 0.0):
        self.backend = backend or OfflineBackend()
        self.prompt_cost_per_1k = max(0.0, float(prompt_cost_per_1k))
        self.completion_cost_per_1k = max(0.0, float(completion_cost_per_1k))

    def _cost(self, prompt_tokens: int, completion_tokens: int) -> float:
        return (prompt_tokens * self.prompt_cost_per_1k
                + completion_tokens * self.completion_cost_per_1k) / 1000.0

    def run(self, goal: str) -> dict[str, Any]:
        system_prompt = ROLE_PROMPTS["Single Agent"]
        user_prompt = f"Task:\n{goal}"
        request = ModelRequest(
            role="Single Agent", kind="single", instruction=goal, system_prompt=system_prompt,
            user_prompt=user_prompt, goal=goal, inputs={}, prompt_variant="base", seed=0,
            temperature=0.0, max_output_tokens=1024, requires_general=False,
        )
        started = time.perf_counter()
        cpu_started = time.process_time()
        try:
            response = self.backend.complete(request)
        except ModelError as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            prompt_tokens = estimate_tokens(system_prompt + user_prompt)
            usage = Usage(prompt_tokens=prompt_tokens,
                          cost_usd=self._cost(prompt_tokens, 0),
                          model_calls=1, agents=1, latency_ms=elapsed_ms)
            return {
                "status": "failed", "answer": "", "error": str(exc), "usage": usage.to_dict(),
                "wall_ms": elapsed_ms,
                "cpu_ms": (time.process_time() - cpu_started) * 1000,
                "prompt_chars": len(system_prompt) + 1 + len(user_prompt),
                "completion_chars": 0,
            }
        elapsed_ms = (time.perf_counter() - started) * 1000
        computed_cost = self._cost(int(response.prompt_tokens), int(response.completion_tokens))
        usage = Usage(
            prompt_tokens=response.prompt_tokens, completion_tokens=response.completion_tokens,
            cost_usd=max(float(response.cost_usd or 0.0), computed_cost),
            model_calls=1, tool_calls=0, agents=1,
            latency_ms=response.latency_ms if response.latency_ms > 0 else elapsed_ms,
        )
        return {
            "status": "completed" if response.text.strip() else "failed",
            "answer": response.text.strip(), "error": "" if response.text.strip() else "empty answer",
            "usage": usage.to_dict(),
            "wall_ms": elapsed_ms,
            "cpu_ms": (time.process_time() - cpu_started) * 1000,
            "prompt_chars": int(getattr(response, "prompt_chars", 0)
                                or len(system_prompt) + 1 + len(user_prompt)),
            "completion_chars": int(getattr(response, "completion_chars", 0)
                                    or len(response.text or "")),
        }


# ------------------------------------------------------------- system runner
@dataclass
class SystemSpec:
    name: str
    kind: str  # "single" | "agentlab"
    policy: Policy | None
    parallel: int = 4
    description: str = ""
    online: bool = False
    planner: str = "auto"
    max_attempts: int = 3


def evaluate_system(system: SystemSpec, tasks: list[BenchmarkTask], *, seed: int,
                    repeats: int, env: dict[str, str] | None = None,
                    task_timeout_s: float | None = None,
                    total_timeout_s: float | None = None,
                    prompt_cost_per_1k: float = 0.0,
                    completion_cost_per_1k: float = 0.0) -> list[dict[str, Any]]:
    """Run every task `repeats` times, with a fresh home directory per repeat.

    A task timeout or total timeout records the unfinished task as `timeout`
    instead of waiting for a hung backend.
    """
    from .app import AgentLab, build_online_backend

    run_env = dict(os.environ if env is None else env)
    records: list[dict[str, Any]] = []
    for repeat in range(repeats):
        if system.kind == "single":
            runner = SingleAgentRunner(
                build_online_backend(run_env) if system.online else None,
                prompt_cost_per_1k=prompt_cost_per_1k,
                completion_cost_per_1k=completion_cost_per_1k)
            app = None
            tmp_ctx = None
        else:
            tmp_ctx = tempfile.TemporaryDirectory(prefix=f"agentlab-bench-{system.name}-")
            paid_online = (system.online
                           and (prompt_cost_per_1k > 0 or completion_cost_per_1k > 0))
            budget = Budget(
                max_parallel=system.parallel, max_tokens=30000,
                max_seconds=300.0 if system.online else 120.0,
                max_cost_usd=100.0 if paid_online else 0.0,
                max_attempts=system.max_attempts,
            )
            app = AgentLab(
                tmp_ctx.name, offline_only=not system.online,
                include_offline=not system.online, env=run_env, seed=seed + repeat,
                policy_override=system.policy, budget_default=budget, planner=system.planner,
            )
            runner = None
        try:
            total_started = time.perf_counter()
            for task in tasks:
                wall_started = time.perf_counter()
                cpu_started = time.process_time()
                plan_repairs: list[dict[str, Any]] = []

                def _run_one(task_obj: BenchmarkTask = task) -> tuple[dict[str, Any], list[dict[str, Any]]]:
                    repairs: list[dict[str, Any]] = []
                    try:
                        if system.kind == "single":
                            raw_result = runner.run(task_obj.goal)  # type: ignore[union-attr]
                        else:
                            task_row = app.run(task_obj.goal)  # type: ignore[union-attr]
                            repairs = [
                                event["data"] for event in
                                app.store.list_events(task_row["id"], limit=10000)  # type: ignore[union-attr]
                                if event["type"] == "plan_repaired"
                            ]
                            attempts = app.store.list_attempts(task_row["id"])  # type: ignore[union-attr]
                            raw_result = {
                                "status": task_row["status"],
                                "answer": task_row.get("answer") or "",
                                "error": task_row.get("error") or "",
                                "usage": task_row["usage"],
                                "prompt_chars": sum(int(a.get("prompt_chars", 0)) for a in attempts),
                                "completion_chars": sum(int(a.get("completion_chars", 0))
                                                        for a in attempts),
                            }
                    except Exception as exc:  # benchmark must record failures, not hide them
                        raw_result = {
                            "status": "failed", "answer": "",
                            "error": f"runner error: {type(exc).__name__}: {exc}",
                            "usage": Usage().to_dict(),
                        }
                    return raw_result, repairs

                remaining_total = None
                if total_timeout_s is not None:
                    remaining_total = total_timeout_s - (time.perf_counter() - total_started)
                if remaining_total is not None and remaining_total <= 0:
                    raw = {"status": "timeout", "answer": "",
                           "error": f"total benchmark timeout after {total_timeout_s:.3f}s",
                           "usage": Usage().to_dict()}
                else:
                    limit = task_timeout_s
                    if remaining_total is not None:
                        limit = remaining_total if limit is None else min(limit, remaining_total)
                    if limit is None:
                        raw, plan_repairs = _run_one()
                    else:
                        outcome: dict[str, Any] = {}
                        worker = threading.Thread(
                            target=lambda: outcome.update({"value": _run_one()}), daemon=True)
                        worker.start()
                        worker.join(max(0.0, limit))
                        if worker.is_alive():
                            task_limited = (task_timeout_s is not None
                                            and (remaining_total is None
                                                 or task_timeout_s <= remaining_total))
                            label = "task" if task_limited else "total benchmark"
                            raw = {"status": "timeout", "answer": "",
                                   "error": f"{label} timeout after {limit:.3f}s",
                                   "usage": Usage().to_dict()}
                        elif "value" in outcome:
                            raw, plan_repairs = outcome["value"]
                        else:
                            raw = {"status": "failed", "answer": "",
                                   "error": "runner returned no result",
                                   "usage": Usage().to_dict()}
                wall_ms = (time.perf_counter() - wall_started) * 1000.0
                cpu_ms = (time.process_time() - cpu_started) * 1000.0
                grade = grade_task(task, raw["answer"], raw["status"], raw.get("error", ""))
                usage = Usage.from_dict(raw.get("usage")).to_dict()
                records.append({
                    "system": system.name, "task_id": task.id, "category": task.category,
                    "split": task.split, "repeat": repeat, "status": raw["status"],
                    "success": bool(grade["success"]), "score": float(grade["score"]),
                    "detail": grade["detail"], "tokens": usage["prompt_tokens"] + usage["completion_tokens"],
                    "prompt_tokens": usage["prompt_tokens"],
                    "completion_tokens": usage["completion_tokens"],
                    "prompt_chars": int(raw.get("prompt_chars", 0)),
                    "completion_chars": int(raw.get("completion_chars", 0)),
                    "model_calls": usage["model_calls"], "tool_calls": usage["tool_calls"],
                    "agents": usage["agents"], "cost_usd": usage["cost_usd"],
                    "backend_latency_ms": usage["latency_ms"],
                    "wall_ms": round(wall_ms, 3), "cpu_ms": round(cpu_ms, 3),
                    "plan_repairs": len(plan_repairs),
                    "plan_repair_strategies": [str(item.get("strategy", "")) for item in plan_repairs],
                    "answer_preview": raw["answer"][:240],
                    "error": (raw.get("error") or "")[:240],
                })
        finally:
            if app is not None:
                app.close()
            if tmp_ctx is not None:
                tmp_ctx.cleanup()
    return records


# ------------------------------------------------------------------ summaries
def bootstrap_ci(values: list[float], *, resamples: int = 1000, seed: int = 12345,
                 alpha: float = 0.05) -> list[float]:
    """Deterministic percentile bootstrap confidence interval for the mean."""
    if not values:
        return [0.0, 0.0]
    rng = random.Random(seed)
    n = len(values)
    means: list[float] = []
    for _ in range(resamples):
        total = 0.0
        for _ in range(n):
            total += values[rng.randrange(n)]
        means.append(total / n)
    means.sort()
    lo = int((alpha / 2.0) * (resamples - 1))
    hi = int((1.0 - alpha / 2.0) * (resamples - 1))
    return [round(means[lo], 4), round(means[hi], 4)]


def percentile(values: list[float], q: float) -> float:
    """Linear-interpolated percentile for q in [0, 1]; returns 0 for an empty list."""
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * max(0.0, min(1.0, float(q)))
    lower = int(position)
    upper = min(lower + 1, len(ordered) - 1)
    fraction = position - lower
    return ordered[lower] * (1.0 - fraction) + ordered[upper] * fraction


def summarize_records(records: list[dict[str, Any]]) -> dict[str, Any]:
    if not records:
        return {}
    n = len(records)
    successes = [r for r in records if r["success"]]
    tokens = [int(r["tokens"]) for r in records]
    wall = [float(r["wall_ms"]) for r in records]
    cpu = [float(r["cpu_ms"]) for r in records]
    groups: dict[str, list[dict[str, Any]]] = {}
    for rec in records:
        groups.setdefault(rec["task_id"], []).append(rec)
    categories: dict[str, dict[str, Any]] = {}
    for cat in sorted({r["category"] for r in records}):
        subset = [r for r in records if r["category"] == cat]
        cat_groups: dict[str, list[dict[str, Any]]] = {}
        for rec in subset:
            cat_groups.setdefault(rec["task_id"], []).append(rec)
        cat_ids = sorted(cat_groups)
        cat_success = [sum(1 for r in cat_groups[t] if r["success"]) / len(cat_groups[t])
                       for t in cat_ids]
        cat_tokens = [sum(int(r["tokens"]) for r in cat_groups[t]) / len(cat_groups[t])
                      for t in cat_ids]
        cat_quality = [sum(float(r["score"]) for r in cat_groups[t]) / len(cat_groups[t])
                       for t in cat_ids]
        categories[cat] = {
            "runs": len(subset),
            "success_rate": round(sum(1 for r in subset if r["success"]) / len(subset), 4),
            "mean_quality": round(sum(float(r["score"]) for r in subset) / len(subset), 4),
            "mean_tokens": round(sum(int(r["tokens"]) for r in subset) / len(subset), 2),
            "mean_wall_ms": round(sum(float(r["wall_ms"]) for r in subset) / len(subset), 3),
            "ci95": {
                "method": "percentile bootstrap over category tasks (cluster = task_id), 1000 resamples",
                "success_rate": bootstrap_ci(cat_success),
                "mean_tokens": bootstrap_ci(cat_tokens),
                "mean_quality": bootstrap_ci(cat_quality),
            },
        }
    task_ids = sorted(groups)
    task_success = [sum(1 for r in groups[t] if r["success"]) / len(groups[t]) for t in task_ids]
    task_tokens = [sum(int(r["tokens"]) for r in groups[t]) / len(groups[t]) for t in task_ids]
    task_quality = [sum(float(r["score"]) for r in groups[t]) / len(groups[t]) for t in task_ids]
    return {
        "runs": n,
        "tasks": len(groups),
        "ci95": {
            "method": "percentile bootstrap over tasks (cluster = task_id), 1000 resamples",
            "success_rate": bootstrap_ci(task_success),
            "mean_tokens_per_task": bootstrap_ci(task_tokens),
            "mean_quality": bootstrap_ci(task_quality),
        },
        "success_rate": round(len(successes) / n, 4),
        "mean_quality": round(sum(float(r["score"]) for r in records) / n, 4),
        "mean_tokens_per_task": round(sum(tokens) / n, 2),
        "total_tokens": sum(tokens),
        "total_prompt_tokens": sum(int(r.get("prompt_tokens", 0)) for r in records),
        "total_completion_tokens": sum(int(r.get("completion_tokens", 0)) for r in records),
        "mean_prompt_tokens_per_task": round(
            sum(int(r.get("prompt_tokens", 0)) for r in records) / n, 2),
        "mean_completion_tokens_per_task": round(
            sum(int(r.get("completion_tokens", 0)) for r in records) / n, 2),
        "median_tokens_per_task": round(statistics.median(tokens), 2),
        "tokens_per_success": round(sum(tokens) / len(successes), 2) if successes else None,
        "mean_wall_ms": round(sum(wall) / n, 3),
        "median_wall_ms": round(statistics.median(wall), 3),
        "p50_wall_ms": round(percentile(wall, 0.50), 3),
        "p90_wall_ms": round(percentile(wall, 0.90), 3),
        "p95_wall_ms": round(percentile(wall, 0.95), 3),
        "mean_backend_latency_ms": round(
            sum(float(r.get("backend_latency_ms", 0.0)) for r in records) / n, 3),
        "total_backend_latency_ms": round(
            sum(float(r.get("backend_latency_ms", 0.0)) for r in records), 3),
        "mean_cpu_ms": round(sum(cpu) / n, 3),
        "total_cpu_ms": round(sum(cpu), 3),
        "total_plan_repairs": sum(int(r.get("plan_repairs", 0)) for r in records),
        "mean_model_calls": round(sum(int(r["model_calls"]) for r in records) / n, 3),
        "mean_tool_calls": round(sum(int(r["tool_calls"]) for r in records) / n, 3),
        "mean_agents": round(sum(int(r["agents"]) for r in records) / n, 3),
        "total_cost_usd": round(sum(float(r["cost_usd"]) for r in records), 8),
        "error_rate": round(sum(1 for r in records if r["status"] != "completed") / n, 4),
        "pass_all_repeats_rate": round(
            sum(1 for group in groups.values() if all(r["success"] for r in group)) / len(groups), 4),
        "pass_any_repeat_rate": round(
            sum(1 for group in groups.values() if any(r["success"] for r in group)) / len(groups), 4),
        "repeat_consistency": round(
            sum(1 for group in groups.values() if len({r["success"] for r in group}) == 1) / len(groups), 4),
        "categories": categories,
    }


def cost_calibration(records: list[dict[str, Any]], *,
                     prompt_cost_per_1k: float = 0.0,
                     completion_cost_per_1k: float = 0.0) -> dict[str, Any]:
    """Compare configured token prices against recorded usage costs."""
    observed = sum(float(r.get("cost_usd", 0.0)) for r in records)
    estimated = sum(
        (int(r.get("prompt_tokens", 0)) * float(prompt_cost_per_1k)
         + int(r.get("completion_tokens", 0)) * float(completion_cost_per_1k)) / 1000.0
        for r in records
    )
    deviation = observed - estimated
    relative = (deviation / estimated) if estimated else 0.0
    return {
        "records": len(records),
        "observed_cost_usd": round(observed, 8),
        "estimated_cost_usd": round(estimated, 8),
        "deviation_usd": round(deviation, 8),
        "relative_deviation": round(relative, 6),
    }


def intervals_overlap(first: list[float], second: list[float]) -> bool:
    """Return True when two closed [low, high] intervals share at least one point."""
    if len(first) != 2 or len(second) != 2:
        return False
    return min(float(first[1]), float(second[1])) >= max(float(first[0]), float(second[0]))


def permutation_test(first: list[float], second: list[float], *, resamples: int = 1000,
                     seed: int = 12345, alpha: float = 0.05) -> dict[str, Any]:
    """Deterministic paired sign-flip permutation test on task-level values."""
    if len(first) != len(second) or not first:
        return {"ok": False, "p_value": 1.0, "observed_diff": 0.0, "resamples": resamples,
                "seed": seed, "alpha": alpha, "significant": False,
                "reason": "paired samples must have the same non-zero length"}
    diffs = [float(a) - float(b) for a, b in zip(first, second)]
    observed = sum(diffs) / len(diffs)
    rng = random.Random(seed)
    extreme = 0
    for _ in range(resamples):
        flipped = 0.0
        for value in diffs:
            flipped += value if rng.random() < 0.5 else -value
        if abs(flipped / len(diffs)) >= abs(observed) - 1e-12:
            extreme += 1
    p_value = (extreme + 1) / (resamples + 1)
    return {"ok": True, "observed_diff": round(observed, 6),
            "p_value": round(p_value, 6), "resamples": resamples, "seed": seed,
            "alpha": alpha, "significant": p_value < alpha}


def permutation_tests(records: list[dict[str, Any]], *, metric: str = "score",
                      resamples: int = 1000, seed: int = 12345,
                      alpha: float = 0.05) -> dict[str, Any]:
    """Pairwise permutation tests across systems with a multiple-testing note."""
    systems = sorted({str(r["system"]) for r in records})
    per_system: dict[str, dict[str, float]] = {}
    for name in systems:
        groups: dict[str, list[float]] = {}
        for record in records:
            if str(record.get("system")) != name:
                continue
            value = record.get(metric)
            if value is None:
                value = record.get("success", 0.0)
            groups.setdefault(str(record.get("task_id", "")), []).append(float(value))
        per_system[name] = {task_id: sum(values) / len(values)
                            for task_id, values in groups.items()}
    pairs: list[dict[str, Any]] = []
    for index, first in enumerate(systems):
        for second in systems[index + 1:]:
            common = sorted(set(per_system[first]) & set(per_system[second]))
            result = permutation_test(
                [per_system[first][task_id] for task_id in common],
                [per_system[second][task_id] for task_id in common],
                resamples=resamples, seed=seed, alpha=alpha)
            result.update({"first": first, "second": second, "tasks": len(common)})
            pairs.append(result)
    tests = len(pairs)
    corrected_alpha = alpha / tests if tests else alpha
    for pair in pairs:
        pair["significant_bonferroni"] = bool(
            pair.get("ok") and float(pair.get("p_value", 1.0)) < corrected_alpha)
    return {
        "metric": metric, "seed": seed, "resamples": resamples, "alpha": alpha,
        "pairs": pairs, "tests": tests, "corrected_alpha": round(corrected_alpha, 6),
        "multiple_testing_note": (
            f"{tests} pairwise test(s); Bonferroni-adjusted alpha = {corrected_alpha:.6f}. "
            "Reported p-values are unadjusted; do not treat single p-values as conclusive."),
    }


def write_records_jsonl(records: list[dict[str, Any]], path: str | Path) -> int:
    """Write one compact JSON object per record and return the line count."""
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(record, ensure_ascii=False, sort_keys=True) for record in records]
    dest.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    return len(lines)


# --------------------------------------------------------------- scalability
def _synthetic_task(parts: int) -> BenchmarkTask:
    from .corpus import _multi
    part_texts = [f"Calculate: {i} * 3 + {i % 5 + 1}." for i in range(1, parts + 1)]
    expected = [str(i * 3 + (i % 5 + 1)) for i in range(1, parts + 1)]
    task = _multi(f"SCALE-{parts}", "scale", part_texts, expected)
    return task


def run_scalability(parts: tuple[int, ...] = (2, 4, 8, 16, 32),
                    parallel: tuple[int, ...] = (1, 4, 8), repeats: int = 2,
                    seed: int = 20261218) -> dict[str, Any]:
    from .app import AgentLab

    records: list[dict[str, Any]] = []
    for width in parallel:
        for count in parts:
            task = _synthetic_task(count)
            for repeat in range(repeats):
                with tempfile.TemporaryDirectory(prefix="agentlab-scale-") as tmp:
                    budget = Budget(max_parallel=width, max_tokens=200000, max_agents=128,
                                    max_seconds=120.0)
                    app = AgentLab(tmp, offline_only=True, seed=seed + repeat,
                                   policy_override=Policy(explore={}), budget_default=budget)
                    wall_started = time.perf_counter()
                    cpu_started = time.process_time()
                    try:
                        row = app.run(task.goal)
                        raw = {"status": row["status"], "answer": row.get("answer") or "",
                               "error": row.get("error") or "", "usage": row["usage"]}
                    except Exception as exc:
                        raw = {"status": "failed", "answer": "", "error": str(exc),
                               "usage": Usage().to_dict()}
                    wall_ms = (time.perf_counter() - wall_started) * 1000
                    cpu_ms = (time.process_time() - cpu_started) * 1000
                    app.close()
                grade = grade_task(task, raw["answer"], raw["status"], raw.get("error", ""))
                usage = Usage.from_dict(raw.get("usage")).to_dict()
                records.append({
                    "parallel": width, "parts": count, "repeat": repeat,
                    "status": raw["status"], "success": bool(grade["success"]),
                    "score": float(grade["score"]), "tokens": usage["prompt_tokens"] + usage["completion_tokens"],
                    "model_calls": usage["model_calls"], "agents": usage["agents"],
                    "wall_ms": round(wall_ms, 3), "cpu_ms": round(cpu_ms, 3),
                    "error": (raw.get("error") or "")[:200],
                })
    summary: dict[str, dict[str, Any]] = {}
    for width in parallel:
        rows = [r for r in records if r["parallel"] == width]
        summary[str(width)] = {
            "runs": len(rows),
            "success_rate": round(sum(1 for r in rows if r["success"]) / len(rows), 4),
            "mean_wall_ms": round(sum(r["wall_ms"] for r in rows) / len(rows), 3),
            "mean_cpu_ms": round(sum(r["cpu_ms"] for r in rows) / len(rows), 3),
            "mean_tokens": round(sum(r["tokens"] for r in rows) / len(rows), 2),
            "by_parts": {
                str(count): {
                    "mean_wall_ms": round(sum(r["wall_ms"] for r in rows if r["parts"] == count)
                                          / max(1, sum(1 for r in rows if r["parts"] == count)), 3),
                    "mean_tokens": round(sum(r["tokens"] for r in rows if r["parts"] == count)
                                         / max(1, sum(1 for r in rows if r["parts"] == count)), 2),
                    "success_rate": round(sum(1 for r in rows if r["parts"] == count and r["success"])
                                          / max(1, sum(1 for r in rows if r["parts"] == count)), 4),
                } for count in parts
            },
        }
    return {"records": records, "summary": summary}


# ------------------------------------------------------ verifier resources
VERIFIER_SAMPLES: dict[str, tuple[str, str]] = {
    "calculate": ("What is 17 * 6 + 45 / 9?", "107"),
    "text_stats": ('Analyze the text: "Agents plan, verify, and learn."',
                   "word_count=5; sentence_count=1; longest_word=Agents"),
    "text_transform": ('Transform the text: "Hello World" Operation: lower.', "hello world"),
    "dataset": ("Data: 4, 9, 7, 10. Compute: total, mean, range.",
                "total=30; mean=7.5; range=6"),
    "logic": ("Logic: Next number in the sequence: 2, 4, 6, 8", "10"),
    "units": ("Convert: 2.5 km to m.", "2500 m"),
    "datetime": ("Date: Weekday of 2026-01-01.", "Thursday"),
    "percent": ("Discount: price 80 with discount 10%.", "72"),
    "statistics": ("Stats: 1, 2, 3, 4. Compute: variance, stddev, p50, p90.",
                   "variance=1.25; stddev=1.118034; p50=2.5; p90=3.7"),
    "csv": ("CSV: name,score\nAnn,10\nBob,20\nCid,30\nCompute: rows, columns, sum(score), count(score>15).",
            "rows=3; columns=2; sum_score=60; count_score_gt_15=2"),
    "regex": ('Regex: Count "\\d+" in "Order 12 and 345".', "2"),
    "hash": ('Hash: SHA-256 of "abc".',
             "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"),
    "sort": ("Sort: 3, -1, 2, 2. Compute: sorted, median.",
             "sorted=-1, 2, 2, 3; median=2"),
    "code": ("Write a Python function `def inc(x):` that adds one.\nChecks:\n- inc(1) == 2\n",
             "def inc(x):\n    return x + 1"),
}

_VERIFIER_PROFILE_CHILD = '''\
import json, resource, sys, time
from agentlab.planner import plan_structured
from agentlab.verification import verify_subtask
goal, answer, repeats = sys.argv[1], sys.argv[2], int(sys.argv[3])
sub = plan_structured(goal).subtasks[0]
started = time.process_time()
passed = True
for _ in range(repeats):
    passed = passed and verify_subtask(sub, answer).passed
cpu_ms = (time.process_time() - started) * 1000.0
peak_rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
if sys.platform == "darwin":
    peak_rss = peak_rss / 1024.0
print(json.dumps({"kind": sub.kind, "ok": passed, "cpu_ms": round(cpu_ms, 3),
                  "cpu_ms_per_call": round(cpu_ms / repeats, 3),
                  "peak_rss_kb": round(float(peak_rss), 3)}))
'''


def profile_verifiers(repeats: int = 2) -> dict[str, Any]:
    """Measure CPU time and peak RSS per deterministic verifier in a fresh child process."""
    if repeats < 1:
        raise ValueError("repeats must be at least 1")
    repo_root = Path(__file__).resolve().parent.parent
    env = dict(os.environ)
    python_path = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(repo_root) + (os.pathsep + python_path if python_path else "")
    verifiers: dict[str, Any] = {}
    for expected_kind, (goal, answer) in VERIFIER_SAMPLES.items():
        proc = subprocess.run(
            [sys.executable, "-c", _VERIFIER_PROFILE_CHILD, goal, answer, str(repeats)],
            capture_output=True, text=True, timeout=60, cwd=repo_root, env=env)
        if proc.returncode != 0:
            raise RuntimeError(f"verifier profile failed for {expected_kind}: "
                               f"{proc.stderr.strip()[:200]}")
        try:
            measured = json.loads(proc.stdout.strip().splitlines()[-1])
        except (json.JSONDecodeError, IndexError) as exc:
            raise RuntimeError(f"verifier profile returned invalid data for {expected_kind}") from exc
        if measured.get("kind") != expected_kind:
            raise RuntimeError(f"verifier profile planned {measured.get('kind')!r} "
                               f"instead of {expected_kind!r}")
        measured["calls"] = repeats
        verifiers[expected_kind] = measured
    return {
        "method": ("isolated child process per verifier kind: time.process_time for CPU, "
                   "resource.getrusage(RUSAGE_SELF).ru_maxrss for peak RSS"),
        "repeats": repeats,
        "verifiers": verifiers,
    }


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def validate_benchmark_result(data: Any) -> list[str]:
    """Validate the offline benchmark JSON structure and return schema errors."""
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["root must be an object"]
    required_top = {
        "meta": dict, "evolution": dict, "summaries": dict,
        "permutation_tests": dict, "scalability": (dict, type(None)),
        "records": list, "verifier_profile": dict,
    }
    for key, expected_type in required_top.items():
        if key not in data:
            errors.append(f"missing top-level key: {key}")
        elif not isinstance(data[key], expected_type):
            errors.append(f"top-level key {key} has invalid type")
    meta = data.get("meta") if isinstance(data.get("meta"), dict) else {}
    for key, expected_type in {
        "benchmark": str, "backend": str, "split": str, "task_count": int,
        "repeats": int, "seed": int, "systems": list, "limitations": list,
    }.items():
        if key not in meta:
            errors.append(f"meta missing key: {key}")
        elif expected_type is int:
            if not _is_int(meta[key]):
                errors.append(f"meta.{key} must be an integer")
        elif not isinstance(meta[key], expected_type):
            errors.append(f"meta.{key} has invalid type")
    evolution = data.get("evolution") if isinstance(data.get("evolution"), dict) else {}
    if "active_policy" not in evolution or not isinstance(evolution.get("active_policy"), dict):
        errors.append("evolution.active_policy must be an object")
    summaries = data.get("summaries") if isinstance(data.get("summaries"), dict) else {}
    if not summaries:
        errors.append("summaries must not be empty")
    for name, summary in summaries.items():
        if not isinstance(summary, dict):
            errors.append(f"summary {name} must be an object")
            continue
        for key in ("runs", "success_rate", "mean_quality", "mean_tokens_per_task"):
            if key not in summary:
                errors.append(f"summary {name} missing key: {key}")
            elif key == "runs" and not _is_int(summary[key]):
                errors.append(f"summary {name}.runs must be an integer")
            elif key != "runs" and not _is_number(summary[key]):
                errors.append(f"summary {name}.{key} must be a number")
        if not isinstance(summary.get("ci95"), dict):
            errors.append(f"summary {name}.ci95 must be an object")
    perms = data.get("permutation_tests") if isinstance(data.get("permutation_tests"), dict) else {}
    if not _is_int(perms.get("tests")):
        errors.append("permutation_tests.tests must be an integer")
    if not isinstance(perms.get("pairs"), list):
        errors.append("permutation_tests.pairs must be a list")
    if not _is_number(perms.get("corrected_alpha")):
        errors.append("permutation_tests.corrected_alpha must be a number")
    records = data.get("records") if isinstance(data.get("records"), list) else []
    if isinstance(data.get("records"), list) and not records:
        errors.append("records must not be empty")
    record_types = {
        "system": str, "task_id": str, "category": str, "split": str, "repeat": int,
        "status": str, "success": bool, "score": float, "detail": str, "tokens": int,
        "prompt_tokens": int, "completion_tokens": int, "prompt_chars": int,
        "completion_chars": int, "model_calls": int, "tool_calls": int, "agents": int,
        "cost_usd": (int, float), "backend_latency_ms": (int, float),
        "wall_ms": (int, float), "cpu_ms": (int, float), "plan_repairs": int,
        "plan_repair_strategies": list, "answer_preview": str, "error": str,
    }
    for index, record in enumerate(records):
        if not isinstance(record, dict):
            errors.append(f"records[{index}] must be an object")
            continue
        for key, expected_type in record_types.items():
            if key not in record:
                errors.append(f"records[{index}] missing key: {key}")
                continue
            value = record[key]
            if expected_type is int and not _is_int(value):
                errors.append(f"records[{index}].{key} must be an integer")
            elif expected_type is float and not _is_number(value):
                errors.append(f"records[{index}].{key} must be a number")
            elif expected_type is bool and not isinstance(value, bool):
                errors.append(f"records[{index}].{key} must be a boolean")
            elif expected_type not in (int, float, bool) and not isinstance(value, expected_type):
                errors.append(f"records[{index}].{key} has invalid type")
    scalability = data.get("scalability")
    if scalability is not None:
        if not isinstance(scalability, dict):
            errors.append("scalability must be an object or null")
        else:
            if not isinstance(scalability.get("records"), list):
                errors.append("scalability.records must be a list")
            if not isinstance(scalability.get("summary"), dict):
                errors.append("scalability.summary must be an object")
    profile = data.get("verifier_profile") if isinstance(data.get("verifier_profile"), dict) else {}
    if not isinstance(profile.get("method"), str):
        errors.append("verifier_profile.method must be a string")
    if not _is_int(profile.get("repeats")):
        errors.append("verifier_profile.repeats must be an integer")
    profile_verifiers_map = profile.get("verifiers")
    if not isinstance(profile_verifiers_map, dict):
        errors.append("verifier_profile.verifiers must be an object")
    else:
        if set(profile_verifiers_map) != set(VERIFIER_SAMPLES):
            errors.append("verifier_profile.verifiers must cover all verifier kinds")
        for kind, entry in profile_verifiers_map.items():
            if not isinstance(entry, dict):
                errors.append(f"verifier_profile.verifiers.{kind} must be an object")
                continue
            for key in ("cpu_ms", "cpu_ms_per_call", "peak_rss_kb"):
                if not _is_number(entry.get(key)):
                    errors.append(f"verifier_profile.verifiers.{kind}.{key} must be a number")
            if not _is_int(entry.get("calls")):
                errors.append(f"verifier_profile.verifiers.{kind}.calls must be an integer")
            if not isinstance(entry.get("ok"), bool):
                errors.append(f"verifier_profile.verifiers.{kind}.ok must be a boolean")
    return errors


# --------------------------------------------------------------- full suite
def default_systems(evolved_policy: Policy) -> list[SystemSpec]:
    return [
        SystemSpec("single", "single", None, 1,
                   "Single-pass baseline: one model call, no planner, no verification, no retry."),
        SystemSpec("agentlab_v0", "agentlab", Policy(), 4,
                   "AgentLab with initial policy: code exploration k=2, parallel width 4."),
        SystemSpec("agentlab", "agentlab", evolved_policy, 4,
                   "AgentLab with the policy adopted by isolated evolution."),
        SystemSpec("agentlab_serial", "agentlab", evolved_policy, 1,
                   "Ablation: same evolved policy, but max_parallel=1."),
    ]


def run_full_benchmark(*, repeats: int = 3, seed: int = 20261218, split: str = "test",
                       include_scalability: bool = True, out_path: str | Path | None = None,
                       md_path: str | Path | None = None,
                       evolution_candidates: int | None = None,
                       only: list[str] | None = None,
                       task_timeout_s: float | None = None,
                       total_timeout_s: float | None = None,
                       jsonl_path: str | Path | None = None) -> dict[str, Any]:
    from .evolve import run_evolution

    tasks = select_tasks(split, only)
    with tempfile.TemporaryDirectory(prefix="agentlab-evolution-home-") as evo_home:
        evolution = run_evolution(Path(evo_home), seed=seed, split="dev",
                                  max_candidates=evolution_candidates)
    evolved_policy = Policy.from_dict(evolution["active_policy"])
    systems = default_systems(evolved_policy)
    all_records: list[dict[str, Any]] = []
    summaries: dict[str, Any] = {}
    for system in systems:
        records = evaluate_system(system, tasks, seed=seed, repeats=repeats,
                                  task_timeout_s=task_timeout_s,
                                  total_timeout_s=total_timeout_s)
        all_records.extend(records)
        summaries[system.name] = summarize_records(records)
    scalability = None
    if include_scalability:
        scalability = run_scalability(seed=seed)
    result: dict[str, Any] = {
        "meta": {
            "benchmark": "AgentLab reproducible test-split benchmark",
            "backend": "offline-v1 deterministic reference model (free, local, no network)",
            "split": split, "task_count": len(tasks), "repeats": repeats, "seed": seed,
            "only": list(only) if only else None,
            "task_timeout_s": task_timeout_s, "total_timeout_s": total_timeout_s,
            "systems": [{"name": s.name, "kind": s.kind, "parallel": s.parallel,
                         "policy": s.policy.to_dict() if s.policy else None,
                         "description": s.description} for s in systems],
            "tokens": "estimated from prompt/completion text length for the offline backend",
            "limitations": [
                "Offline backend solves documented structured operations and code recipes.",
                "Results validate orchestration mechanics, not frontier-LLM quality.",
                "Wall-clock values are machine-dependent; tokens and call counts are deterministic.",
            ],
        },
        "evolution": evolution,
        "summaries": summaries,
        "permutation_tests": permutation_tests(all_records, seed=seed),
        "scalability": scalability,
        "records": all_records,
        "verifier_profile": profile_verifiers(),
    }
    if md_path:
        from .reporting import render_benchmark_markdown
        Path(md_path).write_text(render_benchmark_markdown(result), encoding="utf-8")
        result["meta"]["markdown_report"] = str(md_path)
    if jsonl_path:
        write_records_jsonl(all_records, jsonl_path)
        result["meta"]["jsonl_report"] = str(jsonl_path)
    if out_path:
        path = Path(out_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        result["meta"]["json_report"] = str(path)
    return result


def aggregate_seed_summaries(per_seed: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate per-seed summaries into mean, sample std, min/max and a normal 95% CI."""
    systems: list[str] = []
    for entry in per_seed:
        for name in entry.get("summaries", {}):
            if name not in systems:
                systems.append(name)
    metrics = ("success_rate", "mean_quality", "mean_tokens_per_task")
    out: dict[str, Any] = {"seeds": len(per_seed), "systems": {}}
    for name in systems:
        rows = [entry["summaries"][name] for entry in per_seed
                if name in entry.get("summaries", {})]
        system_result: dict[str, Any] = {
            "seed_count": len(rows),
            "runs": int(sum(int(row.get("runs", 0)) for row in rows)),
            "metrics": {},
        }
        for metric in metrics:
            values = [float(row.get(metric, 0.0)) for row in rows]
            if not values:
                continue
            mean = statistics.mean(values)
            std = statistics.stdev(values) if len(values) > 1 else 0.0
            margin = 1.96 * std / (len(values) ** 0.5) if len(values) > 1 else 0.0
            system_result["metrics"][metric] = {
                "mean": round(mean, 4),
                "std": round(std, 4),
                "min": round(min(values), 4),
                "max": round(max(values), 4),
                "ci95": [round(mean - margin, 4), round(mean + margin, 4)],
            }
        out["systems"][name] = system_result
    return out


def render_multiseed_markdown(result: dict[str, Any]) -> str:
    meta = result.get("meta", {})
    lines = [
        "# AgentLab Multi-Seed-Benchmark",
        "",
        f"- **Seeds:** {', '.join(str(s) for s in meta.get('seeds', []))}",
        f"- **Wiederholungen je Seed:** {meta.get('repeats', 1)}",
        f"- **Läufe gesamt:** {meta.get('total_runs', 0)}",
        f"- **Split:** {meta.get('split', 'test')}",
        f"- **Systeme:** {', '.join(s.get('name', '') for s in meta.get('systems', []))}",
        "",
        "## Varianz über Seeds",
        "",
        "| System | Metrik | Mittel | Std | Min | Max | 95-%-CI (normal) |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for name, data in (result.get("variance", {}).get("systems", {})).items():
        for metric, cell in data.get("metrics", {}).items():
            lo, hi = cell["ci95"]
            lines.append(
                f"| `{name}` | {metric} | {cell['mean']:.4f} | {cell['std']:.4f} | "
                f"{cell['min']:.4f} | {cell['max']:.4f} | {lo:.4f} – {hi:.4f} |")
    lines.extend(["", "## Seeds", "", "| Seed | Aktive Policy | Aufgaben | Läufe |",
                  "|---:|---|---:|---:|"])
    for entry in result.get("per_seed", []):
        lines.append(f"| {entry.get('seed')} | `{entry.get('evolution_active_policy')}` | "
                     f"{entry.get('task_count', '')} | {entry.get('runs', '')} |")
    lines.append("")
    return "\n".join(lines)


def run_multi_seed_benchmark(*, seeds: list[int], repeats: int = 1, split: str = "test",
                             evolution_candidates: int | None = None,
                             out_path: str | Path | None = None,
                             md_path: str | Path | None = None,
                             only: list[str] | None = None,
                             task_timeout_s: float | None = None,
                             total_timeout_s: float | None = None) -> dict[str, Any]:
    """Run the full benchmark across several seeds and aggregate variance."""
    if not seeds:
        raise ValueError("seeds must not be empty")
    per_seed: list[dict[str, Any]] = []
    systems_meta: list[dict[str, Any]] = []
    for seed in seeds:
        result = run_full_benchmark(
            repeats=repeats, seed=int(seed), split=split, include_scalability=False,
            out_path=None, md_path=None, evolution_candidates=evolution_candidates,
            only=only, task_timeout_s=task_timeout_s, total_timeout_s=total_timeout_s,
        )
        if not systems_meta:
            systems_meta = list(result["meta"].get("systems", []))
        per_seed.append({
            "seed": int(seed),
            "task_count": result["meta"]["task_count"],
            "runs": int(sum(int(item.get("runs", 0))
                            for item in result["summaries"].values())),
            "evolution_active_policy": result["evolution"]["active_policy"],
            "summaries": result["summaries"],
        })
    variance = aggregate_seed_summaries(per_seed)
    first_meta = {
        "benchmark": "AgentLab multi-seed benchmark",
        "split": split, "repeats": repeats, "seeds": [int(s) for s in seeds],
        "task_count": per_seed[0]["task_count"],
        "total_runs": int(sum(entry["runs"] for entry in per_seed)),
        "systems": systems_meta,
        "note": ("Variance over model seeds with per-seed repeats; "
                 "normal 95% CI uses mean +/- 1.96*std/sqrt(n)."),
    }
    result = {"meta": first_meta, "per_seed": per_seed, "variance": variance}
    if md_path:
        path = Path(md_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(render_multiseed_markdown(result), encoding="utf-8")
        result["meta"]["markdown_report"] = str(path)
    if out_path:
        path = Path(out_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
        result["meta"]["json_report"] = str(path)
    return result


def compare_summaries(current: dict[str, Any], previous: dict[str, Any], *,
                      max_success_drop: float = 0.02,
                      max_token_increase: float = 0.02,
                      max_quality_drop: float = 0.02) -> dict[str, Any]:
    """Compare per-system summaries and flag meaningful regressions."""
    rows: list[dict[str, Any]] = []
    regressions: list[str] = []
    epsilon = 1e-9
    for name in sorted(set(current) & set(previous)):
        cur = current.get(name) or {}
        prev = previous.get(name) or {}
        old_success = float(prev.get("success_rate", 0.0))
        new_success = float(cur.get("success_rate", 0.0))
        old_quality = float(prev.get("mean_quality", 0.0))
        new_quality = float(cur.get("mean_quality", 0.0))
        old_tokens = float(prev.get("mean_tokens_per_task", 0.0))
        new_tokens = float(cur.get("mean_tokens_per_task", 0.0))
        success_delta = new_success - old_success
        quality_delta = new_quality - old_quality
        token_delta = ((new_tokens - old_tokens) / old_tokens) if old_tokens > 0 else 0.0
        issues: list[str] = []
        if old_success - new_success > max_success_drop + epsilon:
            issues.append(f"success rate dropped {success_delta:+.3f}")
        if old_quality - new_quality > max_quality_drop + epsilon:
            issues.append(f"quality dropped {quality_delta:+.3f}")
        if token_delta > max_token_increase + epsilon:
            issues.append(f"tokens/task rose {token_delta * 100:+.1f}%")
        rows.append({
            "system": name,
            "success_delta": round(success_delta, 4),
            "quality_delta": round(quality_delta, 4),
            "tokens_delta_pct": round(token_delta * 100, 2),
            "ok": not issues,
            "issues": issues,
        })
        if issues:
            regressions.append(f"{name}: " + ", ".join(issues))
    return {
        "ok": not regressions,
        "rows": rows,
        "regressions": regressions,
        "thresholds": {
            "max_success_drop": max_success_drop,
            "max_token_increase": max_token_increase,
            "max_quality_drop": max_quality_drop,
        },
        "systems_missing_in_current": sorted(set(previous) - set(current)),
    }
