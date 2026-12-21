import tempfile
import unittest
from pathlib import Path

from agentlab.memory import Memory, error_signature
from agentlab.planner import plan_structured
from agentlab.store import Store
from agentlab.types import Policy, Usage


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(Path(self.tmp.name) / "test.db")
        self.memory = Memory(self.store)

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_task_roundtrip_subtasks_and_usage(self):
        plan = plan_structured("What is 2 + 2?")
        usage = Usage(prompt_tokens=12, completion_tokens=3, model_calls=1, tool_calls=1)
        self.store.create_task("t1", "goal with '; DROP TABLE tasks;--", plan, {"x": 1}, usage)
        self.store.create_task("t2", "What is 3 + 3?", plan, {"x": 2}, Usage())
        row = self.store.get_task("t1")
        self.assertEqual(row["status"], "running")
        self.assertEqual(row["usage"]["prompt_tokens"], 12)
        self.assertEqual(row["plan"]["root_id"], "step_1")
        self.assertEqual(len(self.store.list_tasks()), 2)
        self.store.update_subtask("t1", "step_1", "done", result={"answer": "4", "verified": True})
        self.assertEqual(self.store.list_subtasks("t1")[0]["result"]["answer"], "4")
        self.store.update_subtask("t1", "step_1", "pending")
        self.assertIsNone(self.store.list_subtasks("t1")[0]["result"])

    def test_attempt_usage_merge_is_durable(self):
        plan = plan_structured("What is 2 + 2?")
        self.store.create_task("t1", "g", plan, {}, Usage())
        self.store.add_attempt(task_id="t1", subtask_id="planner", role="Planner", model="m",
                               prompt_variant="base", attempt_no=1, prompt_tokens=4,
                               completion_tokens=2, cost_usd=0.01, latency_ms=1.5, verified=True,
                               reward=1.0, output_text="{}")
        self.store.add_attempt(task_id="t1", subtask_id="step_1", role="Quantitative Analyst",
                               model="m", prompt_variant="strict", attempt_no=1, prompt_tokens=10,
                               completion_tokens=5, cost_usd=0.02, latency_ms=2.5, verified=True,
                               reward=1.0, output_text="4")
        merged = self.store.merge_attempt_usage("t1", Usage(agents=2, tool_calls=3,
                                                           model_calls=99, prompt_tokens=999))
        self.assertEqual(merged.model_calls, 2)
        self.assertEqual(merged.prompt_tokens, 14)
        self.assertEqual(merged.completion_tokens, 7)
        self.assertAlmostEqual(merged.cost_usd, 0.03)
        self.assertAlmostEqual(merged.latency_ms, 4.0)
        self.assertEqual(merged.agents, 2)
        self.assertEqual(merged.tool_calls, 3)

    def test_events_are_ordered(self):
        self.store.add_event("t1", "first", {"a": 1})
        self.store.add_event("t1", "second", {"b": 2})
        events = self.store.list_events("t1")
        self.assertEqual([e["type"] for e in events], ["first", "second"])
        self.assertEqual(events[1]["data"], {"b": 2})

    def test_prompt_and_model_stats(self):
        self.store.record_prompt_trial("role", "base", True, 1.0)
        self.store.record_prompt_trial("role", "base", False, 0.0)
        stats = self.store.get_prompt_stats("role")[0]
        self.assertEqual((stats["trials"], stats["successes"], stats["reward_sum"]), (2, 1, 1.0))
        self.store.record_model_trial("m1", "role", True, 0.02, 5.0)
        self.store.record_model_trial("m1", "role", False, 0.01, 7.0)
        model = self.store.get_model_stats("role")[0]
        self.assertEqual((model["trials"], model["successes"]), (2, 1))
        self.assertAlmostEqual(model["total_cost"], 0.03)
        self.assertAlmostEqual(model["total_latency_ms"], 12.0)
        self.assertEqual(model["success_rate"], 0.5)
        self.assertLessEqual(model["ci95_low"], 0.5)
        self.assertGreaterEqual(model["ci95_high"], 0.5)
        self.assertEqual(model, self.store.get_model_stats("role")[0])

    def test_error_memory_and_lessons(self):
        sig1 = error_signature("calculate", "verification", "expected 16, got 0")
        sig2 = error_signature("calculate", "verification", "expected 99, got 0")
        self.assertEqual(sig1, sig2)
        self.assertNotEqual(sig1, error_signature("dataset", "verification", "expected 9, got 0"))
        self.memory.record_failure("t1", "calculate", "verification", "expected 16, got 0")
        self.memory.record_failure("t1", "calculate", "verification", "expected 16, got 0")
        patterns = self.store.list_error_patterns("calculate")
        self.assertEqual(patterns[0]["occurrences"], 2)
        self.assertIn("seen 2x", self.memory.lessons("calculate")[0])
        self.memory.record_recovery("t1", "calculate", sig1, "retry with verifier feedback")
        self.assertEqual(self.store.list_error_patterns("calculate")[0]["fix_hint"],
                         "retry with verifier feedback")
        self.assertTrue(any("Fix:" in item for item in self.memory.lessons("calculate")))
        reflections = self.store.list_reflections(kind="calculate")
        self.assertTrue(any(r["resolution"] for r in reflections))

    def test_lessons_deduplicate_by_signature_and_prefer_latest_fix(self):
        self.memory.record_failure("t1", "calculate", "verification", "expected 16, got 0")
        sig = error_signature("calculate", "verification", "expected 16, got 0")
        self.memory.record_recovery("t1", "calculate", sig, "retry with verifier feedback")
        self.memory.record_recovery("t1", "calculate", sig, "retry with verifier feedback")
        # An unrelated failure without a fix must still be visible as a pitfall.
        self.memory.record_failure("t2", "calculate", "timeout", "execution timed out after 5s")
        sig2 = error_signature("calculate", "timeout", "execution timed out after 5s")
        lessons = self.memory.lessons("calculate", limit=5)
        resolved_matches = [item for item in lessons if f"[{sig}]" in item]
        self.assertEqual(len(resolved_matches), 1)
        self.assertIn("Fix: retry with verifier feedback", resolved_matches[0])
        self.assertNotIn("seen 2x", resolved_matches[0])
        unresolved_matches = [item for item in lessons if f"[{sig2}]" in item]
        self.assertEqual(len(unresolved_matches), 1)
        self.assertIn("seen 1x", unresolved_matches[0])
        self.assertEqual(len(self.memory.lessons("calculate", limit=1)), 1)

    def test_lessons_keep_most_recent_fix_per_signature(self):
        sig = error_signature("dataset", "verification", "expected 9, got 0")
        self.memory.record_failure("t1", "dataset", "verification", "expected 9, got 0")
        self.memory.record_recovery("t1", "dataset", sig, "first fix")
        self.memory.record_recovery("t1", "dataset", sig, "second fix")
        lessons = self.memory.lessons("dataset", limit=3)
        self.assertEqual(len(lessons), 1)
        self.assertIn("Fix: second fix", lessons[0])
        self.assertNotIn("first fix", lessons[0])

    def test_lesson_usefulness_ranks_helpful_above_harmful_and_retires_stale(self):
        sig_a = error_signature("calculate", "verification", "expected 16, got 0")
        sig_b = error_signature("calculate", "verification", "expected 25, got prose")
        self.assertNotEqual(sig_a, sig_b)
        self.memory.record_failure("t1", "calculate", "verification", "expected 16, got 0")
        self.memory.record_recovery("t1", "calculate", sig_a, "helpful fix")
        self.memory.record_failure("t2", "calculate", "verification", "expected 25, got prose")
        self.memory.record_recovery("t2", "calculate", sig_b, "harmful fix")
        with_keys = self.memory.lessons_with_keys("calculate", limit=3)
        self.assertEqual(len(with_keys), 2)
        key_a = next(k for k, text in with_keys if "helpful fix" in text)
        key_b = next(k for k, text in with_keys if "harmful fix" in text)
        self.assertEqual(with_keys[0][0], key_b)  # newer lesson first before any outcome
        for _ in range(3):
            self.memory.record_lesson_outcomes([key_a], "calculate", True)
        for _ in range(4):
            self.memory.record_lesson_outcomes([key_b], "calculate", False)
        ranked = self.memory.lessons_with_keys("calculate", limit=3)
        self.assertEqual(ranked[0][0], key_a)
        self.assertNotIn(key_b, [k for k, _ in ranked])  # retired: 0/4 successes
        self.assertFalse(any("harmful fix" in text for _, text in ranked))
        self.assertEqual(len(ranked), 1)
        stats = {row["lesson_key"]: row for row in self.store.get_lesson_stats("calculate")}
        self.assertEqual((stats[key_a]["injections"], stats[key_a]["successes"]), (3, 3))
        self.assertEqual((stats[key_b]["injections"], stats[key_b]["successes"]), (4, 0))

    def test_knowledge_upsert_and_search(self):
        self.memory.add_knowledge("pattern", "verify", "Always verify arithmetic with a second path.",
                                  source="test", confidence=0.9)
        self.memory.add_knowledge("pattern", "verify", "Always verify arithmetic results.",
                                  source="test2", confidence=0.8)
        rows = self.memory.list("pattern")
        self.assertEqual(len(rows), 1)
        self.assertIn("results", rows[0]["content"])
        hits = self.memory.search("verify arithmetic")
        self.assertEqual(hits[0]["key"], "verify")
        self.assertGreaterEqual(self.store.list_knowledge("pattern")[0]["uses"], 1)
        self.assertEqual(self.memory.search("zzzzz-nothing"), [])
        with self.assertRaises(ValueError):
            self.memory.add_knowledge("", "k", "v")

    def test_knowledge_tags_conflicts_and_audit(self):
        self.memory.add_knowledge("rule", "verify", "Use two independent checks.",
                                  source="test", confidence=0.9,
                                  tags=["Physics", "math", "physics"])
        rows = self.memory.list("rule", tag="MATH")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["tags"], ["physics", "math"])
        self.assertEqual(len(self.memory.list("rule", tag="missing")), 0)
        self.assertEqual(self.memory.search("physics")[0]["key"], "verify")

        self.memory.add_knowledge("rule", "verify", "Use three independent checks.",
                                  source="test", confidence=0.9)
        conflicts = self.memory.knowledge_conflicts(kind="rule")
        self.assertEqual(len(conflicts), 1)
        self.assertEqual(conflicts[0]["old_content"], "Use two independent checks.")
        self.assertEqual(conflicts[0]["new_content"], "Use three independent checks.")
        self.assertEqual(self.memory.list("rule")[0]["tags"], ["physics", "math"])
        self.memory.add_knowledge("rule", "verify", "Use three independent checks.")
        self.assertEqual(len(self.memory.knowledge_conflicts(kind="rule")), 1)

        self.assertTrue(self.memory.delete_knowledge("rule", "verify", "replaced by audit rule"))
        self.assertEqual(self.memory.list("rule"), [])
        audit = self.memory.knowledge_audit()
        self.assertEqual(audit[0]["kind"], "rule")
        self.assertEqual(audit[0]["key"], "verify")
        self.assertEqual(audit[0]["reason"], "replaced by audit rule")
        events = self.store.list_events("knowledge")
        self.assertEqual(events[-1]["type"], "knowledge_deleted")
        self.assertEqual(events[-1]["data"]["key"], "verify")
        self.assertEqual(events[-1]["data"]["reason"], "replaced by audit rule")
        self.assertFalse(self.memory.delete_knowledge("rule", "verify", "already gone"))

    def test_episode_budget_and_repair_strategy_stats(self):
        from agentlab.types import Usage
        plan = plan_structured("What is 2 + 2?")
        self.memory.record_episode("ep-long", "G" * 500, plan, "A" * 500,
                                   {"model_calls": 3, "prompt_tokens": 1234})
        rows = self.memory.list("episode")
        self.assertEqual(len(rows), 1)
        self.assertLessEqual(len(rows[0]["content"]), 300)
        self.assertEqual(rows[0]["content"], rows[0]["content"][:300])

        for task_id, status, strategy in (("ta", "completed", "split"),
                                          ("tb", "completed", "split"),
                                          ("tc", "failed", "reclassify")):
            self.store.create_task(task_id, "goal", plan, {}, Usage())
            self.store.update_task(task_id, status=status)
            self.store.add_event(task_id, "plan_repaired", {"strategy": strategy})
        stats = {row["strategy"]: row for row in self.store.repair_strategy_stats()}
        self.assertEqual(stats["split"]["repairs"], 2)
        self.assertEqual(stats["split"]["successes"], 2)
        self.assertEqual(stats["split"]["success_rate"], 1.0)
        self.assertEqual(stats["reclassify"]["repairs"], 1)
        self.assertEqual(stats["reclassify"]["successes"], 0)
        self.assertEqual(stats["reclassify"]["success_rate"], 0.0)

    def test_policy_meta_and_experiments(self):
        self.assertIsNone(self.store.get_active_policy())
        policy = Policy(explore={"code": 3}, prompt_strategy="fixed_base")
        self.store.set_active_policy(policy)
        self.assertEqual(self.store.get_active_policy(), policy)
        exp_id = self.store.add_experiment(
            name="x", candidate={"explore": {}, "prompt_strategy": "ucb"},
            baseline_policy=policy.to_dict(), baseline_metrics={"mean_quality": 1.0},
            candidate_metrics=None, adopted=False, reason="nope",
        )
        self.assertEqual(exp_id, 1)
        rows = self.store.list_experiments()
        self.assertEqual(rows[0]["name"], "x")
        self.assertFalse(rows[0]["adopted"])
        self.assertEqual(rows[0]["candidate_metrics"], {})

    def test_jobs_queue_lifecycle(self):
        job1 = self.store.enqueue_job("run", {"goal": "What is 2 + 2?"})
        job2 = self.store.enqueue_job("resume", {"task_id": "t1"})
        self.assertEqual(job1, 1)
        job = self.store.next_queued_job()
        self.assertEqual(job["id"], job1)
        self.store.update_job(job1, "running")
        self.store.update_job(job1, "done", result_task_id="t1")
        self.assertEqual(self.store.get_job(job1)["status"], "done")
        self.assertEqual(self.store.get_job(job1)["result_task_id"], "t1")
        self.assertTrue(self.store.has_queued_resume("t1"))
        self.store.update_job(job2, "running")
        self.assertFalse(self.store.has_queued_resume("t1"))
        self.assertEqual(len(self.store.list_jobs()), 2)
        with self.assertRaises(ValueError):
            self.store.enqueue_job("shell", {})

    def test_job_leases_are_exclusive_reclaimed_and_fence_stale_writes(self):
        j1 = self.store.enqueue_job("run", {"goal": "a"})
        j2 = self.store.enqueue_job("run", {"goal": "b"})
        first = self.store.claim_next_job("w1", lease_seconds=10.0, now=1000.0)
        self.assertEqual(first["id"], j1)
        self.assertEqual(first["status"], "running")
        self.assertEqual(first["lease_owner"], "w1")
        self.assertEqual(first["attempts"], 1)
        second = self.store.claim_next_job("w2", lease_seconds=10.0, now=1000.5)
        self.assertEqual(second["id"], j2)
        self.assertIsNone(self.store.claim_next_job("w3", lease_seconds=10.0, now=1001.0))
        # Only the lease holder can renew or finish a running job.
        self.assertTrue(self.store.heartbeat_job(j1, "w1", lease_seconds=10.0, now=1005.0))
        self.assertFalse(self.store.heartbeat_job(j1, "w2", lease_seconds=10.0, now=1005.0))
        self.assertFalse(self.store.update_job(j1, "done", owner="w2"))
        # j2 expired at 1010.5; j1 was renewed to 1015.0.
        self.assertEqual(self.store.recover_expired_jobs(now=1014.0), 1)
        self.assertEqual(self.store.get_job(j2)["status"], "queued")
        self.assertIsNone(self.store.get_job(j2)["lease_owner"])
        reclaimed = self.store.claim_next_job("w3", lease_seconds=10.0, now=1014.0)
        self.assertEqual(reclaimed["id"], j2)
        self.assertEqual(reclaimed["attempts"], 2)
        self.assertFalse(self.store.update_job(j2, "done", owner="w2"))
        self.assertTrue(self.store.update_job(j2, "done", owner="w3"))
        self.assertEqual(self.store.get_job(j2)["status"], "done")
        self.assertIsNone(self.store.get_job(j2)["lease_owner"])
        # Later the first worker's job also expires and is claimed again.
        self.assertEqual(self.store.recover_expired_jobs(now=1016.0), 1)
        again = self.store.claim_next_job("w2", lease_seconds=10.0, now=1016.0)
        self.assertEqual(again["id"], j1)
        self.assertEqual(again["attempts"], 2)
        self.assertFalse(self.store.update_job(j1, "failed", owner="w1"))
        self.assertTrue(self.store.update_job(j1, "failed", error="boom", owner="w2"))

    def test_enqueue_dedupe_is_atomic_and_scoped_to_active_jobs(self):
        first = self.store.enqueue_job("run", {"goal": "same"}, dedupe=True)
        second = self.store.enqueue_job("run", {"goal": "same"}, dedupe=True)
        other = self.store.enqueue_job("run", {"goal": "other"}, dedupe=True)
        self.assertEqual(first, second)
        self.assertNotEqual(first, other)
        job = self.store.claim_next_job("w1", lease_seconds=30.0)
        self.assertEqual(job["id"], first)
        # A running job still deduplicates queued duplicates.
        self.assertEqual(self.store.enqueue_job("run", {"goal": "same"}, dedupe=True), first)
        self.assertTrue(self.store.update_job(first, "done", owner="w1"))
        fresh = self.store.enqueue_job("run", {"goal": "same"}, dedupe=True)
        self.assertNotEqual(fresh, first)
        # Without dedupe every call creates a new job.
        a = self.store.enqueue_job("run", {"goal": "repeat"})
        b = self.store.enqueue_job("run", {"goal": "repeat"})
        self.assertNotEqual(a, b)
        with self.assertRaises(ValueError):
            self.store.claim_next_job("")
        with self.assertRaises(ValueError):
            self.store.claim_next_job("w1", lease_seconds=0)

    def test_schema_version_and_old_jobs_migration(self):
        self.assertEqual(self.store.schema_version(), 8)
        import sqlite3
        old_path = Path(self.tmp.name) / "old.db"
        conn = sqlite3.connect(str(old_path))
        try:
            conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            conn.execute(
                "CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, "
                "payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued', "
                "result_task_id TEXT, error TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
            conn.commit()
        finally:
            conn.close()
        migrated = Store(old_path)
        try:
            self.assertEqual(migrated.schema_version(), 8)
            job_id = migrated.enqueue_job("run", {"goal": "after migration"}, label="migrated")
            claimed = migrated.claim_next_job("w1", lease_seconds=10.0)
            self.assertEqual(claimed["id"], job_id)
            self.assertEqual(claimed["attempts"], 1)
            self.assertEqual(claimed["label"], "migrated")
            self.assertFalse(migrated.is_cancel_requested(job_id))
        finally:
            migrated.close()

    def test_old_attempts_table_migrates_estimator_and_char_columns(self):
        import sqlite3
        old_path = Path(self.tmp.name) / "old_attempts.db"
        conn = sqlite3.connect(str(old_path))
        try:
            conn.execute(
                "CREATE TABLE attempts (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                "task_id TEXT NOT NULL, subtask_id TEXT NOT NULL, role TEXT NOT NULL, "
                "model TEXT NOT NULL, prompt_variant TEXT NOT NULL, attempt_no INTEGER NOT NULL, "
                "prompt_tokens INTEGER NOT NULL DEFAULT 0, "
                "completion_tokens INTEGER NOT NULL DEFAULT 0, cost_usd REAL NOT NULL DEFAULT 0, "
                "latency_ms REAL NOT NULL DEFAULT 0, verified INTEGER NOT NULL DEFAULT 0, "
                "reward REAL NOT NULL DEFAULT 0, error TEXT, output_text TEXT, "
                "created_at TEXT NOT NULL)")
            conn.execute(
                "INSERT INTO attempts(task_id,subtask_id,role,model,prompt_variant,attempt_no,"
                "prompt_tokens,completion_tokens,verified,reward,created_at) "
                "VALUES('old','s1','r','m','base',1,10,5,1,1.0,'2026-01-01T00:00:00+00:00')")
            conn.commit()
        finally:
            conn.close()
        migrated = Store(old_path)
        try:
            rows = migrated.list_attempts("old")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["estimator_version"], "legacy-v0")
            self.assertEqual(rows[0]["prompt_chars"], 0)
            self.assertEqual(rows[0]["seed"], 0)
            self.assertEqual(rows[0]["seed_origin"], "legacy")
            migrated.add_attempt(
                task_id="new", subtask_id="s1", role="r", model="m", prompt_variant="base",
                attempt_no=1, prompt_tokens=10, completion_tokens=5, cost_usd=0.0,
                latency_ms=1.0, verified=True, reward=1.0, prompt_chars=40,
                completion_chars=20, estimator_version="provider-usage",
                seed=123456, seed_origin="task_seed=1;task_id=new;subtask_id=s1",
            )
            new_row = migrated.list_attempts("new")[0]
            self.assertEqual(new_row["estimator_version"], "provider-usage")
            self.assertEqual((new_row["prompt_chars"], new_row["completion_chars"]), (40, 20))
            self.assertEqual(new_row["seed"], 123456)
            self.assertEqual(new_row["seed_origin"], "task_seed=1;task_id=new;subtask_id=s1")
        finally:
            migrated.close()

    def test_cancel_running_job_is_cooperative_and_expired_cancel_is_terminal(self):
        job_id = self.store.enqueue_job("run", {"goal": "long task"})
        claimed = self.store.claim_next_job("w1", lease_seconds=10.0, now=1000.0)
        self.assertEqual(claimed["id"], job_id)
        requested = self.store.cancel_job(job_id)
        self.assertEqual(requested["status"], "running")
        self.assertEqual(requested["cancel_requested"], 1)
        self.assertTrue(self.store.is_cancel_requested(job_id))
        # A crashed worker loses the job; the cancel flag becomes terminal instead of requeue.
        self.assertEqual(self.store.recover_expired_jobs(now=1011.0), 0)
        final_job = self.store.get_job(job_id)
        self.assertEqual(final_job["status"], "cancelled")
        self.assertEqual(final_job["error"], "cancelled by user")
        self.assertFalse(self.store.is_cancel_requested(job_id))
        with self.assertRaises(ValueError):
            self.store.cancel_job(job_id)

    def test_purge_jobs_only_deletes_matching_old_status(self):
        from datetime import datetime, timezone
        done_id = self.store.enqueue_job("run", {"goal": "done"})
        self.store.claim_next_job("w1", lease_seconds=30.0)
        self.assertTrue(self.store.update_job(done_id, "done", owner="w1"))
        cancelled_id = self.store.enqueue_job("run", {"goal": "cancel"})
        self.store.cancel_job(cancelled_id)
        future = datetime(2030, 1, 1, tzinfo=timezone.utc)
        self.assertEqual(self.store.purge_jobs(status="cancelled", older_than_days=7,
                                               dry_run=True, now=future), 1)
        self.assertEqual(len(self.store.list_jobs()), 2)
        self.assertEqual(self.store.purge_jobs(status="cancelled", older_than_days=7,
                                               now=future), 1)
        self.assertEqual([job["id"] for job in self.store.list_jobs()], [done_id])
        with self.assertRaises(ValueError):
            self.store.purge_jobs(status="running")
        with self.assertRaises(ValueError):
            self.store.purge_jobs(status="done", older_than_days=-1)

    def test_daily_cost_sums_only_matching_utc_day(self):
        self.store.add_attempt(task_id="t1", subtask_id="s1", role="r", model="m",
                               prompt_variant="base", attempt_no=1, prompt_tokens=1,
                               completion_tokens=1, cost_usd=0.02, latency_ms=1.0,
                               verified=True, reward=1.0)
        self.store.add_attempt(task_id="t2", subtask_id="s1", role="r", model="m",
                               prompt_variant="base", attempt_no=1, prompt_tokens=1,
                               completion_tokens=1, cost_usd=0.03, latency_ms=1.0,
                               verified=True, reward=1.0)
        self.assertAlmostEqual(self.store.daily_cost_usd(), 0.05)
        self.assertEqual(self.store.daily_cost_usd("1999-01-01"), 0.0)

    def test_lessons_temporal_decay_prefers_fresh_moderate_lesson(self):
        from datetime import datetime, timezone
        sig_old = error_signature("calculate", "verification", "old error")
        self.memory.record_failure("t-old", "calculate", "verification", "old error")
        self.memory.record_recovery("t-old", "calculate", sig_old, "Old proven fix")
        sig_fresh = error_signature("calculate", "verification", "fresh error")
        self.memory.record_failure("t-fresh", "calculate", "verification", "fresh error")
        self.memory.record_recovery("t-fresh", "calculate", sig_fresh, "Fresh moderate fix")
        now = datetime(2026, 12, 20, tzinfo=timezone.utc)
        old_key = next(k for k, text in self.store.lessons_with_keys(
            "calculate", limit=5, half_life_days=0, now=now) if "Old proven fix" in text)
        fresh_key = next(k for k, text in self.store.lessons_with_keys(
            "calculate", limit=5, half_life_days=0, now=now) if "Fresh moderate fix" in text)
        for _ in range(10):
            self.store.record_lesson_outcomes([old_key], "calculate", True)
        for _ in range(3):
            self.store.record_lesson_outcomes([fresh_key], "calculate", True)
            self.store.record_lesson_outcomes([fresh_key], "calculate", False)
        old_id = int(old_key.split(":", 1)[1])
        fresh_id = int(fresh_key.split(":", 1)[1])
        self.store._conn.execute(
            "UPDATE lesson_stats SET last_used=? WHERE lesson_key=?",
            ("2026-10-21T00:00:00+00:00", old_key))
        self.store._conn.execute(
            "UPDATE reflections SET created_at=? WHERE id=?",
            ("2026-10-21T00:00:00+00:00", old_id))
        self.store._conn.execute(
            "UPDATE lesson_stats SET last_used=? WHERE lesson_key=?",
            ("2026-12-19T00:00:00+00:00", fresh_key))
        self.store._conn.execute(
            "UPDATE reflections SET created_at=? WHERE id=?",
            ("2026-12-19T00:00:00+00:00", fresh_id))
        self.store._conn.commit()
        no_decay = [k for k, _ in self.store.lessons_with_keys(
            "calculate", limit=2, half_life_days=0, now=now)]
        decayed = [k for k, _ in self.store.lessons_with_keys(
            "calculate", limit=2, half_life_days=7, now=now)]
        self.assertEqual(no_decay[0], old_key)
        self.assertEqual(decayed[0], fresh_key)

    def test_task_filters_job_sort_usage_summary_and_knowledge_threshold(self):
        plan = plan_structured("What is 2 + 2?")
        self.store.create_task("t1", "alpha%done", plan, {}, Usage())
        self.store.update_task("t1", status="completed")
        self.store.create_task("t2", "alphaXXdone", plan, {}, Usage())
        self.store.update_task("t2", status="failed")
        self.store.create_task("t3", "beta_under", plan, {}, Usage())
        self.assertEqual([t["id"] for t in self.store.list_tasks(status="failed")], ["t2"])
        self.assertEqual([t["id"] for t in self.store.list_tasks(search="ALPHA%done")], ["t1"])
        self.assertEqual([t["id"] for t in self.store.list_tasks(search="beta_under")], ["t3"])
        self.assertEqual(self.store.list_tasks(search="%_"), [])

        self.store.add_attempt(task_id="t1", subtask_id="s1", role="r", model="m1",
                               prompt_variant="base", attempt_no=1, prompt_tokens=10,
                               completion_tokens=5, cost_usd=0.02, latency_ms=2.0,
                               verified=True, reward=1.0)
        self.store.add_attempt(task_id="t1", subtask_id="s1", role="r", model="m2",
                               prompt_variant="base", attempt_no=2, prompt_tokens=4,
                               completion_tokens=1, cost_usd=0.03, latency_ms=3.0,
                               verified=False, reward=0.0)
        usage = self.store.usage_summary()
        self.assertEqual(usage["attempts"], 2)
        self.assertEqual(usage["verified_attempts"], 1)
        self.assertEqual(usage["total_tokens"], 20)
        self.assertAlmostEqual(usage["cost_usd"], 0.05)
        self.assertEqual(sum(row["attempts"] for row in usage["by_day"]), 2)
        self.assertEqual({row["model"] for row in usage["by_model"]}, {"m1", "m2"})
        self.assertEqual(len(self.store.usage_summary(days=1)["by_day"]), 1)
        with self.assertRaises(ValueError):
            self.store.usage_summary(days=0)

        j1 = self.store.enqueue_job("run", {"goal": "one"})
        j2 = self.store.enqueue_job("run", {"goal": "two"})
        j3 = self.store.enqueue_job("run", {"goal": "three"})
        self.store.claim_next_job("w1", lease_seconds=1.0, now=1000.0)
        self.store.claim_next_job("w2", lease_seconds=1.0, now=1000.0)
        self.store.recover_expired_jobs(now=1010.0)
        self.store.claim_next_job("w3", lease_seconds=30.0, now=1010.0)
        self.assertEqual([j["id"] for j in self.store.list_jobs(sort="attempts")][0], j1)
        self.assertEqual(self.store.list_jobs(sort="id")[0]["id"], j3)
        self.assertEqual({j["id"] for j in self.store.list_jobs(sort="updated")}, {j1, j2, j3})
        with self.assertRaises(ValueError):
            self.store.list_jobs(sort="bad")

        self.store.remember_knowledge("rule", "high", "trusted", confidence=0.9)
        self.store.remember_knowledge("rule", "low", "weak", confidence=0.4)
        rows = self.store.list_knowledge(kind="rule", min_confidence=0.5)
        self.assertEqual([row["key"] for row in rows], ["high"])
        with self.assertRaises(ValueError):
            self.store.list_knowledge(min_confidence=1.1)

    def test_job_label_filter_daily_stats_batch_retry_and_cancel(self):
        j1 = self.store.enqueue_job("run", {"goal": "one"}, label="alpha")
        j2 = self.store.enqueue_job("run", {"goal": "two"}, label="beta")
        j3 = self.store.enqueue_job("run", {"goal": "three"})
        j4 = self.store.enqueue_job("run", {"goal": "four"}, label="alpha")
        self.assertTrue(self.store.update_job(j2, "failed", error="boom"))
        self.assertTrue(self.store.update_job(j3, "failed"))
        self.assertEqual([j["id"] for j in self.store.list_jobs(label="alpha")], [j4, j1])
        self.assertEqual([j["id"] for j in self.store.list_jobs(label="beta")], [j2])
        self.assertEqual([j["id"] for j in self.store.list_jobs(has_error=True)], [j2])
        claimed = self.store.claim_next_job("w1", lease_seconds=30.0, now=1000.0)
        self.assertEqual(claimed["id"], j1)
        stats = self.store.job_stats(now=1000.0)
        self.assertEqual(sum(row["count"] for row in stats["by_day"]), 4)
        self.assertEqual(stats["by_label"], {"alpha": 2, "beta": 1})
        self.assertEqual([j["id"] for j in self.store.list_jobs(has_error=True)], [j2])
        self.assertEqual(self.store.retry_failed_jobs(dry_run=True), 2)
        self.assertEqual(self.store.get_job(j2)["status"], "failed")
        self.assertEqual(self.store.retry_failed_jobs(), 2)
        self.assertEqual(self.store.get_job(j2)["status"], "queued")
        self.assertIsNone(self.store.get_job(j2)["error"])
        self.assertEqual(self.store.cancel_queued_jobs(), 3)
        self.assertEqual(self.store.get_job(j1)["status"], "running")
        for job_id in (j2, j3, j4):
            self.assertEqual(self.store.get_job(job_id)["status"], "cancelled")
        with self.assertRaises(ValueError):
            self.store.claim_next_job("w2", lease_seconds=0)

    def test_sql_injection_in_values_is_inert(self):
        evil = "x'); DROP TABLE tasks; --"
        self.store.remember_knowledge("test", evil, evil, source=evil)
        self.memory.record_failure("t1", "calculate", "verification", evil)
        self.store.create_task("t-evil", evil, plan_structured("What is 1 + 1?"), {}, Usage())
        self.assertIsNotNone(self.store.get_task("t-evil"))
        self.assertEqual(len(self.store.list_tasks()), 1)
        self.assertEqual(self.store.list_knowledge("test")[0]["key"], evil)

    def test_cluster_error_patterns_groups_similar_signatures(self):
        self.memory.record_failure("t1", "calculate", "verification", "expected 2 got 3")
        self.memory.record_failure("t2", "calculate", "verification", "expected 5 got 7")
        clusters = self.store.cluster_error_patterns(kind="calculate")
        self.assertTrue(clusters)
        self.assertGreaterEqual(clusters[0]["count"], 1)

    def test_rename_and_delete_unknown_task(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "agentlab.db")
            try:
                self.assertIsNone(store.rename_task("missing", new_id="new"))
                self.assertIsNone(store.delete_task("missing"))
                with self.assertRaises(ValueError):
                    store.rename_task("missing", new_id="   ")
            finally:
                store.close()

    def test_store_busy_timeout_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "agentlab.db", busy_timeout_ms=1000)
            try:
                self.assertEqual(store.busy_timeout_ms, 1000)
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
