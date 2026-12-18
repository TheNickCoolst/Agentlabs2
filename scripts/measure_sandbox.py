#!/usr/bin/env python3
"""Measure R-02 sandbox isolation: probe result, compatibility and latency overhead.

Writes benchmarks/results/sandbox_overhead.json. No network or model access is needed.
"""
from __future__ import annotations

import json
import os
import platform
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agentlab.tools import (  # noqa: E402
    SANDBOX_ISOLATION_ENV, _namespace_isolation_available, run_code_tests, sandbox_isolation,
)

CODE = (
    "def slugify(text):\n"
    "    import re\n"
    "    text = re.sub(r'[^a-z0-9]+', '-', text.lower())\n"
    "    return text.strip('-')\n"
)
TESTS = ['slugify("Hello World!") == "hello-world"']
PROBE = (
    "import json, os, socket\n"
    "out = {}\n"
    "try:\n    open('/agentlab_probe_ro', 'w').write('x')\n    out['root_write'] = 'allowed'\n"
    "except OSError as exc:\n    out['root_write'] = f'blocked:{exc.errno}'\n"
    "try:\n    socket.create_connection(('127.0.0.1', 11434), timeout=1)\n    out['net'] = 'reachable'\n"
    "except OSError as exc:\n    out['net'] = f'blocked:{exc.errno}'\n"
    "open('/tmp/agentlab_probe_rw', 'w').write('x')\n"
    "out['tmp'] = 'writable'\n"
    "out['uid'] = os.getuid()\n"
    "out['pid'] = os.getpid()\n"
    "print('__PROBE__' + json.dumps(out))\n"
)


def main() -> int:
    available = _namespace_isolation_available()
    modes = ["off", "auto"] if available else ["off", "auto", "strict"]
    compatibility = {}
    timings = {}
    for mode in modes:
        os.environ[SANDBOX_ISOLATION_ENV] = mode
        active = sandbox_isolation()
        result = run_code_tests(CODE, TESTS)
        compatibility[mode] = {
            "active_isolation": active, "ok": result.ok, "passed": result.passed,
            "total": result.total, "error": result.error,
        }
        samples: list[float] = []
        for _ in range(15):
            started = time.perf_counter()
            check = run_code_tests(CODE, TESTS)
            samples.append((time.perf_counter() - started) * 1000.0)
            if not check.all_passed:
                raise SystemExit(f"sandbox check failed in mode {mode}: {check.error}")
        timings[mode] = {
            "samples_ms": [round(x, 2) for x in samples],
            "mean_ms": round(statistics.mean(samples), 2),
            "median_ms": round(statistics.median(samples), 2),
            "min_ms": round(min(samples), 2),
            "max_ms": round(max(samples), 2),
        }
    os.environ.pop(SANDBOX_ISOLATION_ENV, None)
    probe_result = None
    if available:
        from agentlab.tools import _run_harness

        proc = _run_harness(PROBE, 5.0, isolate=True)
        lines = [line for line in proc.stdout.splitlines() if line.startswith("__PROBE__")]
        probe_result = {
            "returncode": proc.returncode,
            "data": json.loads(lines[-1][len("__PROBE__"):]) if lines else None,
            "stderr": proc.stderr.strip()[:300],
        }
    process_ms = timings["off"]["median_ms"]
    result = {
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "host": {
            "platform": platform.platform(), "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
        },
        "unshare_available": available,
        "modes": modes,
        "compatibility": compatibility,
        "timings": timings,
        "overhead_vs_process": {
            "median_ratio": round(timings["auto"]["median_ms"] / process_ms, 3),
            "median_delta_ms": round(timings["auto"]["median_ms"] - process_ms, 2),
            "mean_delta_ms": round(timings["auto"]["mean_ms"] - timings["off"]["mean_ms"], 2),
        },
        "isolation_probe": probe_result,
    }
    out = ROOT / "benchmarks" / "results" / "sandbox_overhead.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
