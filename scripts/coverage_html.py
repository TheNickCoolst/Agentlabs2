#!/usr/bin/env python3
"""Generate a dependency-free HTML line coverage report with the stdlib trace module.

Usage:
  python3 scripts/coverage_html.py [--root .] [--source agentlab] [--tests tests]
                                   [--pattern 'test_*.py'] [--out build/coverage_html]
"""
from __future__ import annotations

import argparse
import html
import sys
import trace
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def executable_lines(source: str, filename: str) -> set[int]:
    """Return line numbers that have bytecode in the source or nested code objects."""
    code = compile(source, filename, "exec", dont_inherit=True)
    lines: set[int] = set()
    stack = [code]
    while stack:
        current = stack.pop()
        for _, _, line in current.co_lines():
            if line is not None and line > 0:
                lines.add(line)
        for const in current.co_consts:
            if isinstance(const, types.CodeType):
                stack.append(const)
    return lines


def measure_tests(root: Path, source_dir: Path, tests_dir: Path, pattern: str) -> dict:
    """Run unittest discovery under trace and collect covered lines for source_dir."""
    root = root.resolve()
    source = source_dir.resolve()
    tests = tests_dir.resolve()

    def runner() -> None:
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        loader = unittest.TestLoader()
        suite = loader.discover(start_dir=str(tests), pattern=pattern)
        result = unittest.TestResult()
        suite.run(result)
        if not result.wasSuccessful():
            raise AssertionError(
                f"{len(result.failures)} test failure(s), {len(result.errors)} test error(s)")

    tracer = trace.Trace(count=1, trace=0, ignoredirs=[sys.prefix, sys.exec_prefix])
    tracer.runfunc(runner)
    counts = tracer.results().counts
    covered_by_file: dict[Path, set[int]] = {}
    for (filename, lineno), count in counts.items():
        if count <= 0:
            continue
        path = Path(filename).resolve()
        if path == source or source in path.parents:
            covered_by_file.setdefault(path, set()).add(lineno)
    files: list[dict] = []
    total_executable = 0
    total_covered = 0
    total_missing = 0
    for path in sorted(source.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        executable = executable_lines(text, str(path))
        hit = covered_by_file.get(path, set()) & executable
        missing = sorted(executable - hit)
        total_executable += len(executable)
        total_covered += len(hit)
        total_missing += len(missing)
        files.append({
            "path": path,
            "relative": path.relative_to(root).as_posix(),
            "source": text,
            "executable": executable,
            "covered": hit,
            "missing": missing,
        })
    return {
        "root": root,
        "source": source,
        "files": files,
        "total_executable": total_executable,
        "total_covered": total_covered,
        "total_missing": total_missing,
    }


def _file_page_name(relative: str) -> str:
    return relative.replace("/", "__") + ".html"


def render_report(report: dict, out_dir: Path) -> Path:
    """Write index.html and one HTML page per source file; return the index path."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    total_executable = report["total_executable"]
    total_covered = report["total_covered"]
    total_missing = report["total_missing"]
    percent = 100.0 if not total_executable else 100.0 * total_covered / total_executable
    rows: list[str] = []
    for item in report["files"]:
        page = _file_page_name(item["relative"])
        missing = item["missing"]
        missing_text = ", ".join(str(n) for n in missing) if missing else "none"
        rows.append(
            "<tr>"
            f"<td><a href=\"{html.escape(page)}\">{html.escape(item['relative'])}</a></td>"
            f"<td>{len(item['executable'])}</td>"
            f"<td>{len(item['covered'])}</td>"
            f"<td>{len(missing)}</td>"
            f"<td>{html.escape(missing_text)}</td>"
            "</tr>")
        lines_html: list[str] = []
        source_lines = item["source"].splitlines()
        for lineno, line in enumerate(source_lines, start=1):
            if lineno in missing:
                css = "missing"
            elif lineno in item["executable"]:
                css = "covered"
            else:
                css = "neutral"
            lines_html.append(
                f"<span class=\"line {css}\" id=\"L{lineno}\">"
                f"<span class=\"num\">{lineno:4d}</span> {html.escape(line)}</span>")
        page_html = (
            "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
            f"<title>Coverage: {html.escape(item['relative'])}</title>"
            "<style>body{font-family:monospace;margin:16px}"
            ".line{display:block;white-space:pre}.num{color:#777;display:inline-block;width:4em}"
            ".covered{background:#e8f7e8}.missing{background:#ffe0e0;font-weight:bold}"
            "</style></head><body>"
            f"<h1>{html.escape(item['relative'])}</h1>"
            f"<p>Covered: {len(item['covered'])} / {len(item['executable'])} · "
            f"Missing lines: {html.escape(missing_text)}</p>"
            f"<pre>{''.join(lines_html)}</pre></body></html>\n")
        (out_dir / page).write_text(page_html, encoding="utf-8")
    index_html = (
        "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
        "<title>AgentLab trace coverage</title>"
        "<style>body{font-family:sans-serif;margin:24px}table{border-collapse:collapse}"
        "th,td{border:1px solid #bbb;padding:4px 8px;text-align:left}</style>"
        "</head><body><h1>AgentLab trace coverage</h1>"
        f"<p>Executable lines: {total_executable} · Covered: {total_covered} · "
        f"Missing: {total_missing} · Percent: {percent:.1f}%</p>"
        "<table><thead><tr><th>File</th><th>Executable</th><th>Covered</th>"
        "<th>Missing</th><th>Missing lines</th></tr></thead><tbody>"
        + "".join(rows)
        + "</tbody></table></body></html>\n")
    index = out_dir / "index.html"
    index.write_text(index_html, encoding="utf-8")
    return index


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="coverage_html.py")
    parser.add_argument("--root", default=str(ROOT), help="repository root")
    parser.add_argument("--source", default="agentlab", help="source directory relative to root")
    parser.add_argument("--tests", default="tests", help="tests directory relative to root")
    parser.add_argument("--pattern", default="test_*.py", help="unittest file pattern")
    parser.add_argument("--out", default="build/coverage_html", help="HTML output directory")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    root = Path(args.root).resolve()
    try:
        report = measure_tests(root, root / args.source, root / args.tests, args.pattern)
    except AssertionError as exc:
        print(f"coverage run failed: {exc}", file=sys.stderr)
        return 1
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = root / out_dir
    index = render_report(report, out_dir)
    print(f"coverage html: {index} (executable={report['total_executable']}, "
          f"covered={report['total_covered']}, missing={report['total_missing']})")
    for item in report["files"]:
        if item["missing"]:
            preview = ", ".join(str(n) for n in item["missing"][:20])
            extra = (f" (+{len(item['missing']) - 20} more)"
                     if len(item["missing"]) > 20 else "")
            print(f"  {item['relative']}: missing lines {preview}{extra}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
