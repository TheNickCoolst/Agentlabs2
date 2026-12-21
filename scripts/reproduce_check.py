"""Create or verify a reproducibility manifest (code, corpus and result hashes).

Usage:
  python3 scripts/reproduce_check.py --write [--results file1,file2]
  python3 scripts/reproduce_check.py [--manifest path] [--json]

Exit code 0 means the manifest matches; exit code 1 reports mismatches or a
missing manifest.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agentlab.reproducibility import build_manifest, check_manifest  # noqa: E402

DEFAULT_MANIFEST = "benchmarks/results/reproducibility_manifest.json"
DEFAULT_RESULTS = (
    "benchmarks/results/benchmark.json",
    "benchmarks/results/benchmark_online.json",
)


def main(argv: list[str] | None = None) -> int:
    root = Path(__file__).resolve().parent.parent
    args = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(prog="reproduce_check.py")
    parser.add_argument("--base", default=str(root), help="repository root")
    parser.add_argument("--manifest", default=DEFAULT_MANIFEST)
    parser.add_argument("--results", default=None,
                        help="comma-separated result paths relative to --base")
    parser.add_argument("--write", action="store_true", help="write a fresh manifest")
    parser.add_argument("--json", action="store_true")
    parsed = parser.parse_args(args)
    repo = Path(parsed.base).resolve()
    manifest_path = Path(parsed.manifest)
    if not manifest_path.is_absolute():
        manifest_path = repo / manifest_path
    if parsed.write:
        if parsed.results is not None:
            result_paths = [item.strip() for item in parsed.results.split(",") if item.strip()]
        else:
            result_paths = [item for item in DEFAULT_RESULTS if (repo / item).is_file()]
        manifest = build_manifest(repo, result_paths)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
                                 encoding="utf-8")
        if parsed.json:
            print(json.dumps(manifest, indent=2, ensure_ascii=False))
        else:
            print(f"manifest written: {manifest_path} "
                  f"({len(manifest['code'])} code files, "
                  f"{manifest['corpus']['tasks']} corpus tasks, "
                  f"{len(manifest['results'])} result files)")
        return 0
    if not manifest_path.is_file():
        print(f"manifest not found: {manifest_path} (run with --write first)", file=sys.stderr)
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    report = check_manifest(manifest, repo)
    if parsed.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    elif report["ok"]:
        print(f"reproduce check: ok ({report['checked']['code_files']} code files, "
              f"{report['checked']['corpus_tasks']} corpus tasks, "
              f"{report['checked']['results']} result files)")
    else:
        print(f"reproduce check: {len(report['mismatches'])} mismatch(es)")
        for item in report["mismatches"]:
            print(f"  {item['kind']} {item['path']}: {item['problem']} "
                  f"expected={item['expected'][:12]} actual={item['actual'][:12]}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
