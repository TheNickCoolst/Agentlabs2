#!/usr/bin/env python3
"""Measure R-02 sandbox isolation: probe results, compatibility and latency overhead.

Writes benchmarks/results/sandbox_overhead.json. No network or model access is needed.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agentlab.tools import (  # noqa: E402
    SANDBOX_ISOLATION_ENV, _namespace_isolation_available, _run_harness, _seccomp_available,
    run_code_tests, sandbox_isolation,
)

CODE = (
    "def slugify(text):\n"
    "    import re\n"
    "    text = re.sub(r'[^a-z0-9]+', '-', text.lower())\n"
    "    return text.strip('-')\n"
)
TESTS = ['slugify("Hello World!") == "hello-world"']
PROBE_NAMESPACE = (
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
PROBE_HARDENED = (
    "import json, os, socket\n"
    "out = {}\n"
    "status = open('/proc/self/status').read()\n"
    "for line in status.splitlines():\n"
    "    if line.startswith('Seccomp:'):\n"
    "        out['seccomp'] = int(line.split(':')[1])\n"
    "    if line.startswith('Seccomp_filters:'):\n"
    "        out['filters'] = int(line.split(':')[1])\n"
    "try:\n    open('/agentlab_probe_ro', 'w').write('x')\n    out['root_write'] = 'allowed'\n"
    "except OSError as exc:\n    out['root_write'] = f'blocked:{exc.errno}'\n"
    "try:\n    socket.create_connection(('127.0.0.1', 11434), timeout=1)\n    out['net'] = 'reachable'\n"
    "except OSError as exc:\n    out['net'] = f'blocked:{exc.errno}'\n"
    "try:\n    open('/tmp/agentlab_probe_rw', 'w').write('x')\n    out['tmp_write'] = 'allowed'\n"
    "except OSError as exc:\n    out['tmp_write'] = f'blocked:{exc.errno}'\n"
    "try:\n    pid = os.fork()\n    if pid == 0:\n        os._exit(0)\n    os.waitpid(pid, 0)\n"
    "    out['fork'] = 'allowed'\n"
    "except OSError as exc:\n    out['fork'] = f'blocked:{exc.errno}'\n"
    "out['read_open'] = 'allowed' if open('/etc/passwd').read(1) else 'empty'\n"
    "out['uid'] = os.getuid()\n"
    "out['pid'] = os.getpid()\n"
    "print('__PROBE__' + json.dumps(out))\n"
)


def _probe_record(proc) -> dict[str, object]:
    lines = [line for line in proc.stdout.splitlines() if line.startswith("__PROBE__")]
    return {
        "returncode": proc.returncode,
        "data": json.loads(lines[-1][len("__PROBE__"):]) if lines else None,
        "stderr": proc.stderr.strip()[:300],
    }


def _platform_capabilities() -> dict[str, object]:
    container_tools = ("docker", "podman", "bwrap", "runc", "systemd-run", "firejail")
    cgroup_path = ""
    try:
        cgroup_path = Path("/proc/self/cgroup").read_text().splitlines()[0].split("::", 1)[-1]
    except (OSError, IndexError):
        pass
    cgroup_dir = f"/sys/fs/cgroup{cgroup_path}" if cgroup_path else ""
    apparmor_enabled = None
    try:
        apparmor_enabled = Path("/sys/module/apparmor/parameters/enabled").read_text().strip()
    except OSError:
        pass
    apparmor_profile = None
    try:
        apparmor_profile = Path("/proc/self/attr/current").read_text().strip()
    except OSError:
        pass
    return {
        "container_tools_found": [tool for tool in container_tools if shutil.which(tool)],
        "apparmor": {
            "kernel_enabled": apparmor_enabled,
            "parser_found": shutil.which("apparmor_parser") is not None,
            "current_profile": apparmor_profile,
        },
        "cgroup": {
            "v2_mounted": Path("/sys/fs/cgroup/cgroup.controllers").exists(),
            "self_cgroup": cgroup_path,
            "delegated_dir_writable": bool(cgroup_dir) and os.access(cgroup_dir, os.W_OK),
        },
    }


def main() -> int:
    namespace_available = _namespace_isolation_available()
    seccomp_available = _seccomp_available()
    hardened = namespace_available and seccomp_available
    modes = ["off", "auto", "strict"]
    previous_env = os.environ.get(SANDBOX_ISOLATION_ENV)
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
        if mode == "strict" and active != "namespace":
            continue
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
    if previous_env is None:
        os.environ.pop(SANDBOX_ISOLATION_ENV, None)
    else:
        os.environ[SANDBOX_ISOLATION_ENV] = previous_env
    namespace_probe = None
    hardened_probe = None
    if namespace_available:
        namespace_probe = _probe_record(_run_harness(PROBE_NAMESPACE, 5.0, isolate=True, seccomp=False))
    if hardened:
        hardened_probe = _probe_record(_run_harness(PROBE_HARDENED, 5.0, isolate=True))
    process_ms = timings["off"]["median_ms"]
    auto_ms = timings["auto"]["median_ms"]
    auto_namespace = compatibility.get("auto", {}).get("active_isolation") == "namespace"
    overhead = None
    if hardened and auto_namespace:
        overhead = {
            "median_ratio": round(auto_ms / process_ms, 3),
            "median_delta_ms": round(auto_ms - process_ms, 2),
            "mean_delta_ms": round(timings["auto"]["mean_ms"] - timings["off"]["mean_ms"], 2),
        }
    result = {
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "iteration": 10,
        "host": {
            "platform": platform.platform(), "python": platform.python_version(),
            "cpu_count": os.cpu_count(),
        },
        "namespace_available": namespace_available,
        "seccomp_available": seccomp_available,
        "hardened_sandbox_available": hardened,
        "modes": list(compatibility),
        "timed_modes": list(timings),
        "compatibility": compatibility,
        "timings": timings,
        "overhead_vs_process": overhead,
        "isolation_probe_namespace_only": namespace_probe,
        "isolation_probe_hardened": hardened_probe,
        "platform_capabilities": _platform_capabilities(),
    }
    out = ROOT / "benchmarks" / "results" / "sandbox_overhead.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
