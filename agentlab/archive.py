"""JSONL task archive export and roundtrip import with preserved IDs."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .paths import validate_io_path
from .store import Store

MAX_ARCHIVE_BYTES = 20_000_000


def export_task_archive(store: Store, path: str | Path, *, older_than_days: float = 0.0,
                        status: str | None = None) -> dict[str, Any]:
    """Write old or filtered tasks as one JSON object per line; IDs stay intact."""
    records = store.export_task_archive(
        older_than_days=older_than_days, status=status)
    destination = validate_io_path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(record, ensure_ascii=False, sort_keys=True) for record in records]
    text = "\n".join(lines) + ("\n" if lines else "")
    try:
        destination.write_text(text, encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"cannot write archive file: {exc}") from exc
    return {"path": str(destination), "tasks": len(records), "bytes": destination.stat().st_size}


def import_task_archive(store: Store, path: str | Path) -> dict[str, Any]:
    """Read a JSONL task archive and restore tasks, subtasks, attempts and events."""
    source = validate_io_path(path)
    if not source.exists():
        raise ValueError(f"archive file not found: {source}")
    if not source.is_file():
        raise ValueError(f"archive path is not a file: {source}")
    size = source.stat().st_size
    if size > MAX_ARCHIVE_BYTES:
        raise ValueError(
            f"archive file too large ({size} bytes; limit {MAX_ARCHIVE_BYTES}): {source}")
    try:
        raw = source.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ValueError(f"cannot read archive file: {exc}") from exc
    records: list[dict[str, Any]] = []
    for lineno, line in enumerate(raw.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"archive line {lineno}: invalid JSON: {exc.msg}") from exc
        if not isinstance(item, dict):
            raise ValueError(f"archive line {lineno}: expected a JSON object")
        records.append(item)
    if not records:
        raise ValueError("archive file is empty")
    counts = store.import_task_archive(records)
    return {"path": str(source), **counts}
