"""Token estimate calibration helpers (I-75).

The default estimator assumes four characters per token. Given samples of
``(character_count, actual_tokens)`` the factor can be fitted from real usage data.
No factor is fabricated when the input file has no character counts.
"""
from __future__ import annotations

from typing import Any, Iterable

DEFAULT_CHARS_PER_TOKEN = 4.0


def fit_chars_per_token(samples: Iterable[tuple[float, float]]) -> dict[str, Any]:
    pairs = [(float(chars), float(tokens)) for chars, tokens in samples
             if float(chars) > 0 and float(tokens) > 0]
    if not pairs:
        return {"ok": False, "reason": "no valid (chars, tokens) samples", "samples": 0}
    denominator = sum(tokens * tokens for _, tokens in pairs)
    factor = sum(chars * tokens for chars, tokens in pairs) / denominator
    factor = max(1.0, min(10.0, factor))
    return {
        "ok": True,
        "samples": len(pairs),
        "chars_per_token": round(factor, 4),
        "mean_abs_error_default": round(mean_abs_token_error(pairs, DEFAULT_CHARS_PER_TOKEN), 4),
        "mean_abs_error_calibrated": round(mean_abs_token_error(pairs, factor), 4),
    }


def estimate_with_factor(text: str, chars_per_token: float) -> int:
    factor = max(1.0, min(10.0, float(chars_per_token)))
    return max(1, int(round(len(text or "") / factor)))


def mean_abs_token_error(samples: Iterable[tuple[float, float]],
                         chars_per_token: float) -> float:
    pairs = list(samples)
    if not pairs:
        return 0.0
    return sum(abs(chars / chars_per_token - tokens)
               for chars, tokens in pairs) / len(pairs)


def samples_from_online_data(data: dict[str, Any]) -> list[tuple[float, float]]:
    """Extract calibration pairs from explicit samples or enriched online records."""
    samples: list[tuple[float, float]] = []
    for item in data.get("samples") or []:
        if isinstance(item, dict):
            chars = item.get("chars", item.get("prompt_chars"))
            tokens = item.get("tokens", item.get("prompt_tokens"))
            if chars is not None and tokens is not None:
                samples.append((float(chars), float(tokens)))
    for record in data.get("records") or []:
        if not isinstance(record, dict):
            continue
        prompt_chars = record.get("prompt_chars")
        prompt_tokens = record.get("prompt_tokens")
        if prompt_chars and prompt_tokens:
            samples.append((float(prompt_chars), float(prompt_tokens)))
        completion_chars = record.get("completion_chars")
        completion_tokens = record.get("completion_tokens")
        if completion_chars and completion_tokens:
            samples.append((float(completion_chars), float(completion_tokens)))
    return samples
