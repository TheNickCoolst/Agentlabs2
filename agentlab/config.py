"""Read declarative ``agentlab.toml`` configuration with the stdlib tomllib."""
from __future__ import annotations

from pathlib import Path
from typing import Any

from .types import Budget, Policy

try:
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - Python 3.10 fallback
    tomllib = None  # type: ignore[assignment]

BUDGET_KEYS = (
    "max_tokens", "max_cost_usd", "max_daily_cost_usd", "max_seconds",
    "max_agents", "max_parallel", "max_attempts", "max_steps", "max_replans",
)
BACKEND_ENV_MAP = {
    "base_url": "AGENTLAB_BASE_URL",
    "model": "AGENTLAB_MODEL",
    "api_key": "AGENTLAB_API_KEY",
    "model_quality": "AGENTLAB_MODEL_QUALITY",
    "timeout_s": "AGENTLAB_MODEL_TIMEOUT_S",
    "local": "AGENTLAB_LOCAL",
    "prompt_cost_per_1k": "AGENTLAB_PROMPT_COST_PER_1K",
    "completion_cost_per_1k": "AGENTLAB_COMPLETION_COST_PER_1K",
    "price_profile": "AGENTLAB_PRICE_PROFILE",
}
ALLOWED_SECTIONS = {"budget", "policy", "backend"}


def resolve_config_path(explicit: str | None = None) -> Path | None:
    """Return the requested config path or ./agentlab.toml when it exists."""
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ValueError(f"config file not found: {path}")
        return path
    candidate = Path.cwd() / "agentlab.toml"
    return candidate if candidate.is_file() else None


def load_config(explicit: str | None = None) -> dict[str, Any]:
    """Load and validate an agentlab.toml file; return empty sections if absent."""
    path = resolve_config_path(explicit)
    if path is None:
        return {"path": None, "budget": {}, "policy": {}, "backend": {}}
    if tomllib is None:
        raise ValueError("tomllib is required to read agentlab.toml (Python 3.11+)")
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"cannot read config {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError("config must be a TOML table")
    unknown = sorted(set(raw) - ALLOWED_SECTIONS)
    if unknown:
        raise ValueError(f"unknown config section(s): {', '.join(unknown)}")
    budget_raw = raw.get("budget", {})
    if not isinstance(budget_raw, dict):
        raise ValueError("config [budget] must be a table")
    unknown_budget = sorted(set(budget_raw) - set(BUDGET_KEYS))
    if unknown_budget:
        raise ValueError(f"unknown budget key(s): {', '.join(unknown_budget)}")
    try:
        Budget.from_dict(budget_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid [budget] in {path}: {exc}") from exc
    policy_raw = raw.get("policy", {})
    if not isinstance(policy_raw, dict):
        raise ValueError("config [policy] must be a table")
    try:
        policy = Policy.from_dict(policy_raw).to_dict()
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid [policy] in {path}: {exc}") from exc
    backend_raw = raw.get("backend", {})
    if not isinstance(backend_raw, dict):
        raise ValueError("config [backend] must be a table")
    unknown_backend = sorted(set(backend_raw) - set(BACKEND_ENV_MAP))
    if unknown_backend:
        raise ValueError(f"unknown backend key(s): {', '.join(unknown_backend)}")
    backend: dict[str, Any] = {}
    for key, value in backend_raw.items():
        if isinstance(value, (dict, list)) or value is None:
            raise ValueError(f"backend.{key} must be a scalar value")
        backend[key] = value
    return {
        "path": str(path),
        "budget": dict(budget_raw),
        "policy": policy if policy_raw else {},
        "backend": backend,
    }


def backend_env(config: dict[str, Any]) -> dict[str, str]:
    """Map [backend] values to AGENTLAB_* environment variable names."""
    out: dict[str, str] = {}
    for key, value in (config.get("backend") or {}).items():
        if key not in BACKEND_ENV_MAP or value is None or value == "":
            continue
        if isinstance(value, bool):
            text = "1" if value else "0"
        else:
            text = str(value)
        out[BACKEND_ENV_MAP[key]] = text
    return out
