"""Evaluation with a real OpenAI-compatible LLM: corpus plus new free-text tasks (R-01)."""
from __future__ import annotations

import json
import os
import platform
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable, Mapping

from .benchmarks import SystemSpec, evaluate_system, summarize_records
from .corpus import BenchmarkTask
from .freetext import leakage_report, online_tasks
from .types import Policy


ONLINE_LIMITATIONS = [
    "Kleine Stichprobe: 80 Korpus-Testaufgaben und standardmäßig bis zu 20 Freitextaufgaben sowie eine greedy Wiederholung.",
    "Die Ergebnisse gelten für dieses kompakte quantisierte lokale Modell und den CPU-Host, nicht für Frontier-LLMs.",
    "Die Freitextbewertung nutzt feste deterministische Rubrics; andere gültige Formulierungen können an strengen Prüfungen scheitern.",
    "Der lokale Modellserver hat einen Inferenz-Slot; clientseitige Parallelität beschleunigt die Generierung nicht.",
    "Es wurde kein gehostetes oder kostenpflichtiges LLM evaluiert; die Kosten enthalten weder Hardware noch Strom.",
    "Es wird keine statistische Signifikanz behauptet; die Konfidenzintervalle beschreiben nur die Streuung über Aufgaben.",
]
ONLINE_TOKENS_NOTE = (
    "echte prompt_tokens und completion_tokens aus dem usage-Feld der OpenAI-kompatiblen Antwort; "
    "Schätzung nur als Fallback, wenn der Server usage weglässt"
)
ONLINE_COSTS_NOTE = (
    "aus echten Tokens und konfigurierten Preisen berechnet; lokales Modell standardmäßig 0 USD "
    "(keine API-Abrechnung, Hardware/Strom nicht gemessen)"
)


def default_online_systems() -> list[SystemSpec]:
    evolved_policy = Policy(explore={}, prompt_strategy="fixed_base")
    return [
        SystemSpec(
            "single", "single", None, 1,
            "Einzelagent-Baseline: ein echter Modellaufruf pro Aufgabe, kein Planer, keine "
            "Verifikation, keine Wiederholungen.", online=True,
        ),
        SystemSpec(
            "agentlab", "agentlab", evolved_policy, 4,
            "AgentLab mit der stabilen offline-evolvierten Policy (feste Basis-Prompts, keine "
            "zusätzlichen Kandidaten), nur echtes Modell, strukturierter/LLM-Planer, Verifier "
            "und begrenzte Wiederholungen.",
            online=True, planner="auto", max_attempts=3,
        ),
    ]


def online_env(base_url: str, model: str, *, timeout_s: float = 120.0,
               prompt_cost_per_1k: float = 0.0, completion_cost_per_1k: float = 0.0,
               base_env: Mapping[str, str] | None = None) -> dict[str, str]:
    """Create an environment that registers only the configured real model."""
    env = dict(os.environ if base_env is None else base_env)
    env.update({
        "AGENTLAB_BASE_URL": base_url.rstrip("/"),
        "AGENTLAB_MODEL": model,
        "AGENTLAB_MODEL_QUALITY": "0.99",
        "AGENTLAB_MODEL_LATENCY_MS": "0",
        "AGENTLAB_MODEL_TIMEOUT_S": str(max(1.0, float(timeout_s))),
        "AGENTLAB_LOCAL": "1",
        "AGENTLAB_PROMPT_COST_PER_1K": str(max(0.0, float(prompt_cost_per_1k))),
        "AGENTLAB_COMPLETION_COST_PER_1K": str(max(0.0, float(completion_cost_per_1k))),
    })
    return env


def cost_deviation(summary: dict[str, Any], *, prompt_cost_per_1k: float,
                   completion_cost_per_1k: float) -> dict[str, Any]:
    """Compare configured-price expected cost with the measured usage cost."""
    prompt_tokens = int(summary.get("total_prompt_tokens", 0))
    completion_tokens = int(summary.get("total_completion_tokens", 0))
    expected = (prompt_tokens * float(prompt_cost_per_1k)
                + completion_tokens * float(completion_cost_per_1k)) / 1000.0
    actual = float(summary.get("total_cost_usd", 0.0))
    if expected > 0:
        deviation: float | None = (actual - expected) / expected * 100.0
    elif abs(actual) < 1e-12:
        deviation = 0.0
    else:
        deviation = None
    return {
        "prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens,
        "prompt_cost_per_1k": float(prompt_cost_per_1k),
        "completion_cost_per_1k": float(completion_cost_per_1k),
        "expected_cost_usd": round(expected, 8),
        "actual_cost_usd": round(actual, 8),
        "deviation_pct": None if deviation is None else round(deviation, 4),
    }


