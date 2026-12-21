"""Safe path handling and bounded JSON reads for CLI export/import commands."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MAX_JSON_IMPORT_BYTES = 1_000_000


def validate_io_path(raw: str | Path, *, root: str | Path | None = None) -> Path:
    """Resolve an I/O path and reject '..' traversal and escapes from `root`.

    Without `root`, only parent-traversal segments are rejected. With `root`,
    the resolved path must stay inside that allowed directory (symlinks are
    resolved before the check).
    """
    text = str(raw).strip()
    if not text:
        raise ValueError("path must not be empty")
    candidate = Path(text).expanduser()
    if ".." in candidate.parts:
        raise ValueError(f"path must not contain '..': {raw}")
    resolved = candidate.resolve()
    if root is not None:
        base = Path(root).expanduser().resolve()
        if resolved != base and base not in resolved.parents:
            raise ValueError(f"path escapes allowed directory {base}: {raw}")
    return candidate


def read_json_file(path: str | Path, *, max_bytes: int = MAX_JSON_IMPORT_BYTES,
                   label: str = "import") -> Any:
    """Read a JSON import file, aborting before parsing when it is too large."""
    source = Path(path)
    if not source.exists():
        raise ValueError(f"{label} file not found: {source}")
    if not source.is_file():
        raise ValueError(f"{label} path is not a file: {source}")
    size = source.stat().st_size
    if size > max_bytes:
        raise ValueError(
            f"{label} file too large ({size} bytes; limit {max_bytes}): {source}")
    try:
        raw = source.read_bytes()
    except OSError as exc:
        raise ValueError(f"cannot read {label} file: {exc}") from exc
    if len(raw) > max_bytes:
        raise ValueError(
            f"{label} file too large ({len(raw)} bytes; limit {max_bytes}): {source}")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} must be valid JSON: {exc}") from exc
