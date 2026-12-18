"""Thread-safe run guard that enforces token, cost, time and agent budgets."""
from __future__ import annotations

import threading
import time
from typing import Callable

from .types import Budget, BudgetPaused, Usage


class RunGuard:
    """Tracks usage and checks limits before every model call."""

    def __init__(self, usage: Usage, budget: Budget, deadline: float | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.usage = usage
        self.budget = budget
        self.deadline = deadline
        self._clock = clock
        self._lock = threading.Lock()

    def remaining_cost(self) -> float:
        with self._lock:
            if self.budget.max_cost_usd <= 0:
                return 0.0
            return max(0.0, self.budget.max_cost_usd - self.usage.cost_usd)

    def ensure_model_call(self) -> None:
        with self._lock:
            self._check_locked()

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