def probe_openai_server(base_url: str, timeout_s: float = 5.0) -> dict[str, Any]:
    """Read non-sensitive server metadata from llama.cpp-compatible endpoints if available."""
    base = base_url.rstrip("/")
    root = base[:-3] if base.endswith("/v1") else base
    info: dict[str, Any] = {}
    try:
        with urllib.request.urlopen(f"{root}/props", timeout=timeout_s) as response:
            data = json.loads(response.read(200_000).decode("utf-8", errors="replace"))
        if isinstance(data, dict):
            for key in ("build_info", "model_path", "total_slots"):
                if key in data:
                    value = data[key]
                    info[key] = Path(str(value)).name if key == "model_path" else value
            settings = data.get("default_generation_settings")
            if isinstance(settings, dict) and isinstance(settings.get("n_ctx"), int):
                info["n_ctx"] = settings["n_ctx"]
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        pass
    try:
        with urllib.request.urlopen(f"{base}/models", timeout=timeout_s) as response:
            data = json.loads(response.read(200_000).decode("utf-8", errors="replace"))
        models = data.get("data") if isinstance(data, dict) else None
        if isinstance(models, list):
            info["served_model_ids"] = [
                Path(str(item.get("id", ""))).name for item in models if isinstance(item, dict)
            ]
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        pass
    return info


def run_online_benchmark(
    *, base_url: str, model: str, repeats: int = 1, seed: int = 20261218,
    include_freetext: bool = True, out_path: str | Path | None = None,
    md_path: str | Path | None = None, timeout_s: float = 120.0,
    prompt_cost_per_1k: float = 0.0, completion_cost_per_1k: float = 0.0,
    model_meta: dict[str, Any] | None = None,
    tasks: list[BenchmarkTask] | None = None,
    env: Mapping[str, str] | None = None,
    progress: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Run the real-LLM benchmark and write measured raw data plus Markdown."""
    if not (base_url or "").strip() or not (model or "").strip():
        raise ValueError("online benchmark requires base_url and model")
    if repeats < 1:
        raise ValueError("repeats must be >= 1")
    task_list = list(tasks) if tasks is not None else online_tasks(include_freetext)
    corpus_count = sum(1 for task in task_list if task.category != "freetext")
    freetext_count = len(task_list) - corpus_count
    run_env = online_env(
        base_url, model, timeout_s=timeout_s, prompt_cost_per_1k=prompt_cost_per_1k,
        completion_cost_per_1k=completion_cost_per_1k, base_env=env,
    )
    systems = default_online_systems()
    all_records: list[dict[str, Any]] = []
    summaries: dict[str, Any] = {}
    subsets: dict[str, Any] = {}
    for system in systems:
        if progress:
            progress(f"online benchmark: start {system.name} on {len(task_list)} tasks "
                     f"({repeats} repeat(s))")
        started = time.perf_counter()
        records = evaluate_system(
            system, task_list, seed=seed, repeats=repeats, env=run_env,
            prompt_cost_per_1k=prompt_cost_per_1k,
            completion_cost_per_1k=completion_cost_per_1k,
        )
        all_records.extend(records)
        summaries[system.name] = summarize_records(records)
        corpus_records = [r for r in records if r.get("category") != "freetext"]
        freetext_records = [r for r in records if r.get("category") == "freetext"]
        subsets[system.name] = {
            "corpus": summarize_records(corpus_records) if corpus_records else {},
            "freetext": summarize_records(freetext_records) if freetext_records else {},
        }
        if progress:
            row = summaries[system.name]
            progress(
                f"online benchmark: done {system.name} in {time.perf_counter() - started:.1f}s "
                f"success={row['success_rate']:.3f} quality={row['mean_quality']:.3f} "
                f"tokens/task={row['mean_tokens_per_task']:.1f}"
            )
    server_info = probe_openai_server(base_url)
    cost_checks = {
        name: cost_deviation(summary, prompt_cost_per_1k=prompt_cost_per_1k,
                             completion_cost_per_1k=completion_cost_per_1k)
        for name, summary in summaries.items()
    }
    generated_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    meta: dict[str, Any] = {
        "benchmark": "AgentLab real-LLM evaluation (R-01)",
        "backend": "openai-compatible chat completions endpoint",
        "provider": "openai-compatible",
        "model": model,
        "base_url": base_url.rstrip("/"),
        "temperature": 0.0,
        "split": "held-out corpus test split + new free-text tasks",
        "task_count": len(task_list),
        "corpus_task_count": corpus_count,
        "freetext_task_count": freetext_count,
        "repeats": repeats,
        "seed": seed,
        "generated_at": generated_at,
        "systems": [
            {
                "name": s.name, "kind": s.kind, "parallel": s.parallel,
                "policy": s.policy.to_dict() if s.policy else None,
                "description": s.description, "online": s.online,
                "planner": s.planner, "max_attempts": s.max_attempts,
            } for s in systems
        ],
        "model_meta": dict(model_meta or {}),
        "server": server_info,
        "host": {
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "python": platform.python_version(),
        },
        "pricing": {
            "prompt_cost_per_1k": float(prompt_cost_per_1k),
            "completion_cost_per_1k": float(completion_cost_per_1k),
            "currency": "USD",
        },
        "tokens": ONLINE_TOKENS_NOTE,
        "costs": ONLINE_COSTS_NOTE,
        "cost_checks": cost_checks,
        "limitations": list(ONLINE_LIMITATIONS),
        "leakage": leakage_report(task_list),
    }
    result: dict[str, Any] = {
        "meta": meta,
        "summaries": summaries,
        "subsets": subsets,
        "records": all_records,
    }
    if md_path:
        meta["markdown_report"] = str(md_path)
    if out_path:
        meta["json_report"] = str(out_path)
    if md_path:
        from .reporting import render_online_benchmark_markdown
        Path(md_path).write_text(render_online_benchmark_markdown(result), encoding="utf-8")
    if out_path:
        path = Path(out_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result
