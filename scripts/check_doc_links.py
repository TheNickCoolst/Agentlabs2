#!/usr/bin/env python3
"""Check that relative Markdown links in repository docs point to existing files.

Usage:
  python3 scripts/check_doc_links.py [--root .]

Exit code 0 means all relative links resolve; exit code 1 reports dead links.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from urllib.parse import unquote

SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "build", "dist"}
_FENCE_RE = re.compile(r"```.*?```", re.S)
_LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
_SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")


def iter_markdown_files(root: Path) -> list[Path]:
    files = []
    for path in sorted(root.rglob("*.md")):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        files.append(path)
    return files


def extract_links(text: str) -> list[str]:
    links = []
    for match in _LINK_RE.finditer(_FENCE_RE.sub("", text)):
        target = match.group(1).strip()
        if not target or target.startswith("#") or _SCHEME_RE.match(target):
            continue
        if target.startswith("<") and target.endswith(">"):
            target = target[1:-1].strip()
        else:
            target = target.split()[0]
        links.append(target)
    return links


def check_links(root: str | Path) -> dict:
    root_path = Path(root).resolve()
    broken: list[dict[str, str]] = []
    checked = 0
    files = iter_markdown_files(root_path)
    for markdown in files:
        text = markdown.read_text(encoding="utf-8")
        for target in extract_links(text):
            path_part = unquote(target.split("#", 1)[0])
            if not path_part:
                continue
            checked += 1
            destination = (markdown.parent / path_part).resolve()
            if not destination.exists():
                broken.append({
                    "file": markdown.relative_to(root_path).as_posix(),
                    "link": target,
                })
    return {"ok": not broken, "checked": checked, "files": len(files), "broken": broken}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="check_doc_links.py")
    parser.add_argument("--root", default=".", help="repository root")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    report = check_links(args.root)
    if report["ok"]:
        print(f"doc links: ok ({report['checked']} relative links in {report['files']} files)")
        return 0
    print(f"doc links: {len(report['broken'])} broken link(s)")
    for item in report["broken"]:
        print(f"  {item['file']}: {item['link']}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
