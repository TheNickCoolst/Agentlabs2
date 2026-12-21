#!/usr/bin/env python3
"""Run a small code task and print the sandbox-verified answer."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentlab import AgentLab  # noqa: E402
from agentlab.types import Policy  # noqa: E402

GOAL = (
    "Write a Python function `def fibonacci(n):` that returns the n-th Fibonacci number "
    "with fibonacci(0) == 0 and fibonacci(1) == 1.\n"
    "Checks:\n"
    "- fibonacci(0) == 0\n"
    "- fibonacci(1) == 1\n"
    "- fibonacci(10) == 55\n"
)


def main() -> int:
    with tempfile.TemporaryDirectory() as home:
        app = AgentLab(home, offline_only=True, policy_override=Policy(explore={}))
        try:
            row = app.run(GOAL)
        finally:
            app.close()
    print(f"status={row['status']}")
    print(row["answer"] or "")
    return 0 if row["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
