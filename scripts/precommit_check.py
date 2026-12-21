#!/usr/bin/env python3
"""Local pre-commit check: run the test suite and validate SOURCE_CODE.md structure.

Usage:
  python3 scripts/precommit_check.py [--root .] [--tests-dir tests] [--timeout 300]

To use as a git hook:
  ln -sf ../../scripts/precommit_check.py .git/hooks/pre-commit

Exit code 0 means tests passed and SOURCE_CODE.md is present and structurally valid.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_MARKERS = ("# SOURCE_CODE", "## Dateiübersicht", "## Vollständiger Quelltext")
_ROW_RE = re.compile(r"^\| `([^`]+)` \| \d+ \| `([0-9a-f]{64})` \|$", re.M)
_SECTION_RE = re.compile(r"^### `[^`]+`$", re.M)


def check_source_code(root: Path) -> list[str]:
    """Validate the presence and structure of SOURCE_CODE.md without changing it."""
    path = root / "SOURCE_CODE.md"
    if not path.is_file():
        return ["SOURCE_CODE.md is missing"]
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return [f"SOURCE_CODE.md cannot be read: {exc}"]
    errors: list[str] = []
    for marker in _MARKERS:
        if marker not in text:
            errors.append(f"SOURCE_CODE.md missing marker: {marker}")
    if "<<<<<<<" in text:
        errors.append("SOURCE_CODE.md contains a merge conflict marker")
    rows = _ROW_RE.findall(text)
    if not rows:
        errors.append("SOURCE_CODE.md has no valid file overview rows")
    if text and not _SECTION_RE.search(text):
        errors.append("SOURCE_CODE.md has no source sections")
    return errors


def run_tests(root: Path, tests_dir: str, timeout: float) -> list[str]:
    command = [sys.executable, "-m", "unittest", "discover", "-s", tests_dir]
    try:
        proc = subprocess.run(command, cwd=root, capture_output=True, text=True,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return [f"tests timed out after {timeout:.0f}s"]
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        tail = detail.splitlines()[-1] if detail else f"exit code {proc.returncode}"
        return [f"tests failed: {tail}"]
    return []


def run_checks(root: Path, tests_dir: str = "tests", timeout: float = 300.0) -> list[str]:
    errors = check_source_code(root)
    errors.extend(run_tests(root, tests_dir, timeout))
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="precommit_check.py")
    parser.add_argument("--root", default=str(ROOT), help="repository root")
    parser.add_argument("--tests-dir", default="tests", help="tests directory relative to root")
    parser.add_argument("--timeout", type=float, default=300.0, help="test timeout in seconds")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    root = Path(args.root).resolve()
    errors = run_checks(root, args.tests_dir, args.timeout)
    if errors:
        for error in errors:
            print(f"pre-commit: {error}", file=sys.stderr)
        return 1
    print("pre-commit: tests passed and SOURCE_CODE.md is valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
