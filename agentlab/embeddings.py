"""Optional local embedding adapter with a deterministic, dependency-free fallback.

The adapter is deliberately small and uses only the standard library.  It exists so
that memory search can optionally rank entries by cosine similarity without adding
a mandatory third-party dependency.  When no adapter is configured (or an import
of an external adapter fails) callers fall back to the existing lexical search.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any, Iterable, Protocol, Sequence


class EmbeddingAdapter(Protocol):
    """Minimal interface implemented by local and optional external adapters."""

    def embed(self, text: str) -> list[float]:  # pragma: no cover - protocol
        ...


class LocalHashEmbedding:
    """Deterministic bag-of-character-n-gram embedding.

    The embedding is not semantically rich, but it is stable, offline and free.
    It is good enough to provide a second ranking signal next to lexical search.
    """

    def __init__(self, dimensions: int = 64, ngram: int = 3) -> None:
        if dimensions <= 0:
            raise ValueError("dimensions must be positive")
        if ngram <= 0:
            raise ValueError("ngram must be positive")
        self.dimensions = int(dimensions)
        self.ngram = int(ngram)

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * self.dimensions
        normalized = " ".join((text or "").lower().split())
        if not normalized:
            return vec
        grams: list[str] = []
        padded = f"  {normalized}  "
        for i in range(len(padded) - self.ngram + 1):
            grams.append(padded[i:i + self.ngram])
        for gram in grams:
            digest = hashlib.sha256(gram.encode("utf-8")).digest()
            for offset in range(4):
                index = int.from_bytes(digest[offset * 4:(offset + 1) * 4], "big") % self.dimensions
                sign = 1.0 if (digest[offset + 16] & 1) == 0 else -1.0
                vec[index] += sign
        norm = math.sqrt(sum(value * value for value in vec))
        if norm == 0.0:
            return vec
        return [value / norm for value in vec]


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return dot / (left_norm * right_norm)


def try_external_adapter(name: str) -> EmbeddingAdapter | None:
    """Best-effort loader for an optional external adapter.

    Returns ``None`` when the requested module is unavailable so callers can fall
    back to :class:`LocalHashEmbedding`.
    """
    try:
        module = __import__(name, fromlist=["EmbeddingAdapter"])  # slop-ignore: optional adapter import
    except Exception:
        return None
    factory = getattr(module, "create_adapter", None)
    if callable(factory):
        try:
            return factory()
        except Exception:
            return None
    adapter_cls = getattr(module, "EmbeddingAdapter", None)
    if adapter_cls is not None:
        try:
            return adapter_cls()
        except Exception:
            return None
    return None


def semantic_rank(items: Iterable[dict[str, Any]], query: str,
                  adapter: EmbeddingAdapter | None = None,
                  text_key: str = "content") -> list[tuple[float, dict[str, Any]]]:
    """Rank dictionaries by embedding similarity to ``query``."""
    active = adapter or LocalHashEmbedding()
    query_vec = active.embed(query)
    scored: list[tuple[float, dict[str, Any]]] = []
    for item in items:
        text = str(item.get(text_key, "") or "")
        if item.get("key"):
            text = f"{text} {item.get('key')}"
        score = cosine_similarity(query_vec, active.embed(text))
        scored.append((score, item))
    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("key", ""))))
    return scored