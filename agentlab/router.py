"""Model registry and budget-aware dynamic model router."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable

from .models import ModelBackend
from .store import Store
from .types import (
    BudgetPaused, ModelError, ModelProfile, ModelRequest, ModelResponse, UnsupportedError,
)


@dataclass
class ModelEntry:
    profile: ModelProfile
    backend: ModelBackend


@dataclass
class RetryBackoff:
    """Deterministic exponential wait between retryable model failures."""

    base_s: float = 0.02
    factor: float = 2.0
    max_s: float = 0.5
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep

    def delay_for(self, attempt: int) -> float:
        if self.base_s <= 0:
            return 0.0
        return min(self.max_s, self.base_s * (self.factor ** max(0, int(attempt))))

    def wait(self, attempt: int) -> float:
        delay = self.delay_for(attempt)
        if delay > 0:
            started = self.clock()
            self.sleep(delay)
            _ = self.clock() - started
        return delay


class ModelRouter:
    """Selects the best model per call using quality, observed success, cost and latency."""

    def __init__(self, store: Store, entries: list[ModelEntry] | None = None,
                 lambda_cost: float = 50.0, lambda_latency: float = 0.0005,
                 backoff: RetryBackoff | None = None):
        self.store = store
        self.entries: list[ModelEntry] = list(entries or [])
        self.lambda_cost = float(lambda_cost)
        self.lambda_latency = float(lambda_latency)
        self.backoff = backoff or RetryBackoff()

    def add(self, profile: ModelProfile, backend: ModelBackend) -> None:
        self.entries = [e for e in self.entries if e.profile.name != profile.name]
        self.entries.append(ModelEntry(profile, backend))

    def has_general_backend(self) -> bool:
        return any(e.profile.general_purpose for e in self.entries)

    def describe(self) -> list[dict]:
        return [e.profile.to_dict() for e in self.entries]

    def _estimated_quality(self, entry: ModelEntry, role: str) -> float:
        rows = [r for r in self.store.get_model_stats(role) if r["model"] == entry.profile.name]
        trials = sum(int(r["trials"]) for r in rows)
        successes = sum(int(r["successes"]) for r in rows)
        prior_weight = 2.0
        prior = prior_weight * max(0.0, min(1.0, entry.profile.quality))
        return (successes + prior) / (trials + prior_weight)

    @staticmethod
    def _estimated_cost(profile: ModelProfile) -> float:
        return 0.9 * profile.prompt_cost_per_1k / 1000.0 + 0.3 * profile.completion_cost_per_1k / 1000.0

    def _ordered_entries(self, request: ModelRequest, remaining_cost_usd: float,
                         role: str) -> list[ModelEntry]:
        general = [e for e in self.entries if e.profile.general_purpose]
        if request.requires_general:
            if not general:
                raise UnsupportedError(
                    "No general-purpose model is configured. Set AGENTLAB_BASE_URL and "
                    "AGENTLAB_MODEL to use an OpenAI-compatible local or hosted model."
                )
            pool = general
        else:
            pool = list(self.entries)
        if not pool:
            raise UnsupportedError("no model backends registered")
        affordable: list[ModelEntry] = []
        blocked_by_budget = False
        for entry in pool:
            estimated = self._estimated_cost(entry.profile)
            if estimated > 0 and remaining_cost_usd <= 0:
                blocked_by_budget = True
                continue
            if estimated > 0 and estimated > remaining_cost_usd + 1e-12:
                blocked_by_budget = True
                continue
            affordable.append(entry)
        if not affordable:
            if blocked_by_budget:
                raise BudgetPaused(
                    "remaining cost budget does not cover a paid model call; resume with a "
                    "larger --max-cost-usd or use a free/local model"
                )
            raise UnsupportedError("no affordable model backend is available")
        scored = []
        for index, entry in enumerate(affordable):
            quality = self._estimated_quality(entry, role)
            cost = self._estimated_cost(entry.profile)
            latency = max(0.0, entry.profile.est_latency_ms)
            score = (quality - self.lambda_cost * cost - self.lambda_latency * latency)
            scored.append((-score, entry.profile.name, index, entry))
        scored.sort(key=lambda item: (item[0], item[1]))
        return [item[3] for item in scored]

    def select(self, request: ModelRequest, remaining_cost_usd: float = 0.0) -> ModelProfile:
        return self._ordered_entries(request, remaining_cost_usd, request.role)[0].profile

    def cost_upper_bound(self, request: ModelRequest, remaining_cost_usd: float,
                         prompt_tokens: int, completion_tokens: int) -> float:
        """Worst-case cost over all currently affordable models for this request.

        Used by the worker to reserve cost atomically before a call, including any retryable
        fallback model the router might select.
        """
        ordered = self._ordered_entries(request, remaining_cost_usd, request.role)
        bounds = [
            prompt_tokens * entry.profile.prompt_cost_per_1k / 1000.0
            + completion_tokens * entry.profile.completion_cost_per_1k / 1000.0
            for entry in ordered
        ]
        return max(bounds, default=0.0)

    def complete(self, request: ModelRequest, remaining_cost_usd: float = 0.0) -> ModelResponse:
        ordered = self._ordered_entries(request, remaining_cost_usd, request.role)
        last_error: ModelError | None = None
        for index, entry in enumerate(ordered):
            started = time.perf_counter()
            try:
                raw = entry.backend.complete(request)
            except ModelError as exc:
                if exc.model is None:
                    exc.model = entry.profile.name
                last_error = exc
                if index < len(ordered) - 1:
                    if exc.retryable:
                        self.backoff.wait(index)
                    continue
                raise
            except Exception as exc:  # backend bugs must not silently look like success
                wrapped = ModelError(
                    f"backend {entry.profile.name} failed: {exc}", retryable=False,
                    model=entry.profile.name,
                )
                last_error = wrapped
                if index < len(ordered) - 1:
                    continue
                raise wrapped from exc
            latency_ms = (time.perf_counter() - started) * 1000.0
            computed_cost = (
                raw.prompt_tokens * entry.profile.prompt_cost_per_1k / 1000.0
                + raw.completion_tokens * entry.profile.completion_cost_per_1k / 1000.0
            )
            cost = max(float(raw.cost_usd or 0.0), computed_cost)
            return ModelResponse(
                text=raw.text, prompt_tokens=int(raw.prompt_tokens),
                completion_tokens=int(raw.completion_tokens), cost_usd=cost,
                latency_ms=latency_ms, model=entry.profile.name,
                prompt_chars=int(getattr(raw, "prompt_chars", 0) or 0),
                completion_chars=int(getattr(raw, "completion_chars", 0) or 0),
                estimator_version=str(getattr(raw, "estimator_version", "chars4-v1") or ""),
            )
        raise last_error or ModelError("all model backends failed", retryable=True)


def check_models(router: ModelRouter, *, clock: Callable[[], float] = time.perf_counter
                 ) -> list[dict[str, object]]:
    """Probe every registered backend once with a short request and report latency.

    Any backend error is captured in the result instead of crashing the health check.
    """
    results: list[dict[str, object]] = []
    for entry in router.entries:
        request = ModelRequest(
            role="Healthcheck", kind="calculate", instruction="Calculate: 1 + 1.",
            system_prompt="Healthcheck probe. Return only the result.",
            user_prompt="Calculate: 1 + 1.", goal="Calculate: 1 + 1.",
            inputs={"expression": "1 + 1"}, prompt_variant="healthcheck",
            max_output_tokens=16, requires_general=False,
        )
        started = clock()
        ok = False
        error = ""
        try:
            response = entry.backend.complete(request)
            ok = bool(str(response.text or "").strip())
        except Exception as exc:  # healthcheck must report failures, not crash
            error = f"{type(exc).__name__}: {exc}"[:200]
        latency_ms = max(0.0, (clock() - started) * 1000.0)
        results.append({
            "profile": entry.profile.name,
            "provider": entry.profile.provider,
            "ok": ok,
            "latency_ms": round(latency_ms, 3),
            "error": error,
        })
    return results
