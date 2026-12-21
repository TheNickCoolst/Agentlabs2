"""Experiment archive: one validated JSON archive with hypothesis, change and measurement."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

SCHEMA_VERSION = 1
ENTRY_FIELDS = ("iteration", "hypothesis", "change", "metric", "value")


def validate_entry(entry: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(entry, dict):
        return ["entry must be an object"]
    for field in ENTRY_FIELDS:
        if field not in entry:
            errors.append(f"missing field: {field}")
    if "iteration" in entry:
        value = entry["iteration"]
        if isinstance(value, bool) or not isinstance(value, int) or value < 1:
            errors.append("iteration must be a positive integer")
    for field in ("hypothesis", "change", "metric"):
        if field in entry and (not isinstance(entry[field], str) or not entry[field].strip()):
            errors.append(f"{field} must be a non-empty string")
    if "value" in entry:
        value = entry["value"]
        number = isinstance(value, (int, float)) and not isinstance(value, bool)
        text = isinstance(value, str) and bool(value.strip())
        if not (number or text):
            errors.append("value must be a number or a non-empty string")
    if "notes" in entry and not isinstance(entry["notes"], str):
        errors.append("notes must be a string")
    return errors


def validate_archive(data: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(data, dict):
        return ["archive must be an object"]
    if data.get("schema_version") != SCHEMA_VERSION:
        errors.append(f"schema_version must be {SCHEMA_VERSION}")
    entries = data.get("entries")
    if not isinstance(entries, list):
        errors.append("entries must be a list")
        return errors
    seen: set[int] = set()
    for index, entry in enumerate(entries):
        for item in validate_entry(entry):
            errors.append(f"entries[{index}]: {item}")
        if isinstance(entry, dict) and isinstance(entry.get("iteration"), int):
            if entry["iteration"] in seen:
                errors.append(f"entries[{index}]: duplicate iteration {entry['iteration']}")
            seen.add(entry["iteration"])
    return errors


def load_archive(path: str | Path) -> dict[str, Any]:
    source = Path(path)
    if not source.exists():
        return {"schema_version": SCHEMA_VERSION, "entries": []}
    data = json.loads(source.read_text(encoding="utf-8"))
    errors = validate_archive(data)
    if errors:
        raise ValueError("invalid experiment archive: " + "; ".join(errors))
    return data


def save_archive(path: str | Path, archive: dict[str, Any]) -> None:
    errors = validate_archive(archive)
    if errors:
        raise ValueError("invalid experiment archive: " + "; ".join(errors))
    dest = Path(path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(archive, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def add_experiment(path: str | Path, entry: dict[str, Any]) -> dict[str, Any]:
    errors = validate_entry(entry)
    if errors:
        raise ValueError("invalid experiment entry: " + "; ".join(errors))
    archive = load_archive(path)
    archive["entries"].append(dict(entry))
    save_archive(path, archive)
    return archive
