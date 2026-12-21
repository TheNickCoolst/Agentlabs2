"""Deterministic reproducibility manifests: hashes for code, corpus and results."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from .corpus import CORPUS

MANIFEST_VERSION = 1


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str | Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def corpus_hash() -> str:
    """Stable hash over the full benchmark corpus (tasks sorted by id)."""
    payload = []
    for task in sorted(CORPUS, key=lambda item: item.id):
        payload.append({
            "id": task.id, "category": task.category, "split": task.split,
            "goal": task.goal, "grading": task.grading, "expected": task.expected,
            "tests": list(task.tests), "tags": list(task.tags),
            "rubric": [dict(check) for check in task.rubric],
        })
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    return sha256_bytes(encoded)


def hash_code_tree(base: str | Path) -> dict[str, str]:
    root = Path(base)
    package = root / "agentlab"
    if not package.is_dir():
        return {}
    hashes: dict[str, str] = {}
    for path in sorted(package.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(root).as_posix()
        hashes[rel] = sha256_file(path)
    return hashes


def build_manifest(base: str | Path, result_paths: list[str | Path] | None = None) -> dict[str, Any]:
    root = Path(base)
    results: dict[str, str] = {}
    for item in result_paths or []:
        path = Path(item)
        if not path.is_absolute():
            path = root / path
        if not path.is_file():
            continue
        key = (path.relative_to(root).as_posix()
               if path.is_relative_to(root) else path.as_posix())
        results[key] = sha256_file(path)
    return {
        "version": MANIFEST_VERSION,
        "code": hash_code_tree(root),
        "corpus": {"sha256": corpus_hash(), "tasks": len(CORPUS)},
        "results": results,
    }


def _resolve_result(root: Path, key: str) -> Path:
    path = Path(key)
    return path if path.is_absolute() else root / path


def check_manifest(manifest: dict[str, Any], base: str | Path) -> dict[str, Any]:
    root = Path(base)
    mismatches: list[dict[str, str]] = []
    expected_code = manifest.get("code") or {}
    actual_code = hash_code_tree(root)
    for rel, expected in sorted(expected_code.items()):
        actual = actual_code.get(rel)
        if actual is None:
            mismatches.append({"kind": "code", "path": rel, "problem": "missing",
                               "expected": str(expected), "actual": ""})
        elif actual != expected:
            mismatches.append({"kind": "code", "path": rel, "problem": "changed",
                               "expected": str(expected), "actual": actual})
    for rel in sorted(set(actual_code) - set(expected_code)):
        mismatches.append({"kind": "code", "path": rel, "problem": "added",
                           "expected": "", "actual": actual_code[rel]})
    corpus_expected = str((manifest.get("corpus") or {}).get("sha256", ""))
    corpus_actual = corpus_hash()
    if corpus_expected != corpus_actual:
        mismatches.append({"kind": "corpus", "path": "corpus", "problem": "changed",
                           "expected": corpus_expected, "actual": corpus_actual})
    for key, expected in sorted((manifest.get("results") or {}).items()):
        path = _resolve_result(root, key)
        if not path.is_file():
            mismatches.append({"kind": "results", "path": key, "problem": "missing",
                               "expected": str(expected), "actual": ""})
            continue
        actual = sha256_file(path)
        if actual != str(expected):
            mismatches.append({"kind": "results", "path": key, "problem": "changed",
                               "expected": str(expected), "actual": actual})
    return {"ok": not mismatches, "mismatches": mismatches,
            "checked": {"code_files": len(actual_code),
                        "corpus_tasks": len(CORPUS),
                        "results": len(manifest.get("results") or {})}}
