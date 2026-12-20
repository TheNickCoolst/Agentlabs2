"""Isolated policy evolution: evaluate in fresh subprocesses, adopt only Pareto-safe wins."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

from .types import Policy

# Conservative acceptance gate. Latency is compared on paired, alternating baseline/candidate
# evaluations. Measurements showed that mean wall latency is far more stable than the median on
# this mixed ms-scale workload (the median is dominated by the fastest 18/24 non-code runs and
# swung by up to 49% between identical paired runs, while paired means stayed within 3%).
MIN_TOKEN_SAVINGS = 0.02
MAX_LATENCY_INCREASE = 0.15
MAX_QUALITY_TOKEN_GUARD = 0.25
MAX_QUALITY_LATENCY_GUARD = 0.25

CANDIDATE_LIBRARY: list[dict[str, Any]] = [
    {"name": "lean-exploration", "policy": {"explore": {}, "prompt_strategy": "ucb"}},
    {"name": "deep-code-exploration", "policy": {"explore": {"code": 3}, "prompt_strategy": "ucb"}},
    {"name": "broad-two-way", "policy": {"explore": {"code": 2, "calculate": 2}, "prompt_strategy": "ucb"}},
    {"name": "fixed-base-prompts", "policy": {"explore": {"code": 2}, "prompt_strategy": "fixed_base"}},
    {"name": "lean-fixed-base", "policy": {"explore": {}, "prompt_strategy": "fixed_base"}},
    {"name": "deep-code-four", "policy": {"explore": {"code": 4}, "prompt_strategy": "ucb"}},
]


def compact_metrics(summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "tasks": int(summary.get("tasks", 0)),
        "runs": int(summary.get("runs", 0)),
        "success_rate": float(summary.get("success_rate", 0.0)),
        "mean_quality": float(summary.get("mean_quality", 0.0)),
        "tokens_per_task": float(summary.get("mean_tokens_per_task", 0.0)),
        "median_tokens_per_task": float(summary.get("median_tokens_per_task",
                                                    summary.get("mean_tokens_per_task", 0.0))),
        "mean_wall_ms": float(summary.get("mean_wall_ms", 0.0)),
        "median_wall_ms": float(summary.get("median_wall_ms", summary.get("mean_wall_ms", 0.0))),
        "error_rate": float(summary.get("error_rate", 1.0)),
    }


def run_isolated_eval(policy: Policy, *, split: str = "dev", seed: int = 0, repeats: int = 1,
                      timeout_s: float = 240.0, baseline_policy: Policy | None = None) -> dict[str, Any]:
    """Run one policy in a fresh Python process with sanitized env and a temporary workspace.

    With ``baseline_policy`` the worker evaluates both policies in alternating blocks inside the
    same process so latency comparisons are paired and less sensitive to machine drift.
    """
    project_root = Path(__file__).resolve().parent.parent
    worker = Path(__file__).resolve().parent / "sandbox_worker.py"
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="agentlab-evolve-") as tmp:
        root = Path(tmp)
        policy_path = root / "candidate.json"
        result_path = root / "result.json"
        policy_path.write_text(json.dumps(policy.to_dict()), encoding="utf-8")
        env = {
            "PATH": "/usr/bin:/bin", "HOME": str(root), "TMPDIR": str(root),
            "PYTHONIOENCODING": "utf-8", "AGENTLAB_ISOLATED": "1",
        }
        command = [
            sys.executable, "-I", str(worker), "--project-root", str(project_root),
            "--policy", str(policy_path), "--split", split, "--seed", str(seed),
            "--repeats", str(repeats), "--result", str(result_path),
        ]
        if baseline_policy is not None:
            baseline_path = root / "baseline.json"
            baseline_path.write_text(json.dumps(baseline_policy.to_dict()), encoding="utf-8")
            command.extend(["--baseline-policy", str(baseline_path)])
        try:
            proc = subprocess.run(
                command, cwd=str(root), env=env, capture_output=True, text=True,
                errors="replace", timeout=timeout_s,
            )
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"isolated evaluation timed out after {timeout_s:g}s",
                    "wall_ms": round((time.perf_counter() - started) * 1000, 3)}
        wall_ms = (time.perf_counter() - started) * 1000
        if proc.returncode != 0 or not result_path.exists():
            detail = (proc.stderr or proc.stdout or "").strip()[-400:]
            return {"ok": False, "error": f"isolated evaluation failed (exit {proc.returncode}): {detail}",
                    "wall_ms": round(wall_ms, 3)}
        try:
            data = json.loads(result_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError) as exc:
            return {"ok": False, "error": f"invalid isolated result: {exc}",
                    "wall_ms": round(wall_ms, 3)}
        data["ok"] = True
        data["wall_ms"] = round(wall_ms, 3)
        return data


def _latency_ms(metrics: dict[str, Any]) -> float:
    """Paired mean wall latency per task; fall back to the median for older metric records."""
    value = metrics.get("mean_wall_ms")
    if value is None:
        value = metrics.get("median_wall_ms", 0.0)
    return float(value)


def adoption_decision(base: dict[str, Any], candidate: dict[str, Any]) -> tuple[bool, str]:
    """Conservative gate: never accept lower quality; require a strict resource or quality win."""
    eps = 1e-9
    if not candidate or candidate.get("tasks", 0) != base.get("tasks", -1) or candidate.get("tasks", 0) <= 0:
        return False, "candidate has no comparable evaluation"
    if candidate["success_rate"] < base["success_rate"] - eps \
            or candidate["mean_quality"] < base["mean_quality"] - eps:
        return False, "rejected: lower success rate or mean quality"
    quality_gain = (candidate["success_rate"] > base["success_rate"] + eps
                    or candidate["mean_quality"] > base["mean_quality"] + eps)
    if quality_gain:
        if candidate["tokens_per_task"] > base["tokens_per_task"] * (1.0 + MAX_QUALITY_TOKEN_GUARD) + eps:
            return False, "rejected: quality gain requires more than 25% extra tokens"
        if _latency_ms(candidate) > _latency_ms(base) * (1.0 + MAX_QUALITY_LATENCY_GUARD) + eps:
            return False, "rejected: quality gain requires more than 25% extra mean latency"
        return True, "adopted: higher success rate or quality within the token and latency guard"
    if base["tokens_per_task"] <= 0:
        return False, "rejected: no token baseline"
    savings = (base["tokens_per_task"] - candidate["tokens_per_task"]) / base["tokens_per_task"]
    if savings < MIN_TOKEN_SAVINGS - eps:
        return False, (f"rejected: token savings {savings * 100:.1f}% below the "
                       f"{MIN_TOKEN_SAVINGS * 100:.0f}% threshold")
    latency_change = (_latency_ms(candidate) - _latency_ms(base)) / max(_latency_ms(base), eps)
    if latency_change > MAX_LATENCY_INCREASE + eps:
        return False, (f"rejected: same quality and {savings * 100:.1f}% fewer tokens, but mean "
                       f"latency +{latency_change * 100:.1f}% exceeds +"
                       f"{MAX_LATENCY_INCREASE * 100:.0f}%")
    return True, (f"adopted: same quality, {savings * 100:.1f}% fewer tokens, "
                  f"mean latency within +{MAX_LATENCY_INCREASE * 100:.0f}%")


def run_evolution(home: str | Path, *, seed: int = 0, split: str = "dev",
                  max_candidates: int | None = None, repeats: int = 3,
                  timeout_s: float = 240.0, verbose: bool = False) -> dict[str, Any]:
    """Evaluate candidate policies in isolation and hill-climb on the Pareto gate."""
    from .app import AgentLab

    home_path = Path(home)
    home_path.mkdir(parents=True, exist_ok=True)
    app = AgentLab(home_path, offline_only=True, seed=seed)
    try:
        initial_policy = app.active_policy.validate()
        baseline_eval = run_isolated_eval(initial_policy, split=split, seed=seed, repeats=repeats,
                                          timeout_s=timeout_s)
        if not baseline_eval.get("ok"):
            raise RuntimeError(f"baseline isolated evaluation failed: {baseline_eval.get('error')}")
        base_metrics = compact_metrics(baseline_eval["summary"])
        initial_metrics = dict(base_metrics)
        active_policy = initial_policy
        experiments: list[dict[str, Any]] = []
        candidates = CANDIDATE_LIBRARY[:max_candidates] if max_candidates is not None \
            else list(CANDIDATE_LIBRARY)
        for candidate in candidates:
            raw_policy = dict(candidate["policy"])
            try:
                policy = Policy.from_dict(raw_policy).validate()
            except ValueError as exc:
                store_candidate = raw_policy
                reason = f"rejected: invalid policy ({exc})"
                app.store.add_experiment(
                    name=candidate["name"], candidate=store_candidate,
                    baseline_policy=active_policy.to_dict(), baseline_metrics=base_metrics,
                    candidate_metrics=None, adopted=False, reason=reason,
                )
                experiments.append({"name": candidate["name"], "candidate": store_candidate,
                                    "adopted": False, "reason": reason, "metrics": None})
                continue
            eval_result = run_isolated_eval(policy, split=split, seed=seed, repeats=repeats,
                                            timeout_s=timeout_s, baseline_policy=active_policy)
            if not eval_result.get("ok"):
                adopted = False
                reason = f"rejected: isolated evaluation error: {eval_result.get('error')}"
                cand_metrics: dict[str, Any] | None = None
                paired_base_metrics = base_metrics
            else:
                cand_metrics = compact_metrics(eval_result["summary"])
                paired_base_metrics = compact_metrics(eval_result.get("baseline_summary",
                                                                      eval_result["summary"]))
                if policy == active_policy:
                    adopted, reason = False, "rejected: candidate equals the active policy"
                else:
                    adopted, reason = adoption_decision(paired_base_metrics, cand_metrics)
            app.store.add_experiment(
                name=candidate["name"], candidate=policy.to_dict(),
                baseline_policy=active_policy.to_dict(), baseline_metrics=paired_base_metrics,
                candidate_metrics=cand_metrics, adopted=adopted, reason=reason,
            )
            experiments.append({
                "name": candidate["name"], "candidate": policy.to_dict(),
                "baseline_policy": active_policy.to_dict(), "adopted": adopted, "reason": reason,
                "metrics": cand_metrics, "paired_baseline_metrics": paired_base_metrics,
                "paired": "baseline_summary" in eval_result,
                "isolation_wall_ms": eval_result.get("wall_ms"),
            })
            if verbose:
                print(f"[evolve] {candidate['name']}: {'ADOPT' if adopted else 'reject'} — {reason}")
            if adopted and cand_metrics is not None:
                active_policy = policy
                base_metrics = cand_metrics
                app.store.set_active_policy(active_policy)
        app.store.set_active_policy(active_policy)
        return {
            "split": split, "seed": seed, "repeats": repeats,
            "gate": {
                "min_token_savings": MIN_TOKEN_SAVINGS,
                "max_latency_increase": MAX_LATENCY_INCREASE,
                "latency_metric": "paired mean wall latency per task",
                "max_quality_token_guard": MAX_QUALITY_TOKEN_GUARD,
                "max_quality_latency_guard": MAX_QUALITY_LATENCY_GUARD,
            },
            "initial_policy": initial_policy.to_dict(), "active_policy": active_policy.to_dict(),
            "initial_metrics": initial_metrics, "final_metrics": base_metrics,
            "candidates_evaluated": len(experiments), "experiments": experiments,
            "isolation": (
                "subprocess with -I, sanitized environment (no API keys), fresh temporary cwd/HOME, "
                "offline backend only; not an OS container. Latency gate uses paired, alternating "
                "baseline/candidate blocks inside one worker process."
            ),
        }
    finally:
        app.close()
