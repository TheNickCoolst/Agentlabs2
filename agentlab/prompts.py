"""Prompt variants, role templates and measurable UCB-based prompt selection."""
from __future__ import annotations

import math
import random
import threading
from typing import Iterable

from .store import Store
from .types import PROMPT_STRATEGIES, AgentSpec, Subtask

VARIANTS: tuple[str, ...] = ("base", "strict", "stepwise", "concise")
VARIANT_INSTRUCTIONS = {
    "base": "",
    "strict": "Follow the required output format exactly. Do not add explanations.",
    "stepwise": "Work through the constraints step by step, check the result, then answer.",
    "concise": "Return only the minimal verified result.",
}

ROLE_PROMPTS = {
    "Quantitative Analyst": (
        "You are a careful quantitative analyst. Compute exact results and return only the "
        "answer in the required format."
    ),
    "Text Analyst": (
        "You are a precise text analyst. Report statistics exactly in the required format."
    ),
    "Text Transformer": (
        "You are a precise text transformer. Apply every operation in order and return only "
        "the transformed text."
    ),
    "Data Analyst": (
        "You are a careful data analyst. Return each requested metric in the requested order."
    ),
    "Statistics Analyst": (
        "You are a careful statistics analyst. Return each requested metric as key=value pairs."
    ),
    "CSV Analyst": (
        "You are a precise CSV analyst. Return each requested table metric as key=value pairs."
    ),
    "Regex Analyst": (
        "You are a precise regex analyst. Apply the pattern literally and return only the result."
    ),
    "Hash Analyst": (
        "You are a precise hash analyst. Return only the lowercase hexadecimal digest."
    ),
    "Sort Analyst": (
        "You are a precise sort analyst. Return the sorted list and median in key=value format."
    ),
    "Logical Reasoner": (
        "You are a precise logical reasoner. Return only 'true', 'false' or the exact number."
    ),
    "Software Engineer": (
        "You are a careful software engineer. Return only a Python code block implementing "
        "the requested function and satisfy every check."
    ),
    "Integrator": "You combine verified results deterministically.",
    "Generalist": (
        "You are a careful generalist agent. Solve the subtask directly and return a concise, "
        "verifiable final answer."
    ),
    "Single Agent": (
        "You are a single-pass agent. Solve the whole task in one response without tools, "
        "delegation or a planner."
    ),
    "Planner": "You are the planning component. Return only valid JSON in the required schema.",
}


def compose_system_prompt(spec: AgentSpec, variant: str) -> str:
    if variant not in VARIANT_INSTRUCTIONS:
        raise ValueError(f"unknown prompt variant: {variant}")
    base = ROLE_PROMPTS.get(spec.role, ROLE_PROMPTS["Generalist"])
    extra = VARIANT_INSTRUCTIONS[variant]
    tools = f" Available tools (for verification): {', '.join(spec.allowed_tools)}." if spec.allowed_tools else ""
    return f"{base}{tools}" + (f" {extra}" if extra else "")


