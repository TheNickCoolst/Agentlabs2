"""Model backends: offline reference model and optional OpenAI-compatible HTTP model."""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from typing import Any, Protocol

from .planner import plan_structured
from .tools import (
    convert_units, csv_table, dataset_metrics, date_solve, hash_text, logic_solve,
    offline_synthesize_code, percent_solve, regex_solve, safe_calc, sort_median,
    statistics_metrics, text_stats, transform_text,
)
from .types import (
    ModelError, ModelRequest, ModelResponse, ToolError, UnsupportedError, timeout_message,
)


ESTIMATOR_CHARS4_V1 = "chars4-v1"
ESTIMATOR_PROVIDER_USAGE = "provider-usage"


def estimate_tokens(text: str) -> int:
    """Cheap deterministic token estimate (about four characters per token)."""
    return max(1, (len(text or "") + 3) // 4)


class ModelBackend(Protocol):
    def complete(self, request: ModelRequest) -> ModelResponse:
        ...


def _solve_structured(kind: str, inputs: dict[str, Any], goal: str) -> str:
    if kind == "calculate":
        return safe_calc(str(inputs["expression"]))
    if kind == "text_stats":
        return text_stats(str(inputs["text"]))
    if kind == "text_transform":
        return transform_text(str(inputs["text"]), inputs["operations"])
    if kind == "dataset":
        return dataset_metrics(str(inputs["values"]), str(inputs["metrics"]))
    if kind == "logic":
        return logic_solve(str(inputs["mode"]), str(inputs["spec"]), str(inputs.get("assignments", "")))
    if kind == "units":
        return convert_units(inputs.get("value"), str(inputs["from_unit"]),
                             str(inputs["to_unit"]))
    if kind == "datetime":
        return date_solve(str(inputs["mode"]), inputs)
    if kind == "percent":
        return percent_solve(str(inputs["mode"]), inputs)
    if kind == "statistics":
        return statistics_metrics(inputs.get("values", ""), str(inputs["metrics"]))
    if kind == "csv":
        return csv_table(str(inputs["csv"]), str(inputs["metrics"]))
    if kind == "regex":
        return regex_solve(str(inputs["mode"]), str(inputs["pattern"]),
                           str(inputs["text"]), str(inputs.get("replacement", "")))
    if kind == "hash":
        return hash_text(str(inputs["mode"]), str(inputs["text"]))
    if kind == "sort":
        return sort_median(inputs.get("values", ""), str(inputs["metrics"]))
    if kind == "code":
        return offline_synthesize_code(goal)
    raise UnsupportedError(f"offline backend cannot solve kind={kind!r}")


def solve_direct_offline(goal: str) -> str:
    """Single-pass baseline: solve one structured task, never decompose a multi-part task."""
    try:
        plan = plan_structured(goal)
    except ValueError as exc:
        raise UnsupportedError(str(exc)) from exc
    if plan.planner == "code":
        return offline_synthesize_code(goal)
    if plan.root_id == "step_1" and len(plan.subtasks) == 1:
        sub = plan.subtasks[0]
        if sub.kind == "general":
            raise UnsupportedError(
                "The offline reference backend cannot answer open-ended tasks. Configure a "
                "general LLM backend via AGENTLAB_BASE_URL and AGENTLAB_MODEL."
            )
        return _solve_structured(sub.kind, sub.inputs, goal)
    raise UnsupportedError(
        "The offline single-pass backend cannot reliably solve multi-part tasks without "
        "AgentLab's planner and workers. Use AgentLab or configure a general LLM backend."
    )


class OfflineBackend:
    """Deterministic, free, local reference model for tests and reproducible benchmarks.

    It understands the structured operations documented in docs and known code recipes. It
    does not claim to be a general language model; its purpose is to exercise orchestration,
    verification, memory and resource accounting without API keys or network access.
    """

    name = "offline-v1"

    def complete(self, request: ModelRequest) -> ModelResponse:
        try:
            if request.kind == "single":
                text = solve_direct_offline(request.goal)
            elif request.kind in ("calculate", "text_stats", "text_transform", "dataset",
                                  "logic", "units", "datetime", "percent", "statistics",
                                  "csv", "regex", "hash", "sort", "code"):
                text = _solve_structured(request.kind, request.inputs, request.goal)
            elif request.kind == "synthesize":
                raise UnsupportedError("synthesize is handled by the deterministic integrator")
            elif request.kind == "plan":
                raise UnsupportedError("offline backend cannot produce an LLM plan")
            else:
                raise UnsupportedError(f"offline backend cannot solve kind={request.kind!r}")
        except ToolError as exc:
            raise ModelError(str(exc), retryable=False, model=self.name) from exc
        except KeyError as exc:
            raise ModelError(f"missing parsed input: {exc}", retryable=False, model=self.name) from exc
        prompt_text = request.system_prompt + "\n" + request.user_prompt
        return ModelResponse(
            text=text,
            prompt_tokens=estimate_tokens(prompt_text),
            completion_tokens=estimate_tokens(text),
            cost_usd=0.0,
            latency_ms=0.0,
            model=self.name,
            prompt_chars=len(prompt_text),
            completion_chars=len(text),
            estimator_version=ESTIMATOR_CHARS4_V1,
        )


ONLINE_FORMAT_GUIDANCE: dict[str, str] = {
    "calculate": (
        "Required output format: a single number only (for example 42). "
        "Do not write words, formulas, steps, or units."
    ),
    "text_stats": (
        "Required output format: one line only, exactly word_count=<number>; "
        "sentence_count=<number>; longest_word=<word>. Use semicolons and key=value "
        "pairs; no prose and no code."
    ),
    "text_transform": (
        "Required output format: only the transformed text. No quotes, labels, "
        "explanations, or code."
    ),
    "dataset": (
        "Required output format: one line only, semicolon-separated key=value pairs in the "
        "requested order, for example total=10; mean=5; range=4. No commas between metrics, "
        "no prose, no code."
    ),
    "logic": (
        "Required output format: only the final answer: true, false, or the next number. "
        "No explanation."
    ),
    "statistics": (
        "Required output format: one line only, semicolon-separated key=value pairs in the "
        "requested order, for example variance=1.25; stddev=1.1180339887; p50=2.5. "
        "No prose, no code."
    ),
    "csv": (
        "Required output format: one line only, semicolon-separated key=value pairs in the "
        "requested order, for example rows=3; columns=2; sum_score=60; count_score_gt_15=2. "
        "No prose, no code."
    ),
    "regex": (
        "Required output format: only the result. For find return a JSON array of match "
        "strings; for count return one integer; for replace return only the replaced text."
    ),
    "hash": (
        "Required output format: only the lowercase hexadecimal digest (SHA-256 has 64 "
        "characters, CRC32 has 8 characters). No prose."
    ),
    "sort": (
        "Required output format: one line only, semicolon-separated key=value pairs in the "
        "requested order, for example sorted=-1, 2, 2, 3; median=2. No prose, no code."
    ),
    "code": (
        "Required output format: only one fenced Python code block that defines the requested "
        "function. Do not add print calls, demo code, or prose outside the block."
    ),
    "general": (
        "Required output format: follow the task's requested format and length limit exactly. "
        "Return only the final answer with no extra explanation."
    ),
    "single": (
        "Required output format rules (do not repeat these rules):\n"
        "- Arithmetic or logic: only the final number, true, or false.\n"
        "- Text statistics: only one line word_count=<number>; sentence_count=<number>; "
        "longest_word=<word>.\n"
        "- Text transformation: only the transformed text.\n"
        "- Dataset metrics: only one line of key=value pairs separated by semicolons, in the "
        "requested order, for example total=10; mean=5; range=4.\n"
        "- Multi-part task: only one line part1=<answer> | part2=<answer> | ...\n"
        "- Python code: only one fenced Python code block with the requested function; no "
        "print calls or demo code.\n"
        "- Other tasks: follow the requested format and length limit exactly.\n"
        "Think silently and return only the final answer."
    ),
    "plan": (
        "Planning hint: use kind 'general' for factual knowledge, explanations, summaries, "
        "translations, and other open-ended work. Use calculate only for arithmetic, logic "
        "only for sequence or boolean puzzles, text_stats only for word/sentence statistics, "
        "text_transform only for explicit text transforms, dataset only for numeric datasets, "
        "statistics only for variance/stddev/percentiles, csv only for table metrics, regex "
        "only for regex find/count/replace, hash only for SHA-256/CRC32, sort only for sorted "
        "list/median, and code only for Python function specifications."
    ),
}


class OpenAICompatibleBackend:
    """Minimal stdlib client for OpenAI-compatible /chat/completions endpoints (incl. Ollama)."""

    def __init__(self, base_url: str, model: str, api_key: str = "", timeout_s: float = 60.0):
        if not base_url or not model:
            raise ValueError("base_url and model are required")
        url = base_url.rstrip("/")
        if not url.endswith("/chat/completions"):
            url += "/chat/completions"
        self.endpoint = url
        self.model = model
        self.api_key = api_key
        self.timeout_s = timeout_s

    def complete(self, request: ModelRequest) -> ModelResponse:
        system_content = request.system_prompt
        guidance = ONLINE_FORMAT_GUIDANCE.get(request.kind)
        if guidance and guidance not in system_content:
            system_content = f"{system_content}\n\n{guidance}" if system_content else guidance
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_content},
                {"role": "user", "content": request.user_prompt},
            ],
            "temperature": request.temperature,
            "max_tokens": request.max_output_tokens,
        }
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        http_request = urllib.request.Request(
            self.endpoint, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
        )
        started = time.monotonic()
        try:
            with urllib.request.urlopen(http_request, timeout=self.timeout_s) as response:
                raw = response.read(2_000_000).decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            try:
                body = exc.read(600).decode("utf-8", errors="replace") if exc.fp else ""
            finally:
                exc.close()
            retryable = exc.code in (408, 409, 425, 429, 500, 502, 503, 504)
            raise ModelError(f"model endpoint HTTP {exc.code}: {body[:200]}", retryable=retryable) from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            elapsed = time.monotonic() - started
            if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
                detail = timeout_message(self.timeout_s, elapsed, "model request")
            else:
                detail = str(exc)
            raise ModelError(f"model endpoint unavailable: {detail}", retryable=True) from exc
        try:
            data = json.loads(raw)
            content = data["choices"][0]["message"]["content"]
            if not isinstance(content, str):
                raise ValueError("message content is not a string")
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise ModelError("malformed model endpoint response", retryable=False) from exc
        usage = data.get("usage") if isinstance(data, dict) else None
        if isinstance(usage, dict) and isinstance(usage.get("prompt_tokens"), int) \
                and isinstance(usage.get("completion_tokens"), int):
            prompt_tokens = usage["prompt_tokens"]
            completion_tokens = usage["completion_tokens"]
            estimator_version = ESTIMATOR_PROVIDER_USAGE
        else:
            prompt_tokens = estimate_tokens(request.system_prompt + request.user_prompt)
            completion_tokens = estimate_tokens(content)
            estimator_version = ESTIMATOR_CHARS4_V1
        return ModelResponse(
            text=content.strip(), prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens, cost_usd=0.0, latency_ms=0.0,
            model=self.model,
            prompt_chars=len(system_content) + 1 + len(request.user_prompt or ""),
            completion_chars=len(content),
            estimator_version=estimator_version,
        )
