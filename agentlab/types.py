"""Shared data types, error classes and validation helpers for AgentLab."""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from .redact import redact_text

KINDS = (
    "calculate", "text_stats", "text_transform", "dataset", "logic", "units",
    "datetime", "percent", "statistics", "csv", "regex", "hash", "sort", "code",
    "general", "synthesize",
)
EXPLORE_KINDS = (
    "calculate", "text_stats", "text_transform", "dataset", "logic", "units",
    "datetime", "percent", "statistics", "csv", "regex", "hash", "sort", "code",
    "general",
)
PROMPT_STRATEGIES = ("ucb", "fixed_base")


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"


class AgentLabError(Exception):
    """Base class for expected AgentLab failures."""


class BudgetPaused(AgentLabError):
    """Raised when a run reaches a token, cost, agent, time or step limit."""


class ModelError(AgentLabError):
    def __init__(self, message: str, retryable: bool = False, model: str | None = None):
        super().__init__(str(redact_text(message)))
        self.retryable = retryable
        self.model = model


class UnsupportedError(ModelError):
    def __init__(self, message: str, model: str | None = None):
        super().__init__(message, retryable=False, model=model)


class ToolError(AgentLabError):
    """Raised when a bounded tool rejects invalid input."""


def timeout_message(limit_s: float, elapsed_s: float, what: str = "operation") -> str:
    """Describe a timeout with both its configured limit and the time that passed."""
    return (f"{what} timed out after {max(0.0, float(elapsed_s)):.3f}s "
            f"(limit {max(0.0, float(limit_s)):.3f}s)")


class OperationTimeout(ToolError, TimeoutError):
    """A timeout that can be caught as either ToolError or TimeoutError."""


class PlanValidationError(AgentLabError):
    """Raised when a plan violates schema or DAG constraints."""


