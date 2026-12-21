"""High-level AgentLab facade: configuration, router setup and engine wiring."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping

from .engine import Engine
from .memory import Memory
from .models import OfflineBackend, OpenAICompatibleBackend
from .prompts import PromptRegistry
from .router import ModelEntry, ModelRouter
from .store import Store
from .types import Budget, ModelProfile, Policy


def default_home() -> Path:
    raw = os.environ.get("AGENTLAB_HOME", "").strip()
    return Path(raw).expanduser() if raw else (Path.home() / ".agentlab")


def build_online_backend(env: Mapping[str, str] | None = None,
                         timeout_s: float | None = None) -> OpenAICompatibleBackend:
    """Build the configured real-model backend; used by the online benchmark baseline."""
    env = os.environ if env is None else env
    base_url = str(env.get("AGENTLAB_BASE_URL", "")).strip()
    model_id = str(env.get("AGENTLAB_MODEL", "")).strip()
    if not base_url or not model_id:
        raise ValueError("online model requires AGENTLAB_BASE_URL and AGENTLAB_MODEL")
    if timeout_s is None:
        timeout_s = max(1.0, float(env.get("AGENTLAB_MODEL_TIMEOUT_S", "60")))
    return OpenAICompatibleBackend(
        base_url=base_url, model=model_id, api_key=str(env.get("AGENTLAB_API_KEY", "")),
        timeout_s=max(1.0, float(timeout_s)),
    )


def parse_price_profiles(env: Mapping[str, str]) -> dict[str, tuple[float, float]]:
    """Parse named price tiers from ``name=prompt,completion;...`` (USD per 1k tokens)."""
    raw = str(env.get("AGENTLAB_PRICE_PROFILES", "")).strip()
    profiles: dict[str, tuple[float, float]] = {}
    if not raw:
        return profiles
    for item in raw.split(";"):
        item = item.strip()
        if not item:
            continue
        if "=" not in item:
            raise ValueError(f"price profile entry must be name=prompt,completion: {item!r}")
        name, values = item.split("=", 1)
        name = name.strip()
        pieces = values.split(",")
        if not name or len(pieces) != 2:
            raise ValueError(f"price profile entry must be name=prompt,completion: {item!r}")
        try:
            prompt_cost = float(pieces[0])
            completion_cost = float(pieces[1])
        except ValueError as exc:
            raise ValueError(f"price profile values must be numbers: {item!r}") from exc
        if prompt_cost < 0 or completion_cost < 0:
            raise ValueError(f"price profile values must not be negative: {item!r}")
        profiles[name] = (prompt_cost, completion_cost)
    return profiles


def build_router(store: Store, env: Mapping[str, str] | None = None,
                 offline_only: bool = False, include_offline: bool = True) -> ModelRouter:
    env = os.environ if env is None else env
    router = ModelRouter(store)
    if offline_only:
        include_offline = True
    if include_offline:
        router.add(
            ModelProfile(
                name="offline-v1", quality=0.72, prompt_cost_per_1k=0.0,
                completion_cost_per_1k=0.0, est_latency_ms=2.0, local=True,
                general_purpose=False, provider="offline",
            ),
            OfflineBackend(),
        )
    if offline_only:
        return router
    base_url = str(env.get("AGENTLAB_BASE_URL", "")).strip()
    model_id = str(env.get("AGENTLAB_MODEL", "")).strip()
    if base_url and model_id:
        try:
            quality = max(0.0, min(1.0, float(env.get("AGENTLAB_MODEL_QUALITY", "0.82"))))
            price_profiles = parse_price_profiles(env)
            selected_tier = str(env.get("AGENTLAB_PRICE_PROFILE", "")).strip()
            if selected_tier:
                if selected_tier not in price_profiles:
                    raise ValueError(
                        f"unknown AGENTLAB_PRICE_PROFILE {selected_tier!r}; "
                        f"configure it in AGENTLAB_PRICE_PROFILES"
                    )
                prompt_cost, completion_cost = price_profiles[selected_tier]
            else:
                prompt_cost = max(0.0, float(env.get("AGENTLAB_PROMPT_COST_PER_1K", "0")))
                completion_cost = max(0.0, float(env.get("AGENTLAB_COMPLETION_COST_PER_1K", "0")))
            latency_ms = max(0.0, float(env.get("AGENTLAB_MODEL_LATENCY_MS", "500")))
            timeout_s = max(1.0, float(env.get("AGENTLAB_MODEL_TIMEOUT_S", "60")))
            local = str(env.get("AGENTLAB_LOCAL", "1")).strip().lower() not in ("0", "false", "no")
            backend = OpenAICompatibleBackend(
                base_url=base_url, model=model_id, api_key=str(env.get("AGENTLAB_API_KEY", "")),
                timeout_s=timeout_s,
            )
            router.add(
                ModelProfile(
                    name=f"api:{model_id}", quality=quality,
                    prompt_cost_per_1k=prompt_cost, completion_cost_per_1k=completion_cost,
                    est_latency_ms=latency_ms, local=local, general_purpose=True,
                    provider="openai-compatible",
                ),
                backend,
            )
        except ValueError as exc:
            # Invalid optional configuration must not break the offline default.
            if not include_offline:
                raise ValueError(f"invalid online model configuration: {exc}") from exc
    if not router.entries:
        raise ValueError("online-only mode requires AGENTLAB_BASE_URL and AGENTLAB_MODEL")
    return router


class AgentLab:
    """Public facade used by the CLI, tests, benchmarks and integrators."""

    def __init__(self, home: str | Path | None = None, *, env: Mapping[str, str] | None = None,
                 seed: int = 0, policy_override: Policy | None = None,
                 budget_default: Budget | None = None, planner: str = "auto",
                 router: ModelRouter | None = None, offline_only: bool = False,
                 include_offline: bool = True, dynamic_parallel: bool = False,
                 slow_batch_ms: float = 500.0):
        self.home = Path(home).expanduser() if home is not None else default_home()
        self.home.mkdir(parents=True, exist_ok=True)
        self.store = Store(self.home / "agentlab.db")
        self.memory = Memory(self.store)
        policy = policy_override if policy_override is not None else self.store.get_active_policy()
        self.active_policy = (policy or Policy()).validate()
        self.prompts = PromptRegistry(self.store, self.active_policy.prompt_strategy)
        self.router = router if router is not None else build_router(
            self.store, env=env, offline_only=offline_only, include_offline=include_offline)
        self.budget_default = budget_default or Budget()
        self.seed = int(seed)
        self.engine = Engine(
            self.router, self.store, self.memory, self.prompts, self.active_policy,
            seed=self.seed, planner=planner, dynamic_parallel=dynamic_parallel,
            slow_batch_ms=slow_batch_ms,
        )

    def run(self, goal: str, budget: Budget | None = None, policy: Policy | None = None,
            task_id: str | None = None, cancel_check: Any = None,
            tags: Any = None) -> dict[str, Any]:
        chosen_policy = (policy or self.active_policy).validate()
        return self.engine.run(goal, budget=budget or self.budget_default,
                               policy=chosen_policy, task_id=task_id,
                               cancel_check=cancel_check, tags=tags)

    def dry_run(self, goal: str, budget: Budget | None = None) -> dict[str, Any]:
        """Return the deterministic plan and estimate without any model call."""
        return self.engine.dry_run(goal, budget=budget or self.budget_default)

    def resume(self, task_id: str, **overrides: Any) -> dict[str, Any]:
        return self.engine.resume(task_id, **overrides)

    def reload_policy(self) -> Policy:
        self.active_policy = (self.store.get_active_policy() or Policy()).validate()
        self.prompts.set_strategy(self.active_policy.prompt_strategy)
        self.engine.policy = self.active_policy
        return self.active_policy

    def close(self) -> None:
        self.store.close()

    def __enter__(self) -> "AgentLab":
        return self

    def __exit__(self, *exc_info: Any) -> None:
        self.close()
