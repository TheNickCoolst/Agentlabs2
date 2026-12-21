"""Bounded file watcher that enqueues a run job whenever a goal file changes."""
from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Any, Callable

from .store import Store


def watch_goal_file(store: Store, path: str | Path, *, interval: float = 1.0,
                    max_jobs: int = 0, max_polls: int = 0, timeout: float = 0.0,
                    label: str = "watch",
                    sleep: Callable[[float], None] = time.sleep,
                    monotonic: Callable[[], float] = time.monotonic) -> dict[str, Any]:
    """Poll a goal file and enqueue a deduplicated run job for each change.

    The initial file content is the baseline and does not enqueue a job.
    Bounds: max_jobs > 0 stops after that many queued jobs, max_polls > 0
    stops after that many polls, timeout > 0 stops after that many seconds.
    """
    if interval < 0:
        raise ValueError("interval must not be negative")
    if max_jobs < 0 or max_polls < 0 or timeout < 0:
        raise ValueError("watch bounds must not be negative")
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError(f"watch file not found: {source}")
    try:
        last_digest = hashlib.sha256(source.read_bytes()).hexdigest()
    except OSError as exc:
        raise ValueError(f"cannot read watch file: {exc}") from exc
    started = monotonic()
    polls = 0
    jobs: list[dict[str, Any]] = []
    while True:
        if max_polls and polls >= max_polls:
            break
        if max_jobs and len(jobs) >= max_jobs:
            break
        if timeout and monotonic() - started >= timeout:
            break
        polls += 1
        if polls > 1:
            sleep(float(interval))
            if timeout and monotonic() - started >= timeout:
                break
        try:
            data = source.read_bytes()
        except OSError:
            continue
        digest = hashlib.sha256(data).hexdigest()
        if digest == last_digest:
            continue
        last_digest = digest
        if not data.strip():
            continue
        goal = data.decode("utf-8", errors="replace").strip()
        job_id = store.enqueue_job("run", {"goal": goal}, dedupe=True, label=label)
        jobs.append({"job_id": job_id, "goal": goal, "poll": polls})
    return {"path": str(source), "polls": polls, "jobs": jobs}
