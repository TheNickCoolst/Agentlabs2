"""Durable memory helpers: error patterns, reflections and epistemics."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from .store import Store


def error_signature(kind: str, error_type: str, message: str) -> str:
    """Stable, compact signature for a failure class, not a single instance."""
    normalised = re.sub(r"\b\d+(?:\.\d+)?\b", "N", message.lower())
    normalised = re.sub(r"\s+", " ", normalised).strip()[:90]
    digest = hashlib.sha1(normalised.encode("utf-8")).hexdigest()[:8]
    return f"{kind}:{error_type}:{digest}"


class Memory:
    def __init__(self, store: Store):
        self.store = store

    def record_failure(self, task_id: str, kind: str, error_type: str, message: str) -> str:
        sig = error_signature(kind, error_type, message)
        example = f"{error_type}: {message}"[:400]
        self.store.record_error_pattern(sig, kind, example)
        self.store.add_reflection(
            task_id, kind, sig, f"Failure while solving a {kind} subtask: {example}"
        )
        return sig

    def record_recovery(self, task_id: str, kind: str, signature: str, fix: str) -> None:
        fix = fix.strip()[:400] or "retry with verifier feedback succeeded"
        self.store.set_error_fix(signature, fix)
        self.store.add_reflection(
            task_id, kind, signature,
            "A retry with the verifier's feedback produced a valid answer.",
            resolution=fix,
        )

    def lessons(self, kind: str, limit: int = 3) -> list[str]:
        return self.store.lessons_for(kind, limit=limit)

    def lessons_with_keys(self, kind: str, limit: int = 3) -> list[tuple[str, str]]:
        return self.store.lessons_with_keys(kind, limit=limit)

    def record_lesson_outcomes(self, keys: list[str], kind: str, success: bool) -> None:
        self.store.record_lesson_outcomes(keys, kind, success)

    def record_episode(self, task_id: str, goal: str, plan: Any, answer: str,
                       usage: dict[str, Any]) -> None:
        summary = {
            "goal": goal[:500],
            "planner": getattr(plan, "planner", "unknown"),
            "kinds": sorted({s.kind for s in getattr(plan, "subtasks", [])}),
            "answer": (answer or "")[:500],
            "usage": usage,
        }
        self.store.remember_knowledge(
            "episode", task_id, json.dumps(summary, ensure_ascii=False),
            source="verified task run", confidence=1.0,
        )

    def add_knowledge(self, kind: str, key: str, content: str, source: str = "user",
                      confidence: float = 0.7) -> None:
        if not kind or not key or not content:
            raise ValueError("kind, key and content must not be empty")
        self.store.remember_knowledge(kind, key, content, source=source, confidence=confidence)

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        return self.store.search_knowledge(query, limit=limit)

    def list(self, kind: str | None = None, limit: int = 50,
             min_confidence: float = 0.0) -> list[dict[str, Any]]:
        return self.store.list_knowledge(kind=kind, limit=limit,
                                         min_confidence=min_confidence)