class PromptRegistry:
    """Chooses prompt variants by UCB1 reward or a fixed baseline variant."""

    def __init__(self, store: Store, strategy: str = "ucb"):
        if strategy not in PROMPT_STRATEGIES:
            raise ValueError(f"unknown prompt strategy: {strategy}")
        self.store = store
        self.strategy = strategy
        self._lock = threading.Lock()

    def set_strategy(self, strategy: str) -> None:
        if strategy not in PROMPT_STRATEGIES:
            raise ValueError(f"unknown prompt strategy: {strategy}")
        self.strategy = strategy

    def variants_for(self, role: str) -> tuple[str, ...]:
        return VARIANTS

    def stats(self, role: str) -> dict[str, dict[str, float]]:
        rows = self.store.get_prompt_stats(role)
        return {
            row["variant"]: {
                "trials": int(row["trials"]),
                "successes": int(row["successes"]),
                "reward_sum": float(row["reward_sum"]),
            }
            for row in rows
        }

    def choose(self, role: str, rng: random.Random, exclude: Iterable[str] | None = None,
               exploit: bool = False) -> str:
        excluded = set(exclude or ())
        variants = [v for v in self.variants_for(role) if v not in excluded]
        if not variants:
            return "base"
        with self._lock:
            stats = self.stats(role)
            strategy = self.strategy
        if strategy == "fixed_base":
            return "base" if "base" in variants else variants[0]
        untried = [v for v in variants if stats.get(v, {}).get("trials", 0) == 0]
        if untried and not exploit:
            return untried[0]
        if untried and exploit:
            # On a retry, prefer a known variant; fall back to an untried one.
            tried = [v for v in variants if stats.get(v, {}).get("trials", 0) > 0]
            if not tried:
                return untried[0]
            variants = tried
        total = sum(stats.get(v, {}).get("trials", 0) for v in variants) or 1
        scored: list[tuple[float, float, str]] = []
        for index, variant in enumerate(variants):
            item = stats.get(variant, {"trials": 0, "reward_sum": 0.0})
            trials = item["trials"]
            mean = item["reward_sum"] / trials if trials else 0.0
            score = mean if exploit else mean + math.sqrt(2.0 * math.log(max(2, total)) / max(1, trials))
            scored.append((score, mean, variant))
        best = max(item[0] for item in scored)
        tied = [variant for score, _, variant in scored if abs(score - best) < 1e-12]
        return rng.choice(tied) if len(tied) > 1 else tied[0]

    def update(self, role: str, variant: str, success: bool, reward: float) -> None:
        self.store.record_prompt_trial(role, variant, success, max(0.0, min(1.0, float(reward))))


MAX_LESSON_CHARS = 500


def _clip_lesson(text: str, remaining: int) -> str:
    if len(text) <= remaining:
        return text
    if remaining > 3:
        return text[: remaining - 3].rstrip() + "..."
    return text[:max(0, remaining)]


def bound_lessons(lessons: list[str], max_chars: int = MAX_LESSON_CHARS) -> list[str]:
    """Clip lessons so their combined character count never exceeds max_chars."""
    remaining = max(0, int(max_chars))
    bounded: list[str] = []
    for item in lessons:
        text = str(item).strip()
        if not text or remaining <= 0:
            continue
        clipped = _clip_lesson(text, remaining)
        bounded.append(clipped)
        remaining -= len(clipped)
        if len(clipped) < len(text):
            break
    return bounded


def bound_lesson_records(records: list[tuple[str, str]],
                         max_chars: int = MAX_LESSON_CHARS) -> list[tuple[str, str]]:
    """Keep lesson keys aligned while enforcing the same prompt character budget."""
    remaining = max(0, int(max_chars))
    bounded: list[tuple[str, str]] = []
    for key, item in records:
        text = str(item).strip()
        if not text or remaining <= 0:
            continue
        clipped = _clip_lesson(text, remaining)
        bounded.append((key, clipped))
        remaining -= len(clipped)
        if len(clipped) < len(text):
            break
    return bounded


def build_user_prompt(*, goal: str, subtask: Subtask, context: list[dict],
                      feedback: str = "", lessons: list[str] | None = None) -> str:
    parts = [f"OVERALL GOAL:\n{goal}", f"TASK ({subtask.kind}):\n{subtask.instruction}"]
    if subtask.inputs:
        parts.append("PARSED INPUTS:\n" + str(subtask.inputs))
    if context:
        lines = []
        for item in context:
            lines.append(f"- {item.get('id')} [{item.get('kind')}]: {item.get('answer')}")
        parts.append("DEPENDENCY RESULTS:\n" + "\n".join(lines))
    if lessons:
        bounded = bound_lessons(lessons)
        if bounded:
            parts.append("KNOWN PITFALLS (bounded memory):\n"
                         + "\n".join(f"- {x}" for x in bounded))
    if feedback:
        parts.append("FEEDBACK FROM PREVIOUS ATTEMPT:\n" + feedback)
    parts.append("Return only the final answer for this task.")
    return "\n\n".join(parts)
