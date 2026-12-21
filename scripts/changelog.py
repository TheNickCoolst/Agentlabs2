#!/usr/bin/env python3
"""Generate a deterministic Markdown changelog from git commit history.

Usage:
  python3 scripts/changelog.py [--repo .] [--revision HEAD] [--max-count N] [--out CHANGELOG.md]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def read_commits(repo: Path, revision: str = "HEAD", max_count: int | None = None) -> list[dict[str, str]]:
    """Read git commits in reverse chronological history order using stable formatting."""
    command = [
        "git", "-C", str(repo), "log", "--reverse", "--date=short",
        "--pretty=format:%H%x1f%h%x1f%ad%x1f%s%x1f%b%x1e",
    ]
    if max_count is not None:
        command.extend(["--max-count", str(max_count)])
    command.append(revision)
    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"git log failed: {detail}")
    commits: list[dict[str, str]] = []
    for chunk in proc.stdout.split("\x1e"):
        chunk = chunk.strip("\n")
        if not chunk.strip():
            continue
        parts = chunk.split("\x1f")
        if len(parts) < 5:
            raise RuntimeError(f"unexpected git log record: {chunk[:80]!r}")
        full_hash, short_hash, date, subject, body = parts[:5]
        commits.append({
            "hash": full_hash.strip(),
            "short_hash": short_hash.strip(),
            "date": date.strip(),
            "subject": subject.strip(),
            "body": body.strip(),
        })
    return commits


def render_changelog(commits: list[dict[str, str]]) -> str:
    """Render commits as deterministic Markdown (no timestamps or random data)."""
    lines = [
        "# Changelog",
        "",
        "Generated from git commit history; deterministic for the same commit range.",
        "",
    ]
    for commit in commits:
        lines.append(f"## {commit['date']} — `{commit['short_hash']}` — {commit['subject']}")
        lines.append("")
        lines.append(f"- Commit: `{commit['hash']}`")
        if commit["body"]:
            lines.append("")
            lines.append(commit["body"])
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def generate_changelog(repo: Path, revision: str = "HEAD", max_count: int | None = None) -> str:
    return render_changelog(read_commits(repo, revision, max_count))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="changelog.py")
    parser.add_argument("--repo", default=str(ROOT), help="git repository path")
    parser.add_argument("--revision", default="HEAD", help="git revision or range")
    parser.add_argument("--max-count", type=int, default=None, help="maximum commits")
    parser.add_argument("--out", default=None, help="write Markdown to this path")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        commits = read_commits(Path(args.repo).resolve(), args.revision, args.max_count)
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    markdown = render_changelog(commits)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(markdown, encoding="utf-8")
        print(f"changelog written: {path} ({len(commits)} commits)")
    else:
        sys.stdout.write(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
