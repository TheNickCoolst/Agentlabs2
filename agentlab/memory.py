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

    def lessons(self, kind: str, limit: int = 3, *, sort: str = "decayed",
                query: str = "") -> list[str]:
        if sort not in ("decayed", "raw"):
            raise ValueError("sort must be decayed or raw")
        half_life = 7.0 if sort == "decayed" else 0.0
        return self.store.lessons_for(kind, limit=limit, half_life_days=half_life,
                                      query=query)

    def lessons_with_keys(self, kind: str, limit: int = 3, *, sort: str = "decayed",
                          query: str = "") -> list[tuple[str, str]]:
        if sort not in ("decayed", "raw"):
            raise ValueError("sort must be decayed or raw")
        half_life = 7.0 if sort == "decayed" else 0.0
        return self.store.lessons_with_keys(kind, limit=limit, half_life_days=half_life,
                                            query=query)

    def export_memory(self) -> dict[str, Any]:
        return self.store.export_memory()

    def import_memory(self, data: dict[str, Any]) -> dict[str, int]:
        return self.store.import_memory(data)

    def record_lesson_outcomes(self, keys: list[str], kind: str, success: bool) -> None:
        self.store.record_lesson_outcomes(keys, kind, success)

    def record_episode(self, task_id: str, goal: str, plan: Any, answer: str,
                       usage: dict[str, Any]) -> None:
        kinds = sorted({s.kind for s in getattr(plan, "subtasks", [])})[:10]
        content = json.dumps({
            "goal": goal[:120],
            "planner": getattr(plan, "planner", "unknown"),
            "kinds": kinds,
            "answer": (answer or "")[:120],
            "usage": usage,
        }, ensure_ascii=False)
        if len(content) > 300:
            content = json.dumps({
                "goal": goal[:120],
                "planner": getattr(plan, "planner", "unknown"),
                "kinds": kinds,
                "answer": (answer or "")[:120],
            }, ensure_ascii=False)
        if len(content) > 300:
            content = json.dumps({"goal": goal[:200], "kinds": kinds},
                                 ensure_ascii=False)
        if len(content) > 300:
            content = json.dumps({"goal": goal[:200]}, ensure_ascii=False)
        content = content[:300]
        # Deduplicate identical compressed episode summaries.
        for existing in self.store.list_knowledge("episode", limit=100000):
            if existing.get("content") == content:
                return
        self.store.remember_knowledge(
            "episode", task_id, content,
            source="verified task run", confidence=1.0,
        )

    def add_knowledge(self, kind: str, key: str, content: str, source: str = "user",
                      confidence: float = 0.7, tags: Any = None) -> None:
        if not kind or not key or not content:
            raise ValueError("kind, key and content must not be empty")
        self.store.remember_knowledge(kind, key, content, source=source, confidence=confidence,
                                      tags=tags)

    def search(self, query: str, limit: int = 5) -> list[dict[str, Any]]:
        return self.store.search_knowledge(query, limit=limit)

    def semantic_search(self, query: str, limit: int = 5, adapter: Any = None) -> list[dict[str, Any]]:
        """Rank knowledge entries by an optional local embedding adapter.

        The adapter is optional; when it is ``None`` (or an external adapter cannot be
        imported) a deterministic local hash embedding is used.  The store's lexical
        search remains the fallback if embedding ranking fails.
        """
        try:
            from .embeddings import semantic_rank, try_external_adapter
        except Exception:
            return self.search(query, limit=limit)
        if adapter is None:
            adapter = try_external_adapter("agentlab_embeddings")
        try:
            items = self.store.list_knowledge(limit=100000)
            ranked = semantic_rank(items, query, adapter=adapter)
            return [item for _, item in ranked[:limit]]
        except Exception:
            return self.search(query, limit=limit)

    def cluster_error_patterns(self, kind: str | None = None) -> list[dict[str, Any]]:
        return self.store.cluster_error_patterns(kind=kind)

    def list(self, kind: str | None = None, limit: int = 50,
             min_confidence: float = 0.0, tag: str | None = None) -> list[dict[str, Any]]:
        return self.store.list_knowledge(kind=kind, limit=limit,
                                         min_confidence=min_confidence, tag=tag)

    def delete_knowledge(self, kind: str, key: str, reason: str) -> bool:
        return self.store.delete_knowledge(kind, key, reason)

    def forget(self, kind: str, key: str, reason: str) -> bool:
        """Alias for knowledge deletion with an audited reason."""
        return self.store.delete_knowledge(kind, key, reason)

    def knowledge_conflicts(self, kind: str | None = None,
                            limit: int = 100) -> list[dict[str, Any]]:
        return self.store.list_knowledge_conflicts(kind=kind, limit=limit)

    def knowledge_audit(self, limit: int = 100) -> list[dict[str, Any]]:
        return self.store.list_knowledge_audit(limit=limit)

    def repair_strategy_stats(self) -> list[dict[str, Any]]:
        return self.store.repair_strategy_stats()

    def repair_signature_stats(self) -> list[dict[str, Any]]:
        return self.store.repair_signature_stats()