@dataclass
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost_usd: float = 0.0
    model_calls: int = 0
    tool_calls: int = 0
    latency_ms: float = 0.0
    agents: int = 0

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens

    def add(self, other: "Usage") -> None:
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.cost_usd += other.cost_usd
        self.model_calls += other.model_calls
        self.tool_calls += other.tool_calls
        self.latency_ms += other.latency_ms
        self.agents += other.agents

    def copy(self) -> "Usage":
        return Usage.from_dict(self.to_dict())

    def to_dict(self) -> dict[str, Any]:
        return {
            "prompt_tokens": int(self.prompt_tokens),
            "completion_tokens": int(self.completion_tokens),
            "cost_usd": round(float(self.cost_usd), 8),
            "model_calls": int(self.model_calls),
            "tool_calls": int(self.tool_calls),
            "latency_ms": round(float(self.latency_ms), 3),
            "agents": int(self.agents),
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Usage":
        data = data or {}
        return cls(**{k: data.get(k, getattr(cls, k, 0)) for k in (
            "prompt_tokens", "completion_tokens", "cost_usd", "model_calls",
            "tool_calls", "latency_ms", "agents",
        )})


def validate_policy_dict(data: Any) -> dict[str, Any]:
    """Validate and normalise an untrusted policy dictionary."""
    if not isinstance(data, dict):
        raise ValueError("policy must be a JSON object")
    unknown = set(data) - {"explore", "prompt_strategy"}
    if unknown:
        raise ValueError(f"unknown policy keys: {sorted(unknown)}")
    explore_in = data.get("explore", {})
    if not isinstance(explore_in, dict):
        raise ValueError("policy.explore must be an object")
    explore: dict[str, int] = {}
    for kind, value in explore_in.items():
        if kind not in EXPLORE_KINDS:
            raise ValueError(f"explore kind not allowed: {kind}")
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 5:
            raise ValueError(f"explore value for {kind} must be an integer from 1 to 5")
        if value > 1:
            explore[kind] = value
    strategy = data.get("prompt_strategy", "ucb")
    if strategy not in PROMPT_STRATEGIES:
        raise ValueError(f"prompt_strategy must be one of {PROMPT_STRATEGIES}")
    return {"explore": dict(sorted(explore.items())), "prompt_strategy": strategy}


@dataclass
class Policy:
    explore: dict[str, int] = field(default_factory=lambda: {"code": 2})
    prompt_strategy: str = "ucb"

    def validate(self) -> "Policy":
        return Policy(**validate_policy_dict(self.to_dict()))

    def to_dict(self) -> dict[str, Any]:
        return {"explore": dict(self.explore), "prompt_strategy": self.prompt_strategy}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Policy":
        if data is None:
            return cls()
        return cls(**validate_policy_dict(data))


@dataclass
class Budget:
    max_tokens: int = 20000
    max_cost_usd: float = 0.0
    max_daily_cost_usd: float = 0.0
    max_seconds: float = 120.0
    max_agents: int = 64
    max_parallel: int = 4
    max_attempts: int = 3
    max_steps: int = 0
    max_replans: int = 2

    def __post_init__(self) -> None:
        if self.max_tokens < 1:
            raise ValueError("max_tokens must be >= 1")
        if self.max_cost_usd < 0:
            raise ValueError("max_cost_usd must be >= 0")
        if self.max_daily_cost_usd < 0:
            raise ValueError("max_daily_cost_usd must be >= 0")
        if self.max_seconds <= 0:
            raise ValueError("max_seconds must be > 0")
        if self.max_agents < 1:
            raise ValueError("max_agents must be >= 1")
        if not 1 <= self.max_parallel <= 16:
            raise ValueError("max_parallel must be in 1..16")
        if not 1 <= self.max_attempts <= 8:
            raise ValueError("max_attempts must be in 1..8")
        if self.max_steps < 0:
            raise ValueError("max_steps must be >= 0")
        if not 0 <= self.max_replans <= 8:
            raise ValueError("max_replans must be in 0..8")

    def to_dict(self) -> dict[str, Any]:
        return {
            "max_tokens": self.max_tokens,
            "max_cost_usd": self.max_cost_usd,
            "max_daily_cost_usd": self.max_daily_cost_usd,
            "max_seconds": self.max_seconds,
            "max_agents": self.max_agents,
            "max_parallel": self.max_parallel,
            "max_attempts": self.max_attempts,
            "max_steps": self.max_steps,
            "max_replans": self.max_replans,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "Budget":
        return cls(**dict(data or {}))


@dataclass
class Subtask:
    id: str
    title: str
    kind: str
    instruction: str
    inputs: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    verifier: dict[str, Any] = field(default_factory=dict)
    part_label: str | None = None
    ordinal: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title, "kind": self.kind,
            "instruction": self.instruction, "inputs": self.inputs,
            "depends_on": list(self.depends_on), "verifier": self.verifier,
            "part_label": self.part_label, "ordinal": self.ordinal,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Subtask":
        return cls(**data)


@dataclass
class Plan:
    goal: str
    subtasks: list[Subtask]
    root_id: str
    planner: str = "structured"

    def subtask(self, subtask_id: str) -> Subtask:
        for item in self.subtasks:
            if item.id == subtask_id:
                return item
        raise KeyError(subtask_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "root_id": self.root_id,
            "planner": self.planner,
            "subtasks": [s.to_dict() for s in self.subtasks],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Plan":
        subtasks = [Subtask.from_dict(item) for item in data["subtasks"]]
        return cls(goal=data["goal"], subtasks=subtasks, root_id=data["root_id"],
                   planner=data.get("planner", "structured"))


@dataclass
class VerificationResult:
    passed: bool
    score: float
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {"passed": self.passed, "score": self.score, "message": self.message}


@dataclass
class SubtaskResult:
    subtask_id: str
    answer: str
    verified: bool
    detail: str = ""
    agent: str = ""
    model: str = ""
    prompt_variant: str = ""
    attempts: int = 0
    error_type: str = ""
    signature: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_ms: float = 0.0
    cached: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "subtask_id": self.subtask_id, "answer": self.answer,
            "verified": self.verified, "detail": self.detail, "agent": self.agent,
            "model": self.model, "prompt_variant": self.prompt_variant,
            "attempts": self.attempts, "error_type": self.error_type,
            "signature": self.signature, "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "latency_ms": round(float(self.latency_ms), 3), "cached": self.cached,
        }


@dataclass
class ModelProfile:
    name: str
    quality: float
    prompt_cost_per_1k: float = 0.0
    completion_cost_per_1k: float = 0.0
    est_latency_ms: float = 10.0
    local: bool = True
    general_purpose: bool = False
    provider: str = "offline"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name, "quality": self.quality,
            "prompt_cost_per_1k": self.prompt_cost_per_1k,
            "completion_cost_per_1k": self.completion_cost_per_1k,
            "est_latency_ms": self.est_latency_ms, "local": self.local,
            "general_purpose": self.general_purpose, "provider": self.provider,
        }


@dataclass
class ModelRequest:
    role: str
    kind: str
    instruction: str
    system_prompt: str
    user_prompt: str
    goal: str
    inputs: dict[str, Any] = field(default_factory=dict)
    context: list[dict[str, Any]] = field(default_factory=list)
    prompt_variant: str = "base"
    seed: int = 0
    temperature: float = 0.0
    max_output_tokens: int = 512
    requires_general: bool = False


@dataclass
class ModelResponse:
    text: str
    prompt_tokens: int
    completion_tokens: int
    cost_usd: float = 0.0
    latency_ms: float = 0.0
    model: str = ""
    prompt_chars: int = 0
    completion_chars: int = 0
    estimator_version: str = "chars4-v1"


@dataclass
class AgentSpec:
    name: str
    role: str
    kind: str
    system_prompt: str
    allowed_tools: list[str]
    subtask_id: str
