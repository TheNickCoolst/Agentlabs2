"""Thread-safe run guard that enforces token, cost, time and agent budgets."""
from __future__ import annotations

import threading
import time
from typing import Any, Callable

from .types import Budget, BudgetPaused, Usage


class RunGuard:
    """Tracks usage and checks limits before every model call."""

    def __init__(self, usage: Usage, budget: Budget, deadline: float | None = None,
                 clock: Callable[[], float] = time.monotonic, daily_cost_usd: float = 0.0,
                 warned: bool = False):
        self.usage = usage
        self.budget = budget
        self.deadline = deadline
        self._clock = clock
        self._lock = threading.Lock()
        self._reserved_tokens = 0
        self._reserved_cost_usd = 0.0
        self._daily_cost_usd = max(0.0, float(daily_cost_usd))
        self._warned = bool(warned)

    def budget_warning(self, fraction: float = 0.8) -> dict[str, Any] | None:
        """Return one warning payload when usage reaches ``fraction`` of a limit.

        The warning never changes enforcement and is returned at most once per guard.
        """
        if not 0.0 < fraction < 1.0:
            raise ValueError("fraction must be between 0 and 1")
        with self._lock:
            if self._warned:
                return None
            ratios: dict[str, float] = {}
            if self.budget.max_tokens > 0:
                ratios["tokens"] = self.usage.total_tokens / self.budget.max_tokens
            if self.budget.max_cost_usd > 0:
                ratios["cost_usd"] = self.usage.cost_usd / self.budget.max_cost_usd
            if self.budget.max_daily_cost_usd > 0:
                ratios["daily_cost_usd"] = self._daily_cost_usd / self.budget.max_daily_cost_usd
            if self.budget.max_agents > 0:
                ratios["agents"] = self.usage.agents / self.budget.max_agents
            if self.deadline is not None and self.budget.max_seconds > 0:
                elapsed = self._clock() - (self.deadline - self.budget.max_seconds)
                ratios["time"] = elapsed / self.budget.max_seconds
            reached = {name: round(ratio, 4) for name, ratio in ratios.items()
                       if ratio >= fraction}
            if not reached:
                return None
            self._warned = True
            return {"fraction": fraction, "reached": reached,
                    "usage": self.usage.to_dict(), "budget": self.budget.to_dict()}

    def remaining_cost(self) -> float:
        with self._lock:
            if self.budget.max_cost_usd <= 0:
                return 0.0
            return max(0.0, self.budget.max_cost_usd - self.usage.cost_usd - self._reserved_cost_usd)

    def ensure_model_call(self) -> None:
        with self._lock:
            self._check_locked()

    def reserve_model_call(self, prompt_tokens: int, completion_tokens: int,
                           cost_usd: float = 0.0) -> tuple[int, float]:
        """Atomically reserve estimated tokens and cost before a model call starts.

        Returns the reservation handle ``(reserved_tokens, reserved_cost_usd)`` that must be
        passed to ``settle_model_call`` (success) or ``release_model_call`` (failure). Limits are
        checked against actual usage plus all in-flight reservations, so parallel workers cannot
        overshoot the configured token or cost budget.
        """
        prompt = max(0, int(prompt_tokens))
        completion = max(0, int(completion_tokens))
        need = prompt + completion
        with self._lock:
            self._check_locked()
            available_tokens = self.budget.max_tokens - self.usage.total_tokens - self._reserved_tokens
            if need > available_tokens:
                raise BudgetPaused(
                    f"token budget reached or too small for the next call: need up to {need} "
                    f"tokens, {max(0, available_tokens)} available after reservations; "
                    "resume with a larger --max-tokens"
                )
            reserved_cost = 0.0
            cost = max(0.0, float(cost_usd))
            if self.budget.max_cost_usd > 0:
                available_cost = (self.budget.max_cost_usd - self.usage.cost_usd
                                  - self._reserved_cost_usd)
                if cost > available_cost + 1e-12:
                    raise BudgetPaused(
                        f"cost budget reached or too small for the next call: need up to "
                        f"${cost:.6f}, ${max(0.0, available_cost):.6f} available after "
                        "reservations; resume with a larger --max-cost-usd"
                    )
            if self.budget.max_daily_cost_usd > 0:
                daily_available = (self.budget.max_daily_cost_usd - self._daily_cost_usd
                                   - self._reserved_cost_usd)
                if cost > daily_available + 1e-12:
                    raise BudgetPaused(
                        f"daily cost limit reached or too small for the next call: need up to "
                        f"${cost:.6f}, ${max(0.0, daily_available):.6f} available today; "
                        "resume with a larger --max-daily-cost-usd"
                    )
            reserved_cost = cost
            self._reserved_tokens += need
            self._reserved_cost_usd += reserved_cost
            return need, reserved_cost

    def settle_model_call(self, reservation: tuple[int, float], *, prompt_tokens: int,
                          completion_tokens: int, cost_usd: float, latency_ms: float) -> None:
        """Convert an in-flight reservation into actual recorded usage (atomic)."""
        with self._lock:
            self._reserved_tokens = max(0, self._reserved_tokens - int(reservation[0]))
            self._reserved_cost_usd = max(0.0, self._reserved_cost_usd - float(reservation[1]))
            self.usage.prompt_tokens += int(prompt_tokens)
            self.usage.completion_tokens += int(completion_tokens)
            self.usage.cost_usd += float(cost_usd)
            self._daily_cost_usd += float(cost_usd)
            self.usage.latency_ms += float(latency_ms)
            self.usage.model_calls += 1

    def release_model_call(self, reservation: tuple[int, float]) -> None:
        """Release an in-flight reservation when the call produced no usage."""
        with self._lock:
            self._reserved_tokens = max(0, self._reserved_tokens - int(reservation[0]))
            self._reserved_cost_usd = max(0.0, self._reserved_cost_usd - float(reservation[1]))

    def _check_locked(self) -> None:
        if self.budget.max_seconds > 0 and self.deadline is not None:
            if self._clock() >= self.deadline:
                raise BudgetPaused(
                    f"time slice reached ({self.budget.max_seconds:g}s); resume to continue"
                )
        if self.usage.total_tokens >= self.budget.max_tokens:
            raise BudgetPaused(
                f"token budget reached ({self.usage.total_tokens}/{self.budget.max_tokens}); "
                "resume with a larger --max-tokens"
            )
        if self.budget.max_cost_usd > 0 and self.usage.cost_usd >= self.budget.max_cost_usd:
            raise BudgetPaused(
                f"cost budget reached (${self.usage.cost_usd:.6f}/${self.budget.max_cost_usd:.6f})"
            )
        if (self.budget.max_daily_cost_usd > 0
                and self._daily_cost_usd + self._reserved_cost_usd >= self.budget.max_daily_cost_usd):
            raise BudgetPaused(
                f"daily cost limit reached (${self._daily_cost_usd:.6f}/"
                f"${self.budget.max_daily_cost_usd:.6f} today)"
            )
        if self.usage.agents > self.budget.max_agents:
            raise BudgetPaused(
                f"agent budget reached ({self.usage.agents}/{self.budget.max_agents})"
            )

    def add_model_usage(self, prompt_tokens: int, completion_tokens: int,
                        cost_usd: float, latency_ms: float) -> None:
        with self._lock:
            self.usage.prompt_tokens += int(prompt_tokens)
            self.usage.completion_tokens += int(completion_tokens)
            self.usage.cost_usd += float(cost_usd)
            self.usage.latency_ms += float(latency_ms)
            self.usage.model_calls += 1

    def add_tool_calls(self, count: int = 1) -> None:
        with self._lock:
            self.usage.tool_calls += int(count)

    def add_agents(self, count: int) -> None:
        with self._lock:
            self.usage.agents += int(count)
            if self.usage.agents > self.budget.max_agents:
                self.usage.agents -= int(count)
                raise BudgetPaused(
                    f"agent budget reached ({self.budget.max_agents}); increase --max-agents"
                )

    def available_agent_slots(self) -> int:
        with self._lock:
            return max(0, self.budget.max_agents - self.usage.agents)

    def snapshot(self) -> Usage:
        with self._lock:
            return self.usage.copy()
