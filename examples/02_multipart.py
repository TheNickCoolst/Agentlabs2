#!/usr/bin/env python3
"""Run a two-part task and compose the verified partial answers."""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agentlab import AgentLab  # noqa: E402
from agentlab.types import Policy  # noqa: E402

GOAL = (
    "Complete all parts.\n"
    "(1) Calculate: 6 * 7.\n"
    '(2) Analyze the text: "Agents verify work."'
)


def main() -> int:
    with tempfile.TemporaryDirectory() as home:
        app = AgentLab(home, offline_only=True, policy_override=Policy(explore={}))
        try:
            row = app.run(GOAL)
        finally:
            app.close()
    print(row["answer"])
    return 0 if row["status"] == "completed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
