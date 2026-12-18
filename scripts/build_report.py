#!/usr/bin/env python3
"""Generate SOURCE_CODE.md: a complete, hash-verified listing of project source code."""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE_GLOBS = (
    "agentlab/*.py",
    "tests/*.py",
    "scripts/*.py",
    "pyproject.toml",
    "README.md",
)
LANG = {".py": "python", ".toml": "toml", ".md": "markdown"}


def collect() -> list[Path]:
    files: list[Path] = []
    for pattern in INCLUDE_GLOBS:
        files.extend(sorted(ROOT.glob(pattern)))
    seen: set[Path] = set()
    unique: list[Path] = []
    for path in files:
        if path.is_file() and path not in seen and path.name != "SOURCE_CODE.md":
            seen.add(path)
            unique.append(path)
    return unique


def main() -> int:
    files = collect()
    total_lines = 0
    total_bytes = 0
    entries = []
    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        data = path.read_bytes()
        text = data.decode("utf-8")
        lines = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
        total_lines += lines
        total_bytes += len(data)
        entries.append((rel, hashlib.sha256(data).hexdigest(), lines, text))
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out: list[str] = []
    out.append("# SOURCE_CODE")
    out.append("")
    out.append("Vollständige Quellcode-Anlage zu AgentLab 0.1.0, automatisch erzeugt mit "
               "`python3 scripts/build_report.py`. Keine manuellen Auslassungen.")
    out.append("")
    out.append(f"- Erzeugt: {stamp}")
    out.append(f"- Dateien: {len(entries)}; Zeilen: {total_lines}; Bytes: {total_bytes}")
    out.append("- Umfang: Paket `agentlab/`, Tests `tests/`, dieses Skript, `pyproject.toml`, `README.md`.")
    out.append("- Nicht enthalten: generierte Berichte (`BENCHMARKS.md`, `REPORT.md`), Gedächtnisdateien, "
               "Benchmark-Rohdaten (JSON), Wheel-Artefakte.")
    out.append("")
    out.append("## Dateiübersicht")
    out.append("")
    out.append("| Datei | Zeilen | SHA-256 |")
    out.append("|---|---:|---|")
    for rel, digest, lines, _ in entries:
        out.append(f"| `{rel}` | {lines} | `{digest}` |")
    out.append("")
    out.append("## Vollständiger Quelltext")
    out.append("")
    for rel, digest, lines, text in entries:
        lang = LANG.get(Path(rel).suffix, "")
        fence = "```" + lang
        out.append(f"### `{rel}`")
        out.append("")
        out.append(f"Zeilen: {lines} · SHA-256: `{digest}`")
        out.append("")
        body = text.rstrip("\n")
        # Avoid a fenced block ending early if source contains a triple-backtick line.
        safe_fence = fence if "```" not in body.split("\n") else "````" + lang
        out.append(safe_fence)
        out.append(body)
        out.append("````" if safe_fence.startswith("````") else "```")
        out.append("")
    (ROOT / "SOURCE_CODE.md").write_text("\n".join(out), encoding="utf-8")
    print(f"Wrote SOURCE_CODE.md: {len(entries)} files, {total_lines} lines, {total_bytes} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
