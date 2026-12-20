"""Trusted child entry point for isolated policy evaluation. Run with python -I."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--policy", required=True)
    parser.add_argument("--split", default="dev")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--baseline-policy", default=None,
                        help="optional baseline policy evaluated interleaved with the candidate")
    parser.add_argument("--result", required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(Path(args.project_root).resolve()))
    from agentlab.benchmarks import SystemSpec, evaluate_system, summarize_records
    from agentlab.corpus import tasks_for_split
    from agentlab.types import Policy

    try:
        policy = Policy.from_dict(json.loads(Path(args.policy).read_text(encoding="utf-8"))).validate()
        tasks = tasks_for_split(args.split)
        if not tasks:
            raise ValueError(f"no tasks for split {args.split!r}")
        if args.baseline_policy:
            baseline = Policy.from_dict(
                json.loads(Path(args.baseline_policy).read_text(encoding="utf-8"))).validate()
            candidate_records = []
            baseline_records = []
            for repeat in range(args.repeats):
                # Alternate order each block so slow drift or warm-up affects both policies equally.
                order = ("candidate", "baseline") if repeat % 2 == 0 else ("baseline", "candidate")
                for label in order:
                    active = policy if label == "candidate" else baseline
                    system = SystemSpec(name=label, kind="agentlab", policy=active, parallel=4)
                    records = evaluate_system(system, tasks, seed=args.seed + repeat, repeats=1)
                    (candidate_records if label == "candidate" else baseline_records).extend(records)
            payload = {
                "policy": policy.to_dict(), "summary": summarize_records(candidate_records),
                "baseline_policy": baseline.to_dict(),
                "baseline_summary": summarize_records(baseline_records), "tasks": len(tasks),
            }
        else:
            system = SystemSpec(name="candidate", kind="agentlab", policy=policy, parallel=4)
            records = evaluate_system(system, tasks, seed=args.seed, repeats=args.repeats)
            summary = summarize_records(records)
            payload = {"policy": policy.to_dict(), "summary": summary, "tasks": len(tasks)}
        Path(args.result).write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        return 0
    except Exception as exc:
        Path(args.result).write_text(
            json.dumps({"error": f"{type(exc).__name__}: {exc}"}), encoding="utf-8")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
