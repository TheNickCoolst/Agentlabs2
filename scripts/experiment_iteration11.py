"""Controlled experiments for Iteration 11 (multi-process queue, leases, idempotency).

Writes measured results to benchmarks/results/iteration11_multiprocess.json.
No hand-entered numbers: every value is computed from an actual run.
"""
from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from agentlab.store import Store

N_JOBS = 16
WORKERS = (1, 2, 4)


def _run_workers(home: Path, count: int) -> tuple[float, list[tuple[int, str, str]]]:
    procs = [
        subprocess.Popen(
            [sys.executable, "-m", "agentlab", "--home", str(home), "queue", "work",
             "--limit", str(N_JOBS + 4), "--offline-only"],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        for _ in range(count)
    ]
    started = time.perf_counter()
    outputs = []
    for proc in procs:
        out, err = proc.communicate(timeout=120)
        outputs.append((proc.returncode, out, err))
    wall_ms = (time.perf_counter() - started) * 1000.0
    return wall_ms, outputs


def run_throughput() -> dict:
    rows = []
    for workers in WORKERS:
        with tempfile.TemporaryDirectory(prefix="agentlab-mp-") as tmp:
            home = Path(tmp)
            store = Store(home / "agentlab.db")
            try:
                for i in range(N_JOBS):
                    store.enqueue_job("run", {"goal": f"What is {i} + 1?"})
            finally:
                store.close()
            wall_ms, outputs = _run_workers(home, workers)
            conn = sqlite3.connect(str(home / "agentlab.db"))
            try:
                task_count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
                done = conn.execute(
                    "SELECT COUNT(*) FROM jobs WHERE status='done'").fetchone()[0]
                failed = conn.execute(
                    "SELECT COUNT(*) FROM jobs WHERE status='failed'").fetchone()[0]
                attempts = [r[0] for r in conn.execute("SELECT attempts FROM jobs")]
            finally:
                conn.close()
            rows.append({
                "workers": workers,
                "jobs": N_JOBS,
                "wall_ms": round(wall_ms, 2),
                "task_count": int(task_count),
                "done_jobs": int(done),
                "failed_jobs": int(failed),
                "duplicate_tasks": int(task_count - N_JOBS),
                "max_attempts": int(max(attempts)) if attempts else 0,
                "worker_exit_codes": [code for code, _, _ in outputs],
                "worker_stderr": [err[:300] for _, _, err in outputs if err.strip()],
            })
    by_workers = {row["workers"]: row for row in rows}
    speedup_2 = round(by_workers[1]["wall_ms"] / by_workers[2]["wall_ms"], 3)
    speedup_4 = round(by_workers[1]["wall_ms"] / by_workers[4]["wall_ms"], 3)
    return {
        "rows": rows,
        "speedup_2_vs_1": speedup_2,
        "speedup_4_vs_1": speedup_4,
        "duplicate_tasks_total": sum(row["duplicate_tasks"] for row in rows),
    }


def run_crash_recovery() -> dict:
    crash_worker = (
        "import json, sys, time\n"
        "from agentlab.store import Store\n"
        "store = Store(sys.argv[1])\n"
        "job = store.claim_next_job('victim', lease_seconds=1.0)\n"
        "open(sys.argv[2], 'w').write(json.dumps(job['id'] if job else None))\n"
        "time.sleep(60)\n"
    )
    with tempfile.TemporaryDirectory(prefix="agentlab-crash-") as tmp:
        home = Path(tmp)
        db = home / "agentlab.db"
        store = Store(db)
        try:
            job_id = store.enqueue_job("run", {"goal": "What is 6 * 7?"})
        finally:
            store.close()
        claimed_path = home / "claimed.json"
        proc = subprocess.Popen(
            [sys.executable, "-c", crash_worker, str(db), str(claimed_path)],
            cwd=str(ROOT), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )
        deadline = time.monotonic() + 10.0
        while not claimed_path.exists():
            if time.monotonic() > deadline:
                proc.kill()
                raise RuntimeError("crash worker did not claim a job")
            time.sleep(0.02)
        proc.kill()
        proc.wait(timeout=10)
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()
        store = Store(db)
        try:
            before = store.get_job(job_id)
            time.sleep(1.1)
            recovered = store.recover_expired_jobs()
            claimed = store.claim_next_job("rescuer", lease_seconds=30.0)
            stale_write = store.update_job(job_id, "done", owner="victim")
            fresh_write = store.update_job(job_id, "done", owner="rescuer")
            final = store.get_job(job_id)
        finally:
            store.close()
    return {
        "job_id": int(job_id),
        "status_after_kill": before["status"],
        "owner_after_kill": before["lease_owner"],
        "recovered_jobs": int(recovered),
        "reclaimed_attempts": int(claimed["attempts"]) if claimed else None,
        "stale_write_accepted": bool(stale_write),
        "fresh_write_accepted": bool(fresh_write),
        "final_status": final["status"],
    }


def run_idempotent_replay() -> dict:
    with tempfile.TemporaryDirectory(prefix="agentlab-replay-") as tmp:
        home = Path(tmp)
        db = home / "agentlab.db"
        store = Store(db)
        try:
            first = store.enqueue_job("run", {"goal": "What is 8 * 9?"}, dedupe=True)
            second = store.enqueue_job("run", {"goal": "What is 8 * 9?"}, dedupe=True)
        finally:
            store.close()
        cmd = [sys.executable, "-m", "agentlab", "--home", str(home), "queue", "work",
               "--limit", "1", "--offline-only"]
        subprocess.run(cmd, cwd=str(ROOT), check=True, capture_output=True, text=True)
        conn = sqlite3.connect(str(db))
        try:
            # Simulate crash after task creation but before job status write.
            conn.execute(
                "UPDATE jobs SET status='queued', result_task_id=NULL, lease_owner=NULL, "
                "lease_expires_at=NULL WHERE id=?", (first,))
            conn.commit()
        finally:
            conn.close()
        proc = subprocess.run(
            [sys.executable, "-m", "agentlab", "--home", str(home), "queue", "work",
             "--limit", "2", "--offline-only"],
            cwd=str(ROOT), check=True, capture_output=True, text=True,
        )
        conn = sqlite3.connect(str(db))
        try:
            task_count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            job = conn.execute(
                "SELECT status, result_task_id FROM jobs WHERE id=?", (first,)).fetchone()
        finally:
            conn.close()
    return {
        "dedupe_same_id": bool(first == second),
        "task_count_after_replay": int(task_count),
        "duplicate_tasks": int(task_count - 1),
        "final_job_status": job[0],
        "final_task_id": job[1],
        "replay_message": proc.stdout.strip()[:300],
    }


def main() -> None:
    result = {
        "iteration": 11,
        "task": "R-08 multi-process queue leases and idempotency",
        "throughput": run_throughput(),
        "crash_recovery": run_crash_recovery(),
        "idempotent_replay": run_idempotent_replay(),
    }
    out = ROOT / "benchmarks" / "results" / "iteration11_multiprocess.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
