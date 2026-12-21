"""Parsing helpers for scheduled queue jobs."""
from __future__ import annotations

import math
from datetime import datetime, timezone


def parse_schedule_time(raw: str) -> float:
    """Parse an ISO-8601 timestamp or epoch seconds into a UTC epoch float."""
    text = str(raw).strip()
    if not text:
        raise ValueError("--at must not be empty")
    try:
        epoch = float(text)
    except ValueError:
        pass
    else:
        if not math.isfinite(epoch):
            raise ValueError("--at epoch must be a finite number")
        if epoch < 0:
            raise ValueError("--at epoch must not be negative")
        return epoch
    iso = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(iso)
    except ValueError as exc:
        raise ValueError(
            f"--at must be an ISO-8601 timestamp or epoch seconds: {raw!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    epoch = parsed.timestamp()
    if epoch < 0:
        raise ValueError("--at must not be before 1970-01-01T00:00:00Z")
    return epoch


def format_schedule_time(epoch: float) -> str:
    """Format an epoch seconds value as a compact UTC timestamp."""
    return datetime.fromtimestamp(float(epoch), tz=timezone.utc).isoformat(
        timespec="seconds").replace("+00:00", "Z")
