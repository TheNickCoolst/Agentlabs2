"""R-08: multi-process job claims, crash recovery and idempotent queue execution."""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from agentlab.store import Store

ROOT = Path(__file__).resolve().parents[1]

CLAIM_WORKER = """
import json, sys
from agentlab.store import Store
path, owner, out = sys.argv[1:4]
store = Store(path)
claimed = []
while True:
    job = store.claim_next_job(owner, lease_seconds=30.0)
    if job is None:
        break
    claimed.append(job["id"])
    if not store.update_job(job["id"], "done", owner=owner):
        raise SystemExit(f"lost lease for job {job['id']}")
store.close()
open(out, "w", encoding="utf-8").write(json.dumps(claimed))
"""

CRASH_WORKER = """
import json, sys, time
from agentlab.store import Store
path, owner, out = sys.argv[1:4]
store = Store(path)
job = store.claim_next_job(owner, lease_seconds=1.0)
open(out, "w", encoding="utf-8").write(json.dumps(job["id"] if job else None))
time.sleep(60)
"""


def _wait_for_file(path: Path, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while not path.exists():
        if time.monotonic() > deadline:
            raise AssertionError(f"worker did not write {path}")
        time.sleep(0.05)


class MultiprocessQueueTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = Path(self.tmp.name)
        self.db = self.home / "agentlab.db"
        self.env = os.environ.copy()
        self.env["PYTHONPATH"] = str(ROOT) + os.pathsep + self.env.get("PYTHONPATH", "")

    def tearDown(self):
        self.tmp.cleanup()

    def _run_worker(self, code: str, *args: str) -> subprocess.Popen:
        return subprocess.Popen(
            [sys.executable, "-c", code, *args], cwd=str(ROOT), env=self.env,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        )

    def test_concurrent_processes_claim_each_job_exactly_once(self):
        store = Store(self.db)
        try:
            job_ids = [store.enqueue_job("run", {"goal": f"g{i}"}) for i in range(40)]
        finally:
            store.close()
        out_files = [self.home / f"claims_{i}.json" for i in range(4)]
        procs = [
            self._run_worker(CLAIM_WORKER, str(self.db), f"w{i}", str(out_files[i]))
            for i in range(4)
        ]
        for proc in procs:
            stdout, stderr = proc.communicate(timeout=60)
            self.assertEqual(proc.returncode, 0, f"worker failed: {stderr}\n{stdout}")
        claimed: list[int] = []
        for path in out_files:
            claimed.extend(json.loads(path.read_text(encoding="utf-8")))
        self.assertEqual(sorted(claimed), job_ids)
        self.assertEqual(len(claimed), len(set(claimed)))
        store = Store(self.db)
        try:
            jobs = store.list_jobs(limit=100)
            self.assertEqual(len(jobs), 40)
            self.assertTrue(all(job["status"] == "done" for job in jobs))
            self.assertTrue(all(job["attempts"] == 1 for job in jobs))
            self.assertTrue(all(job["lease_owner"] is None for job in jobs))
        finally:
            store.close()

    def test_sigkill_worker_lease_is_reclaimed_and_stale_writer_rejected(self):
        store = Store(self.db)
        try:
            job_id = store.enqueue_job("run", {"goal": "fragile"})
        finally:
            store.close()
        out_file = self.home / "claimed.json"
        proc = self._run_worker(CRASH_WORKER, str(self.db), "victim", str(out_file))
        try:
            _wait_for_file(out_file)
            self.assertEqual(json.loads(out_file.read_text(encoding="utf-8")), job_id)
            proc.kill()
            proc.wait(timeout=10)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)
            for stream in (proc.stdout, proc.stderr):
                if stream is not None:
                    stream.close()
        store = Store(self.db)
        try:
            running = store.get_job(job_id)
            self.assertEqual(running["status"], "running")
            self.assertEqual(running["lease_owner"], "victim")
            self.assertEqual(store.recover_expired_jobs(now=time.time() + 2.0), 1)
            reclaimed = store.claim_next_job("rescuer", lease_seconds=30.0)
            self.assertEqual(reclaimed["id"], job_id)
            self.assertEqual(reclaimed["attempts"], 2)
            self.assertFalse(store.update_job(job_id, "done", owner="victim"))
            self.assertTrue(store.update_job(job_id, "done", owner="rescuer"))
            self.assertEqual(store.get_job(job_id)["status"], "done")
            events = store.list_job_events(job_id)
            self.assertEqual([event["event_type"] for event in events],
                             ["enqueued", "claimed", "reclaimed", "claimed", "finished"])
            self.assertEqual(events[1]["data"]["owner"], "victim")
            self.assertEqual(events[2]["data"]["previous_owner"], "victim")
            self.assertEqual(events[2]["data"]["outcome"], "queued")
            self.assertEqual(events[2]["data"]["reclaimed_by"], None)
            self.assertEqual(events[3]["data"]["owner"], "rescuer")
            self.assertEqual(events[3]["data"]["attempt"], 2)
            self.assertEqual(events[-1]["data"]["status"], "done")
            self.assertEqual(events[-1]["data"]["owner"], "rescuer")
        finally:
            store.close()

    def test_queue_work_replay_after_crash_does_not_duplicate_task(self):
        code, out, err = self._cli("queue", "add", "--goal", "What is 6 * 7?")
        self.assertEqual(code, 0, err)
        self.assertIn("Queued job 1", out)
        code, out, err = self._cli("queue", "work", "--limit", "1", "--offline-only")
        self.assertEqual(code, 0, err)
        self.assertIn("job 1 done", out)
        # Simulate a crash after the task was created but before the job status was written.
        conn = sqlite3.connect(str(self.db))
        try:
            conn.execute(
                "UPDATE jobs SET status='queued', result_task_id=NULL, lease_owner=NULL, "
                "lease_expires_at=NULL WHERE id=1")
            conn.commit()
        finally:
            conn.close()
        # A duplicate 'queue add' while the job is active must return the same job.
        code, out, err = self._cli("queue", "add", "--goal", "What is 6 * 7?")
        self.assertEqual(code, 0, err)
        self.assertIn("Queued job 1", out)
        code, out, err = self._cli("queue", "work", "--limit", "5", "--offline-only")
        self.assertEqual(code, 0, err)
        self.assertIn("job 1: task job_1 already completed", out)
        conn = sqlite3.connect(str(self.db))
        try:
            tasks = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            job = conn.execute("SELECT status, result_task_id FROM jobs WHERE id=1").fetchone()
        finally:
            conn.close()
        self.assertEqual(tasks, 1)
        self.assertEqual(tuple(job), ("done", "job_1"))

    def test_two_queue_workers_execute_all_jobs_without_duplicate_tasks(self):
        n_jobs = 12
        for i in range(n_jobs):
            code, out, err = self._cli("queue", "add", "--goal", f"What is {i} + 1?")
            self.assertEqual(code, 0, err)
        procs = [
            subprocess.Popen(
                [sys.executable, "-m", "agentlab", "--home", str(self.home), "queue",
                 "work", "--limit", "20", "--offline-only"],
                cwd=str(ROOT), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True,
            )
            for _ in range(2)
        ]
        for proc in procs:
            stdout, stderr = proc.communicate(timeout=90)
            self.assertEqual(proc.returncode, 0, f"{stderr}\n{stdout}")
        conn = sqlite3.connect(str(self.db))
        try:
            task_count = conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]
            done_count = conn.execute(
                "SELECT COUNT(*) FROM jobs WHERE status='done'").fetchone()[0]
            attempts = [row[0] for row in conn.execute("SELECT attempts FROM jobs").fetchall()]
        finally:
            conn.close()
        self.assertEqual(task_count, n_jobs)
        self.assertEqual(done_count, n_jobs)
        self.assertTrue(all(a >= 1 for a in attempts))

    def _cli(self, *args: str) -> tuple[int, str, str]:
        proc = subprocess.run(
            [sys.executable, "-m", "agentlab", "--home", str(self.home), *args],
            cwd=str(ROOT), env=self.env, capture_output=True, text=True, timeout=120,
        )
        return proc.returncode, proc.stdout, proc.stderr


if __name__ == "__main__":
    unittest.main()
