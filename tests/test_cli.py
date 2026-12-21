import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from agentlab.cli import _lease_interval, main

GOAL = (
    "Complete all parts. Report as part1=<answer> | part2=<answer> | part3=<answer> .\n"
    "(1) Calculate: (18 + 6) * 3 - 14 / 2.\n"
    '(2) Analyze the text: "Agents plan, verify, and learn."\n'
    "(3) Data: 4, 9, 7, 10. Compute: total, mean, range."
)
ANSWER = ("part1=65 | part2=word_count=5; sentence_count=1; longest_word=Agents | "
          "part3=total=30; mean=7.5; range=6")


def invoke(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name + "/home"

    def tearDown(self):
        self.tmp.cleanup()

    def test_run_status_trace_and_json(self):
        code, out, err = invoke(["--home", self.home, "run", "What is 6 * 7?"])
        self.assertEqual(code, 0, err)
        self.assertIn("Status: completed", out)
        self.assertIn("Answer: 42", out)
        code, out, _ = invoke(["--home", self.home, "status", "--json"])
        self.assertEqual(code, 0)
        tasks = json.loads(out)
        self.assertEqual(len(tasks), 1)
        task_id = tasks[0]["id"]
        code, out, _ = invoke(["--home", self.home, "status", task_id])
        self.assertEqual(code, 0)
        self.assertIn("step_1", out)
        code, out, _ = invoke(["--home", self.home, "trace", task_id])
        self.assertEqual(code, 0)
        self.assertIn("subtask_completed", out)
        self.assertIn("model=", out)
        code, out, _ = invoke(["--home", self.home, "trace", "missing"])
        self.assertEqual(code, 1)

    def test_plan_show_dag_and_trace_retry_reason(self):
        code, out, _ = invoke(["--home", self.home, "run", "--max-steps", "1", "--max-parallel", "1", GOAL])
        self.assertEqual(code, 2)
        _, status_out, _ = invoke(["--home", self.home, "status", "--json"])
        task_id = json.loads(status_out)[0]["id"]
        code, out, err = invoke(["--home", self.home, "plan", "show", task_id])
        self.assertEqual(code, 0, err)
        self.assertIn("s1 [calculate] status=done deps=-", out)
        self.assertIn("synth [synthesize] status=pending deps=s1,s2,s3 root", out)
        self.assertIn("+--> synth", out)
        self.assertLess(out.index("s1 [calculate]"), out.index("synth [synthesize]"))
        self.assertLess(out.index("s3 [dataset]"), out.index("synth [synthesize]"))
        code, out, err = invoke(["--home", self.home, "plan", "show", task_id, "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["topology"], ["s1", "s2", "s3", "synth"])
        self.assertEqual(len(data["plan_hash"]), 64)
        by_id = {row["id"]: row for row in data["subtasks"]}
        self.assertEqual(by_id["s1"]["status"], "done")
        self.assertEqual(by_id["synth"]["depends_on"], ["s1", "s2", "s3"])
        self.assertIn("+--> synth", data["dag"])
        code, out, err = invoke(["--home", self.home, "plan", "show", "missing"])
        self.assertEqual(code, 1)
        self.assertIn("Unknown task", err)

        from agentlab.store import Store
        db = Store(Path(self.home) / "agentlab.db")
        try:
            db.add_event(task_id, "retry_scheduled", {
                "subtask_id": "s1", "attempt": 1, "next_attempt": 2,
                "error_type": "verification", "reason": "expected 16, got 0",
                "expected": "16", "received": "0",
            })
        finally:
            db.close()
        code, out, err = invoke(["--home", self.home, "trace", task_id])
        self.assertEqual(code, 0, err)
        self.assertIn("retry_scheduled", out)
        self.assertIn("expected=16 received=0", out)
        self.assertIn("reason=expected 16, got 0", out)

    def test_task_tags_status_filter_exact(self):
        code, _, err = invoke(["--home", self.home, "run", "--tag", "Physics", "--tag", "Math",
                               "What is 6 * 7?"])
        self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "run", "--tag", "physics-extra",
                               "What is 8 + 8?"])
        self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", self.home, "status", "--tag", "PHYSICS", "--json"])
        self.assertEqual(code, 0, err)
        rows = json.loads(out)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["answer"], "42")
        self.assertEqual(rows[0]["tags"], ["physics", "math"])
        code, out, _ = invoke(["--home", self.home, "status", "--tag", "math", "--json"])
        self.assertEqual([row["answer"] for row in json.loads(out)], ["42"])
        code, out, _ = invoke(["--home", self.home, "status", "--tag", "physics-extra",
                               "--json"])
        self.assertEqual([row["answer"] for row in json.loads(out)], ["16"])
        code, out, _ = invoke(["--home", self.home, "status", "--tag", "nomatch", "--json"])
        self.assertEqual(json.loads(out), [])
        code, out, _ = invoke(["--home", self.home, "status", "--tag", "nomatch"])
        self.assertEqual(code, 0)
        self.assertIn("No tasks found.", out)
        code, out, _ = invoke(["--home", self.home, "status"])
        self.assertEqual(code, 0)
        self.assertIn("tags=physics,math", out)
        task_id = rows[0]["id"]
        code, out, err = invoke(["--home", self.home, "trace", task_id])
        self.assertEqual(code, 0, err)
        self.assertIn("seed=", out)
        self.assertIn(f"origin=task_seed=0;task_id={task_id};subtask_id=step_1", out)

    def test_run_dry_run_no_model_call(self):
        code, out, err = invoke([
            "--home", self.home, "run", "--dry-run", "--json", "--max-attempts", "2",
            "Calculate: 6 * 7.",
        ])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertTrue(data["dry_run"])
        self.assertEqual(data["model_calls"], 0)
        self.assertEqual(data["workers"], 1)
        self.assertEqual(data["subtasks"], 1)
        self.assertEqual(data["planner"], "structured")
        self.assertEqual(data["plan"]["root_id"], "step_1")
        self.assertGreater(data["estimated_prompt_tokens"], 0)
        self.assertIn("plan_hash", data)
        code, out, _ = invoke(["--home", self.home, "status", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), [])
        code, out, err = invoke([
            "--home", self.home, "run", "--dry-run", "--planner", "llm", "What is 6 * 7?",
        ])
        self.assertEqual(code, 0, err)
        self.assertIn("Dry run: no model call was made.", out)
        self.assertIn("Model calls: 0", out)
        self.assertIn("Plan hash:", out)
        code, out, _ = invoke(["--home", self.home, "status", "--json"])
        self.assertEqual(json.loads(out), [])

    def test_pause_resume_cli(self):
        code, out, _ = invoke(["--home", self.home, "run", "--max-steps", "1", "--max-parallel", "1", GOAL])
        self.assertEqual(code, 2)
        self.assertIn("Status: paused", out)
        self.assertIn("agentlab resume", out)
        _, status_out, _ = invoke(["--home", self.home, "status", "--json"])
        task_id = json.loads(status_out)[0]["id"]
        code, out, err = invoke(["--home", self.home, "resume", task_id, "--max-steps", "10"])
        self.assertEqual(code, 0, err)
        self.assertIn("Status: completed", out)
        self.assertIn(ANSWER, out)
        code, out, _ = invoke(["--home", self.home, "resume", task_id])
        self.assertEqual(code, 0)
        self.assertIn("Status: completed", out)

    def test_queue_auto_resumes_until_done(self):
        code, out, _ = invoke(["--home", self.home, "queue", "add", "--goal", GOAL])
        self.assertEqual(code, 0)
        self.assertIn("Queued job 1", out)
        code, out, err = invoke(["--home", self.home, "queue", "work", "--limit", "20", "--max-steps", "1"])
        self.assertEqual(code, 0, err)
        self.assertIn("completed", out)
        self.assertGreaterEqual(out.count("requeued"), 2)
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        jobs = json.loads(out)
        self.assertEqual(len(jobs), 4)
        self.assertEqual(jobs[0]["status"], "done")
        self.assertFalse(jobs[0]["error"])
        code, status_out, _ = invoke(["--home", self.home, "status", "--json"])
        tasks = json.loads(status_out)
        self.assertEqual(tasks[0]["status"], "completed")
        # No queued work remains.
        code, out, _ = invoke(["--home", self.home, "queue", "work", "--limit", "5"])
        self.assertEqual(code, 0)
        self.assertEqual(out.strip(), "")

    def test_knowledge_memory_policy_commands(self):
        code, out, _ = invoke(["--home", self.home, "knowledge", "add", "design", "verify",
                               "Use independent verifiers for every result.", "--confidence", "0.9"])
        self.assertEqual(code, 0)
        code, out, _ = invoke(["--home", self.home, "knowledge", "search", "independent verifiers",
                               "--json"])
        hits = json.loads(out)
        self.assertEqual(hits[0]["key"], "verify")
        code, out, _ = invoke(["--home", self.home, "knowledge", "list", "--json"])
        self.assertEqual(len(json.loads(out)), 1)
        self.assertEqual(invoke(["--home", self.home, "run", "What is 2 + 2?"])[0], 0)
        code, out, _ = invoke(["--home", self.home, "memory", "prompts", "--json"])
        rows = json.loads(out)
        self.assertGreaterEqual(sum(r["trials"] for r in rows), 1)
        code, out, _ = invoke(["--home", self.home, "memory", "models", "--json"])
        self.assertGreaterEqual(len(json.loads(out)), 1)
        code, out, _ = invoke(["--home", self.home, "queue", "add", "--resume-task", "nope"])
        self.assertEqual(code, 1)
        code, out, _ = invoke(["--home", self.home, "policy", "show"])
        self.assertEqual(code, 0)
        self.assertIn("offline-v1", out)
        code, out, _ = invoke(["--home", self.home, "policy", "reset"])
        self.assertEqual(code, 0)
        code, out, _ = invoke(["--home", self.home, "init"])
        self.assertEqual(code, 0)
        self.assertIn("offline-v1", out)

    def test_knowledge_tags_conflicts_delete_audit_cli(self):
        code, _, err = invoke(["--home", self.home, "knowledge", "add", "rule", "high", "trusted",
                               "--confidence", "0.9", "--tag", "Physics", "--tag", "Math"])
        self.assertEqual(code, 0, err)
        invoke(["--home", self.home, "knowledge", "add", "rule", "high", "changed",
                "--confidence", "0.9", "--tag", "physics", "--tag", "math"])
        code, out, err = invoke(["--home", self.home, "knowledge", "list", "--tag", "MATH",
                                 "--json"])
        self.assertEqual(code, 0, err)
        rows = json.loads(out)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["content"], "changed")
        self.assertEqual(rows[0]["tags"], ["physics", "math"])
        code, out, err = invoke(["--home", self.home, "knowledge", "conflicts", "--json"])
        self.assertEqual(code, 0, err)
        conflicts = json.loads(out)
        self.assertEqual(len(conflicts), 1)
        self.assertEqual((conflicts[0]["old_content"], conflicts[0]["new_content"]),
                         ("trusted", "changed"))
        code, out, _ = invoke(["--home", self.home, "knowledge", "conflicts"])
        self.assertEqual(code, 0)
        self.assertIn("rule:high", out)

        export_path = self.tmp.name + "/knowledge_tags.json"
        code, _, err = invoke(["--home", self.home, "knowledge", "export", export_path])
        self.assertEqual(code, 0, err)
        exported = json.loads(Path(export_path).read_text(encoding="utf-8"))
        self.assertEqual(exported["items"][0]["tags"], ["physics", "math"])
        other_home = self.tmp.name + "/home_tags"
        code, _, err = invoke(["--home", other_home, "knowledge", "import", export_path])
        self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", other_home, "knowledge", "list", "--tag", "math",
                                 "--json"])
        self.assertEqual(code, 0, err)
        imported = json.loads(out)
        self.assertEqual(len(imported), 1)
        self.assertEqual(imported[0]["tags"], ["physics", "math"])

        code, out, err = invoke(["--home", self.home, "knowledge", "delete", "rule", "high",
                                 "--reason", "outdated by new rule"])
        self.assertEqual(code, 0, err)
        self.assertIn("Deleted knowledge rule:high", out)
        code, out, err = invoke(["--home", self.home, "knowledge", "audit", "--json"])
        self.assertEqual(code, 0, err)
        audit = json.loads(out)
        self.assertEqual(audit[0]["key"], "high")
        self.assertEqual(audit[0]["reason"], "outdated by new rule")
        code, out, _ = invoke(["--home", self.home, "knowledge", "audit"])
        self.assertEqual(code, 0)
        self.assertIn("outdated by new rule", out)
        code, _, err = invoke(["--home", self.home, "knowledge", "delete", "rule", "high",
                               "--reason", "again"])
        self.assertEqual(code, 1)
        self.assertIn("not found", err)

    def test_memory_conflicts_forget_and_prompts_ucb(self):
        code, _, err = invoke(["--home", self.home, "knowledge", "add", "rule", "verify",
                               "Use two independent checks.", "--confidence", "0.9"])
        self.assertEqual(code, 0, err)
        invoke(["--home", self.home, "knowledge", "add", "rule", "verify",
                "Use three independent checks.", "--confidence", "0.9"])
        code, out, err = invoke(["--home", self.home, "memory", "conflicts", "--json"])
        self.assertEqual(code, 0, err)
        conflicts = json.loads(out)
        self.assertEqual(len(conflicts), 1)
        code, out, err = invoke(["--home", self.home, "memory", "forget", "rule", "verify",
                                 "--reason", "outdated"])
        self.assertEqual(code, 0, err)
        self.assertIn("Forgot", out)
        code, out, err = invoke(["--home", self.home, "memory", "conflicts", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(json.loads(out)), 1)
        code, out, err = invoke(["--home", self.home, "knowledge", "audit", "--json"])
        self.assertEqual(code, 0, err)
        audit = json.loads(out)
        self.assertEqual(audit[0]["reason"], "outdated")

        code, _, _ = invoke(["--home", self.home, "run", "What is 2 + 2?"])
        self.assertEqual(code, 0)
        code, out, err = invoke(["--home", self.home, "memory", "prompts", "--json"])
        self.assertEqual(code, 0, err)
        rows = json.loads(out)
        self.assertTrue(rows)
        self.assertIn("ucb", rows[0])
        self.assertIn("rank", rows[0])
        self.assertEqual(rows[0]["rank"], 1)

    def test_memory_lessons_query_and_repairs_cli(self):
        from agentlab.memory import Memory, error_signature
        from agentlab.planner import plan_structured
        from agentlab.store import Store
        from agentlab.types import Usage
        db = Store(Path(self.home) / "agentlab.db")
        memory = Memory(db)
        try:
            detail = "database timeout expired"
            sig = error_signature("calculate", "verification", detail)
            memory.record_failure("t-timeout", "calculate", "verification", detail)
            memory.record_recovery("t-timeout", "calculate", sig, "retry after timeout")
            for index, detail in enumerate(("network broken", "format mismatch", "wrong sign")):
                sig = error_signature("calculate", "verification", detail)
                memory.record_failure(f"t-{index}", "calculate", "verification", detail)
                memory.record_recovery(f"t-{index}", "calculate", sig, "retry with feedback")
            plan = plan_structured("What is 2 + 2?")
            for task_id, status, strategy, signature in (
                    ("ta", "completed", "split", "calculate:verification:aaa"),
                    ("tb", "completed", "split", "calculate:verification:aaa"),
                    ("tc", "failed", "reclassify", "calculate:verification:bbb")):
                db.create_task(task_id, "goal", plan, {}, Usage())
                db.update_task(task_id, status=status)
                db.add_event(task_id, "plan_repaired",
                             {"strategy": strategy, "signature": signature})
        finally:
            db.close()
        code, out, err = invoke(["--home", self.home, "memory", "lessons", "calculate",
                                 "--limit", "3", "--query", "timeout", "--json"])
        self.assertEqual(code, 0, err)
        lessons = json.loads(out)
        self.assertIn("timeout", lessons[0])
        code, out, err = invoke(["--home", self.home, "memory", "repairs", "--json"])
        self.assertEqual(code, 0, err)
        stats = {row["strategy"]: row for row in json.loads(out)}
        self.assertEqual((stats["split"]["repairs"], stats["split"]["successes"]), (2, 2))
        self.assertEqual((stats["reclassify"]["repairs"], stats["reclassify"]["successes"]),
                         (1, 0))
        code, out, _ = invoke(["--home", self.home, "memory", "repairs"])
        self.assertEqual(code, 0)
        self.assertIn("split", out)
        self.assertIn("repairs=2", out)
        self.assertIn("By failure signature:", out)
        self.assertIn("calculate:verification:aaa", out)
        self.assertIn("rate=1.000", out)
        self.assertIn("rate=0.000", out)
        code, out, err = invoke(["--home", self.home, "memory", "repairs",
                                 "--by-signature", "--json"])
        self.assertEqual(code, 0, err)
        sig_rows = json.loads(out)
        by_sig = {row["signature"]: row for row in sig_rows}
        self.assertEqual((by_sig["calculate:verification:aaa"]["repairs"],
                          by_sig["calculate:verification:aaa"]["success_rate"]), (2, 1.0))
        self.assertEqual((by_sig["calculate:verification:bbb"]["repairs"],
                          by_sig["calculate:verification:bbb"]["success_rate"]), (1, 0.0))

    def test_queue_stats_retry_cancel_and_backup(self):
        code, out, _ = invoke(["--home", self.home, "queue", "add", "--goal", "What is 6 * 7?"])
        self.assertEqual(code, 0)
        self.assertIn("Queued job 1", out)
        code, out, _ = invoke(["--home", self.home, "queue", "add", "--goal", "What is 8 + 1?"])
        self.assertEqual(code, 0)
        self.assertIn("Queued job 2", out)
        code, out, err = invoke(["--home", self.home, "queue", "cancel", "2"])
        self.assertEqual(code, 0, err)
        self.assertIn("Cancelled job 2", out)
        code, out, _ = invoke(["--home", self.home, "queue", "stats", "--json"])
        stats = json.loads(out)
        self.assertEqual(stats["total"], 2)
        self.assertEqual(stats["by_status"]["queued"], 1)
        self.assertEqual(stats["by_status"]["cancelled"], 1)
        self.assertEqual(stats["expired_leases"], 0)
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--status", "cancelled",
                               "--json"])
        filtered = json.loads(out)
        self.assertEqual([job["id"] for job in filtered], [2])
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--kind", "run",
                               "--status", "queued", "--json"])
        self.assertEqual([job["id"] for job in json.loads(out)], [1])
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--kind", "resume",
                               "--json"])
        self.assertEqual(json.loads(out), [])
        code, out, err = invoke(["--home", self.home, "queue", "work", "--limit", "5"])
        self.assertEqual(code, 0, err)
        self.assertIn("job 1 done", out)
        # A done job cannot be retried or cancelled.
        self.assertEqual(invoke(["--home", self.home, "queue", "retry", "1"])[0], 1)
        self.assertEqual(invoke(["--home", self.home, "queue", "cancel", "1"])[0], 1)
        # A cancelled job can be retried and then completed.
        code, out, err = invoke(["--home", self.home, "queue", "retry", "2"])
        self.assertEqual(code, 0, err)
        self.assertIn("Requeued job 2", out)
        code, out, err = invoke(["--home", self.home, "queue", "work", "--limit", "5"])
        self.assertEqual(code, 0, err)
        self.assertIn("job 2 done", out)
        # Backup via SQLite online backup API and reopen it.
        backup_path = self.tmp.name + "/backup/agentlab.db"
        code, out, err = invoke(["--home", self.home, "backup", backup_path])
        self.assertEqual(code, 0, err)
        self.assertIn("Backup written", out)
        from agentlab.store import Store
        copied = Store(backup_path)
        try:
            self.assertEqual(copied.integrity_check(), "ok")
            self.assertEqual(len(copied.list_jobs()), 2)
        finally:
            copied.close()

    def test_knowledge_export_and_import_roundtrip(self):
        invoke(["--home", self.home, "knowledge", "add", "design", "verify",
                "Use independent verifiers.", "--source", "test", "--confidence", "0.9"])
        invoke(["--home", self.home, "knowledge", "add", "rule", "short",
                "Keep prompts compact.", "--confidence", "0.6"])
        export_path = self.tmp.name + "/knowledge.json"
        code, out, err = invoke(["--home", self.home, "knowledge", "export", export_path])
        self.assertEqual(code, 0, err)
        self.assertIn("Exported 2 knowledge items", out)
        other_home = self.tmp.name + "/home2"
        code, out, err = invoke(["--home", other_home, "knowledge", "import", export_path])
        self.assertEqual(code, 0, err)
        self.assertIn("Imported 2 knowledge items", out)
        code, out, _ = invoke(["--home", other_home, "knowledge", "list", "--json"])
        rows = json.loads(out)
        self.assertEqual(len(rows), 2)
        by_key = {row["key"]: row for row in rows}
        self.assertEqual(by_key["verify"]["content"], "Use independent verifiers.")
        self.assertAlmostEqual(by_key["verify"]["confidence"], 0.9)
        self.assertEqual(by_key["verify"]["source"], "test")
        # Invalid entries are rejected instead of silently corrupting knowledge.
        bad = Path(self.tmp.name) / "bad.json"
        bad.write_text(json.dumps([{"kind": "x"}]), encoding="utf-8")
        self.assertEqual(invoke(["--home", other_home, "knowledge", "import", str(bad)])[0], 0)
        bad.write_text(json.dumps({"nope": 1}), encoding="utf-8")
        self.assertEqual(invoke(["--home", other_home, "knowledge", "import", str(bad)])[0], 1)

    def test_doctor_reports_checks(self):
        code, out, err = invoke(["--home", self.home, "doctor", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertTrue(data["ok"])
        names = [check["name"] for check in data["checks"]]
        for expected in ("python", "home", "database", "offline_backend", "queue", "policy", "sandbox"):
            self.assertIn(expected, names)
        self.assertTrue(all(check["ok"] for check in data["checks"]))
        code, out, _ = invoke(["--home", self.home, "doctor"])
        self.assertEqual(code, 0)
        self.assertIn("Doctor: ok", out)

    def test_version_command_and_lease_jitter_bounds(self):
        code, out, err = invoke(["--home", self.home, "version", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["agentlab"], "0.1.0")
        self.assertIn("python", data)
        self.assertIn("sqlite", data)
        code, out, _ = invoke(["--home", self.home, "version"])
        self.assertEqual(code, 0)
        self.assertIn("agentlab 0.1.0", out)
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit) as ctx:
            main(["--version"])
        self.assertEqual(ctx.exception.code, 0)
        self.assertIn("agentlab 0.1.0", out.getvalue())
        import random
        values = [_lease_interval(120.0, random.Random(seed)) for seed in range(50)]
        self.assertTrue(all(32.0 <= value <= 48.0 for value in values))
        self.assertGreater(len(set(values)), 40)

    def test_queue_purge_dry_run_and_delete(self):
        code, _, _ = invoke(["--home", self.home, "queue", "add", "--goal", "What is 2 + 2?"])
        self.assertEqual(code, 0)
        code, _, err = invoke(["--home", self.home, "queue", "cancel", "1"])
        self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", self.home, "queue", "purge", "--status", "cancelled",
                                 "--older-than-days", "0", "--dry-run"])
        self.assertEqual(code, 0, err)
        self.assertIn("Would purge 1 cancelled job", out)
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        self.assertEqual(len(json.loads(out)), 1)
        code, out, err = invoke(["--home", self.home, "queue", "purge", "--status", "cancelled",
                                 "--older-than-days", "0", "--dry-run", "--json"])
        self.assertEqual(code, 0, err)
        preview = json.loads(out)
        self.assertTrue(preview["dry_run"])
        self.assertEqual(preview["count"], 1)
        code, out, _ = invoke(["--home", self.home, "--yes", "queue", "purge", "--status",
                               "cancelled", "--older-than-days", "0"])
        self.assertEqual(code, 0)
        self.assertIn("Purged 1 cancelled job", out)
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        self.assertEqual(json.loads(out), [])

    def test_global_yes_vacuum_export_import_and_purge_json(self):
        code, _, err = invoke(["--home", self.home, "queue", "add", "--goal", "What is 2 + 2?"])
        self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "queue", "cancel", "1"])
        self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", self.home, "queue", "purge", "--status", "cancelled",
                                 "--older-than-days", "0", "--dry-run", "--json"])
        self.assertEqual(code, 0, err)
        preview = json.loads(out)
        self.assertEqual(preview["count"], 1)
        with patch("builtins.input", return_value="n"):
            code, _, err = invoke(["--home", self.home, "queue", "purge", "--status", "cancelled",
                                   "--older-than-days", "0"])
        self.assertEqual(code, 1)
        self.assertIn("aborted", err)
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        self.assertEqual(len(json.loads(out)), 1)
        with patch("builtins.input", return_value="y"):
            code, out, err = invoke(["--home", self.home, "queue", "purge", "--status", "cancelled",
                                     "--older-than-days", "0"])
        self.assertEqual(code, 0, err)
        self.assertIn("Purged 1 cancelled job", out)

        code, out, err = invoke(["--home", self.home, "--yes", "db", "vacuum", "--json"])
        self.assertEqual(code, 0, err)
        vacuum = json.loads(out)
        self.assertEqual(vacuum["integrity"], "ok")
        self.assertLessEqual(vacuum["size_after"], vacuum["size_before"])
        with patch("builtins.input", return_value="n"):
            code, _, err = invoke(["--home", self.home, "db", "vacuum"])
        self.assertEqual(code, 1)
        self.assertIn("aborted", err)

        code, _, err = invoke(["--home", self.home, "run", "What is 6 * 7?"])
        self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "queue", "add", "--goal", "What is 8 + 8?"])
        self.assertEqual(code, 0, err)
        export_path = Path(self.tmp.name) / "snapshot.json"
        code, out, err = invoke(["--home", self.home, "db", "export", str(export_path)])
        self.assertEqual(code, 0, err)
        self.assertIn("Exported 1 tasks and 1 jobs", out)
        other_home = Path(self.tmp.name) / "export-home"
        code, out, err = invoke(["--home", str(other_home), "db", "import", str(export_path)])
        self.assertEqual(code, 0, err)
        self.assertIn("Imported 1 tasks and 1 jobs", out)
        code, out, _ = invoke(["--home", str(other_home), "status", "--json"])
        tasks = json.loads(out)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["status"], "completed")
        code, out, _ = invoke(["--home", str(other_home), "queue", "list", "--json"])
        jobs = json.loads(out)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["payload"]["goal"], "What is 8 + 8?")
        bad = Path(self.tmp.name) / "bad-snapshot.json"
        bad.write_text(json.dumps({"version": 99}), encoding="utf-8")
        code, _, err = invoke(["--home", str(other_home), "db", "import", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("version 1", err)

    def test_verify_single_check_exit_codes(self):
        code, out, err = invoke(["--home", self.home, "verify", "--goal", "What is 2 + 2?",
                                 "--answer", "4", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertTrue(data["passed"])
        self.assertEqual(data["kind"], "calculate")
        code, out, err = invoke(["--home", self.home, "verify", "--goal", "What is 2 + 2?",
                                 "--answer", "5"])
        self.assertEqual(code, 1)
        self.assertIn("FAIL: expected 4, got 5", out)
        code, out, err = invoke([
            "--home", self.home, "verify", "--kind", "statistics", "--inputs",
            json.dumps({"values": "1, 2, 3, 4", "metrics": "variance, stddev"}),
            "--answer", "variance=1.25; stddev=1.118034",
        ])
        self.assertEqual(code, 0, err)
        self.assertIn("PASS", out)
        code, out, err = invoke([
            "--home", self.home, "verify", "--kind", "csv", "--inputs",
            json.dumps({"csv": "a,b\n1,2\n3,4", "metrics": "rows, sum(b)"}),
            "--answer", "rows=2; sum_b=6",
        ])
        self.assertEqual(code, 0, err)
        code, out, err = invoke([
            "--home", self.home, "verify", "--kind", "regex", "--inputs",
            json.dumps({"mode": "count", "pattern": "\\d+", "text": "a1 b22"}),
            "--answer", "2",
        ])
        self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "verify", "--kind", "nope",
                               "--answer", "1"])
        self.assertEqual(code, 1)
        self.assertIn("unknown verifier kind", err)
        code, _, err = invoke(["--home", self.home, "verify", "--answer", "1"])
        self.assertEqual(code, 1)
        self.assertIn("needs --goal or --kind", err)
        code, _, err = invoke(["--home", self.home, "verify", "--goal", GOAL,
                               "--answer", ANSWER])
        self.assertEqual(code, 1)
        self.assertIn("multiple subtasks", err)
        code, _, err = invoke(["--home", self.home, "verify", "--kind", "csv",
                               "--inputs", "not-json", "--answer", "rows=1"])
        self.assertEqual(code, 1)
        self.assertIn("--inputs must be valid JSON", err)

    def test_verify_extended_kinds(self):
        sha_abc = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        goals = [
            ("Convert: 2 GB to MB.", "2000 MB"),
            ("Convert: 2 ms to µs.", "2000 us"),
            ("Timezone: Offset difference between 2026-01-01T12:00:00+01:00 and "
             "2026-07-01T12:00:00+02:00.", "1"),
            ("Interest: principal 1000 at 5% for 3 years (compound).", "1157.625"),
            ('Hash: SHA-256 of "abc".', sha_abc),
            ('Hash: crc32 of "123456789".', "cbf43926"),
            ("Sort: 3, -1, 2, 2. Compute: sorted, median.", "sorted=-1, 2, 2, 3; median=2"),
        ]
        for goal, answer in goals:
            with self.subTest(goal=goal):
                code, out, err = invoke(["--home", self.home, "verify", "--goal", goal,
                                         "--answer", answer, "--json"])
                self.assertEqual(code, 0, f"{out} {err}")
                self.assertTrue(json.loads(out)["passed"])
        code, out, err = invoke([
            "--home", self.home, "verify", "--kind", "hash", "--inputs",
            json.dumps({"mode": "sha256", "text": ""}), "--answer",
            "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        ])
        self.assertEqual(code, 0, err)
        self.assertIn("PASS", out)
        code, _, _ = invoke([
            "--home", self.home, "verify", "--goal", "Sort: 3, -1, 2, 2. Compute: sorted, median.",
            "--answer", "sorted=-1, 2, 3, 3; median=2",
        ])
        self.assertEqual(code, 1)

    def test_benchmark_compare_reports_regression_and_missing_file(self):
        previous = Path(self.tmp.name) / "previous.json"
        previous.write_text(json.dumps({"summaries": {
            "agentlab": {"success_rate": 1.0, "mean_quality": 1.0,
                         "mean_tokens_per_task": 300.0}}}), encoding="utf-8")
        fake = {
            "summaries": {"agentlab": {"success_rate": 1.0, "mean_quality": 1.0,
                                        "mean_tokens_per_task": 350.0}},
            "evolution": {"active_policy": {}},
            "meta": {"task_count": 20},
        }
        out_path = Path(self.tmp.name) / "out.json"
        with patch("agentlab.cli.run_full_benchmark", return_value=fake):
            code, out, err = invoke(["--home", self.home, "benchmark", "--compare",
                                     str(previous), "--out", str(out_path), "--json"])
        self.assertEqual(code, 1)
        data = json.loads(out)
        self.assertFalse(data["comparison"]["ok"])
        self.assertIn("tokens/task rose", data["comparison"]["regressions"][0])
        with patch("agentlab.cli.run_full_benchmark", return_value=fake):
            code, out, err = invoke(["--home", self.home, "benchmark", "--compare",
                                     str(Path(self.tmp.name) / "missing.json"),
                                     "--out", str(out_path)])
        self.assertEqual(code, 1)
        self.assertIn("comparison file not found", err)

    def test_benchmark_seeds_calls_multi_seed_run(self):
        fake = {
            "meta": {"seeds": [1, 2], "split": "test", "repeats": 1, "systems": []},
            "per_seed": [],
            "variance": {"seeds": 2, "systems": {"agentlab": {"seed_count": 2, "metrics": {
                "success_rate": {"mean": 1.0, "std": 0.0, "min": 1.0, "max": 1.0,
                                  "ci95": [1.0, 1.0]}}}}},
        }
        out_path = Path(self.tmp.name) / "multi.json"
        with patch("agentlab.cli.run_multi_seed_benchmark", return_value=fake) as mocked:
            code, out, err = invoke(["--home", self.home, "benchmark", "--seeds", "1,2",
                                     "--repeats", "2", "--out", str(out_path), "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(mocked.call_args.kwargs["seeds"], [1, 2])
        self.assertEqual(mocked.call_args.kwargs["repeats"], 2)
        data = json.loads(out)
        self.assertEqual(data["meta"]["seeds"], [1, 2])
        with patch("agentlab.cli.run_multi_seed_benchmark", return_value=fake):
            code, _, err = invoke(["--home", self.home, "benchmark", "--seeds", "1,2",
                                   "--compare", "x.json", "--out", str(out_path)])
        self.assertEqual(code, 1)
        self.assertIn("cannot be combined", err)

    def test_benchmark_only_timeouts_and_jsonl_flags(self):
        fake = {
            "summaries": {"agentlab": {"success_rate": 1.0, "mean_quality": 1.0,
                                        "mean_tokens_per_task": 300.0, "error_rate": 0.0,
                                        "mean_wall_ms": 1.0}},
            "evolution": {"active_policy": {}},
            "meta": {"task_count": 2},
        }
        out_path = Path(self.tmp.name) / "only.json"
        jsonl = Path(self.tmp.name) / "records.jsonl"
        with patch("agentlab.cli.run_full_benchmark", return_value=fake) as mocked:
            code, out, err = invoke(["--home", self.home, "benchmark", "--only", "T-S1,T-M1",
                                     "--task-timeout", "1.5", "--total-timeout", "3",
                                     "--jsonl", str(jsonl), "--out", str(out_path),
                                     "--skip-scalability"])
        self.assertEqual(code, 0, err)
        kwargs = mocked.call_args.kwargs
        self.assertEqual(kwargs["only"], ["T-S1", "T-M1"])
        self.assertEqual(kwargs["task_timeout_s"], 1.5)
        self.assertEqual(kwargs["total_timeout_s"], 3.0)
        self.assertEqual(kwargs["jsonl_path"], str(jsonl))
        self.assertIn("JSONL records written", out)
        code, _, err = invoke(["--home", self.home, "benchmark", "--only", " , ",
                               "--out", str(out_path)])
        self.assertEqual(code, 1)
        self.assertIn("at least one task id", err)

    def test_models_check_reports_latency_without_crashing(self):
        code, out, err = invoke(["--home", self.home, "models", "check", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertTrue(data["ok"])
        self.assertTrue(data["models"])
        self.assertEqual(data["models"][0]["profile"], "offline-v1")
        self.assertGreaterEqual(data["models"][0]["latency_ms"], 0.0)
        code, out, err = invoke(["--home", self.home, "models", "check"])
        self.assertEqual(code, 0, err)
        self.assertIn("Models check: ok", out)
        self.assertIn("latency_ms=", out)

    def test_usage_cost_per_day_table_matches_json(self):
        for goal in ("What is 2 + 2?", "What is 6 * 7?"):
            code, _, err = invoke(["--home", self.home, "run", goal])
            self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", self.home, "usage", "--json"])
        self.assertEqual(code, 0, err)
        summary = json.loads(out)
        code, out, err = invoke(["--home", self.home, "usage", "--cost-per-day"])
        self.assertEqual(code, 0, err)
        self.assertIn("Cost per day (all time):", out)
        rows = [line for line in out.splitlines() if line.startswith("| ") and "day" not in line]
        parsed = [[cell.strip() for cell in line.strip("| ").split("|")] for line in rows]
        expected = [[row["day"], str(row["attempts"]), str(row["total_tokens"]),
                     f"{row['cost_usd']:.6f}"] for row in summary["by_day"]]
        self.assertEqual(parsed, expected)
        code, out, err = invoke(["--home", self.home, "usage", "--days", "1",
                                 "--cost-per-day"])
        self.assertEqual(code, 0, err)
        self.assertIn("Cost per day (last 1 day(s)):", out)

    def test_new_cli_filters_trace_usage_goal_file_and_sort(self):
        code, _, err = invoke(["--home", self.home, "run", "What is 2 + 2?"])
        self.assertEqual(code, 0, err)
        code, _, _ = invoke(["--home", self.home, "run", "--max-steps", "1",
                             "--max-parallel", "1", GOAL])
        self.assertEqual(code, 2)
        code, out, _ = invoke(["--home", self.home, "status", "--status", "completed", "--json"])
        self.assertEqual(code, 0)
        tasks = json.loads(out)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["goal"], "What is 2 + 2?")
        code, out, _ = invoke(["--home", self.home, "status", "--search", "complete all",
                               "--json"])
        self.assertEqual(len(json.loads(out)), 1)
        code, out, _ = invoke(["--home", self.home, "status", "--search", "%", "--json"])
        self.assertEqual(json.loads(out), [])
        task_id = tasks[0]["id"]
        code, out, _ = invoke(["--home", self.home, "trace", task_id, "--event-type",
                               "subtask_completed", "--json"])
        self.assertEqual(code, 0)
        trace = json.loads(out)
        self.assertEqual([e["type"] for e in trace["events"]], ["subtask_completed"])
        self.assertEqual(len(trace["attempts"]), 1)
        code, out, _ = invoke(["--home", self.home, "trace", task_id, "--subtask", "step_1",
                               "--json"])
        trace = json.loads(out)
        self.assertTrue(all(e["data"].get("subtask_id") == "step_1" for e in trace["events"]))
        self.assertEqual([a["subtask_id"] for a in trace["attempts"]], ["step_1"])

        code, out, err = invoke(["--home", self.home, "usage", "--json"])
        self.assertEqual(code, 0, err)
        usage = json.loads(out)
        self.assertEqual(usage["attempts"], 2)
        self.assertEqual(len(usage["by_day"]), 1)
        self.assertEqual(usage["by_model"][0]["model"], "offline-v1")
        code, out, _ = invoke(["--home", self.home, "usage"])
        self.assertEqual(code, 0)
        self.assertIn("Usage (all time)", out)
        code, _, err = invoke(["--home", self.home, "usage", "--days", "0"])
        self.assertEqual(code, 1)
        self.assertIn("days must be >= 1", err)

        goal_file = Path(self.tmp.name) / "goal.txt"
        goal_file.write_text("  What is 6 * 7?\n", encoding="utf-8")
        code, out, err = invoke(["--home", self.home, "queue", "add", "--goal-file",
                                 str(goal_file)])
        self.assertEqual(code, 0, err)
        self.assertIn("Queued job 1", out)
        code, out, _ = invoke(["--home", self.home, "queue", "add", "--goal", "What is 6 * 7?"])
        self.assertIn("Queued job 1", out)
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--sort", "attempts",
                               "--json"])
        self.assertEqual(code, 0)
        jobs = json.loads(out)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["payload"]["goal"], "What is 6 * 7?")
        empty = Path(self.tmp.name) / "empty.txt"
        empty.write_text("  \n", encoding="utf-8")
        code, _, err = invoke(["--home", self.home, "queue", "add", "--goal-file", str(empty)])
        self.assertEqual(code, 1)
        self.assertIn("goal file is empty", err)

        invoke(["--home", self.home, "knowledge", "add", "rule", "high", "trusted",
                "--confidence", "0.9"])
        invoke(["--home", self.home, "knowledge", "add", "rule", "low", "weak",
                "--confidence", "0.4"])
        code, out, _ = invoke(["--home", self.home, "knowledge", "list", "--kind", "rule",
                               "--min-confidence", "0.5", "--json"])
        self.assertEqual([row["key"] for row in json.loads(out)], ["high"])
        code, _, err = invoke(["--home", self.home, "knowledge", "list", "--min-confidence", "2"])
        self.assertEqual(code, 1)
        self.assertIn("min_confidence", err)

    def test_memory_lessons_sort_decayed_vs_raw(self):
        from datetime import datetime, timezone
        from agentlab.memory import Memory, error_signature
        from agentlab.store import Store
        db = Store(Path(self.home) / "agentlab.db")
        memory = Memory(db)
        try:
            sig_old = error_signature("calculate", "verification", "old error")
            memory.record_failure("t-old", "calculate", "verification", "old error")
            memory.record_recovery("t-old", "calculate", sig_old, "Old proven fix")
            sig_fresh = error_signature("calculate", "verification", "fresh error")
            memory.record_failure("t-fresh", "calculate", "verification", "fresh error")
            memory.record_recovery("t-fresh", "calculate", sig_fresh, "Fresh moderate fix")
            now = datetime(2026, 12, 20, tzinfo=timezone.utc)
            old_key = next(k for k, text in db.lessons_with_keys(
                "calculate", limit=5, half_life_days=0, now=now) if "Old proven fix" in text)
            fresh_key = next(k for k, text in db.lessons_with_keys(
                "calculate", limit=5, half_life_days=0, now=now) if "Fresh moderate fix" in text)
            for _ in range(10):
                db.record_lesson_outcomes([old_key], "calculate", True)
            for _ in range(3):
                db.record_lesson_outcomes([fresh_key], "calculate", True)
                db.record_lesson_outcomes([fresh_key], "calculate", False)
            old_id = int(old_key.split(":", 1)[1])
            fresh_id = int(fresh_key.split(":", 1)[1])
            db._conn.execute("UPDATE lesson_stats SET last_used=? WHERE lesson_key=?",
                             ("2026-10-21T00:00:00+00:00", old_key))
            db._conn.execute("UPDATE reflections SET created_at=? WHERE id=?",
                             ("2026-10-21T00:00:00+00:00", old_id))
            db._conn.execute("UPDATE lesson_stats SET last_used=? WHERE lesson_key=?",
                             ("2026-12-19T00:00:00+00:00", fresh_key))
            db._conn.execute("UPDATE reflections SET created_at=? WHERE id=?",
                             ("2026-12-19T00:00:00+00:00", fresh_id))
            db._conn.commit()
        finally:
            db.close()
        code, out, err = invoke(["--home", self.home, "memory", "lessons", "calculate",
                                 "--sort", "raw", "--json"])
        self.assertEqual(code, 0, err)
        raw = json.loads(out)
        self.assertIn("Old proven fix", raw[0])
        code, out, err = invoke(["--home", self.home, "memory", "lessons", "calculate",
                                 "--sort", "decayed", "--json"])
        self.assertEqual(code, 0, err)
        decayed = json.loads(out)
        self.assertIn("Fresh moderate fix", decayed[0])
        self.assertNotEqual(raw, decayed)
        code, out, err = invoke(["--home", self.home, "memory", "lessons", "calculate",
                                 "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out), decayed)

    def test_memory_export_import_idempotent_and_validated(self):
        from agentlab.memory import Memory, error_signature
        from agentlab.store import Store
        db = Store(Path(self.home) / "agentlab.db")
        memory = Memory(db)
        try:
            sig = error_signature("calculate", "verification", "expected 16, got 0")
            memory.record_failure("t1", "calculate", "verification", "expected 16, got 0")
            memory.record_recovery("t1", "calculate", sig, "retry with verifier feedback")
        finally:
            db.close()
        snapshot = Path(self.home) / "snapshots" / "memory.json"
        code, out, err = invoke(["--home", self.home, "memory", "export", str(snapshot)])
        self.assertEqual(code, 0, err)
        self.assertIn("Exported 1 error patterns and 2 lessons", out)
        data = json.loads(snapshot.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 1)
        self.assertEqual(len(data["error_patterns"]), 1)
        self.assertEqual(len(data["reflections"]), 2)

        other = self.tmp.name + "/home2"
        code, out, err = invoke(["--home", other, "memory", "import", str(snapshot)])
        self.assertEqual(code, 0, err)
        self.assertIn("Imported 1 error patterns and 2 lessons", out)
        code, out, err = invoke(["--home", other, "memory", "import", str(snapshot)])
        self.assertEqual(code, 0, err)
        self.assertIn("Imported 0 error patterns and 0 lessons", out)
        self.assertIn("3 duplicates skipped", out)
        code, out, err = invoke(["--home", other, "memory", "errors", "calculate", "--json"])
        self.assertEqual(code, 0, err)
        patterns = json.loads(out)
        self.assertEqual(len(patterns), 1)
        self.assertEqual(patterns[0]["occurrences"], 1)
        self.assertEqual(patterns[0]["fix_hint"], "retry with verifier feedback")
        code, out, err = invoke(["--home", other, "memory", "reflections", "calculate", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(json.loads(out)), 2)

        bad = Path(self.home) / "bad.json"
        bad.write_text('{"version": 2}', encoding="utf-8")
        code, _, err = invoke(["--home", other, "memory", "import", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("version 1", err)
        bad.write_text("not json", encoding="utf-8")
        code, _, err = invoke(["--home", other, "memory", "import", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("valid JSON", err)
        bad.write_text('{"version": 1, "error_patterns": {}, "reflections": []}', encoding="utf-8")
        code, _, err = invoke(["--home", other, "memory", "import", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("lists", err)

    def test_memory_models_role_and_queue_label_error_batch_verbose(self):
        code, _, err = invoke(["--home", self.home, "run", "What is 6 * 7?"])
        self.assertEqual(code, 0, err)
        code, out, _ = invoke(["--home", self.home, "memory", "models", "--json"])
        rows = json.loads(out)
        self.assertTrue(rows)
        self.assertIn("ci95_low", rows[0])
        self.assertIn("ci95_high", rows[0])
        self.assertLessEqual(rows[0]["ci95_low"], rows[0]["success_rate"])
        self.assertGreaterEqual(rows[0]["ci95_high"], rows[0]["success_rate"])
        role = rows[0]["role"]
        code, out, _ = invoke(["--home", self.home, "memory", "models", "--role", role,
                               "--json"])
        filtered = json.loads(out)
        self.assertTrue(filtered)
        self.assertTrue(all(row["role"] == role for row in filtered))
        code, out, _ = invoke(["--home", self.home, "memory", "models", "--role", "NoSuchRole",
                               "--json"])
        self.assertEqual(json.loads(out), [])

        code, _, err = invoke(["--home", self.home, "queue", "add", "--goal", "What is 2 + 2?",
                               "--label", "batchA"])
        self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "queue", "add", "--goal", "What is 3 + 3?",
                               "--label", "batchB"])
        self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "queue", "add", "--goal", "What is 4 + 4?"])
        self.assertEqual(code, 0, err)
        from agentlab.store import Store
        db = Store(Path(self.home) / "agentlab.db")
        try:
            db.update_job(2, "failed", error="boom")
            db.update_job(3, "failed")
        finally:
            db.close()
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--label", "batchA",
                               "--json"])
        self.assertEqual([job["id"] for job in json.loads(out)], [1])
        self.assertEqual(json.loads(out)[0]["label"], "batchA")
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--has-error", "--json"])
        self.assertEqual([job["id"] for job in json.loads(out)], [2])
        code, out, _ = invoke(["--home", self.home, "queue", "retry", "--all-failed",
                               "--dry-run"])
        self.assertEqual(code, 0)
        self.assertIn("Would requeue 2 failed job(s)", out)
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--status", "failed",
                               "--json"])
        self.assertEqual(len(json.loads(out)), 2)
        code, out, _ = invoke(["--home", self.home, "--yes", "queue", "retry", "--all-failed"])
        self.assertEqual(code, 0)
        self.assertIn("Requeued 2 failed job(s)", out)
        code, out, _ = invoke(["--home", self.home, "queue", "stats", "--by-day"])
        self.assertEqual(code, 0)
        self.assertIn("By label: batchA=1, batchB=1", out)
        code, out, _ = invoke(["--home", self.home, "queue", "stats", "--json"])
        stats = json.loads(out)
        self.assertEqual(sum(row["count"] for row in stats["by_day"]), 3)
        code, out, _ = invoke(["--home", self.home, "--yes", "queue", "cancel", "--all-queued"])
        self.assertEqual(code, 0)
        self.assertIn("Cancelled 3 queued job(s)", out)
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--status", "queued",
                               "--json"])
        self.assertEqual(json.loads(out), [])
        code, _, err = invoke(["--home", self.home, "queue", "cancel"])
        self.assertEqual(code, 1)
        self.assertIn("cancel needs", err)

        code, out, _ = invoke(["--home", self.home, "queue", "add", "--goal", "What is 5 + 5?"])
        self.assertEqual(code, 0)
        db = Store(Path(self.home) / "agentlab.db")
        try:
            claimed = db.claim_next_job("w1", lease_seconds=1.0, now=1000.0)
            self.assertEqual(claimed["status"], "running")
        finally:
            db.close()
        code, out, _ = invoke(["--home", self.home, "queue", "list", "--verbose"])
        self.assertEqual(code, 0)
        self.assertIn("lease_owner=w1", out)
        self.assertIn("lease_state=expired", out)

    def test_queue_work_idle_sleep_waits_without_busy_loop(self):
        clock = {"now": 0.0}
        sleeps = []

        def fake_sleep(seconds):
            sleeps.append(seconds)
            clock["now"] += seconds

        def fake_monotonic():
            return clock["now"]

        with patch("agentlab.cli.time.monotonic", side_effect=fake_monotonic), \
                patch("agentlab.cli.time.sleep", side_effect=fake_sleep):
            code, out, err = invoke(["--home", self.home, "queue", "work", "--idle-sleep", "1",
                                     "--idle-timeout", "2.5"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "")
        self.assertEqual(sleeps, [1.0, 1.0, 0.5])

    def test_unknown_task_and_bad_arguments(self):
        code, _, err = invoke(["--home", self.home, "resume", "missing"])
        self.assertEqual(code, 1)
        self.assertIn("unknown task", err)
        code, _, _ = invoke(["--home", self.home, "status", "missing"])
        self.assertEqual(code, 1)

    def test_empty_knowledge_branches(self):
        code, out, err = invoke(["--home", self.home, "knowledge", "list"])
        self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", self.home, "knowledge", "search", "nothing"])
        self.assertEqual(code, 0, err)

    def test_empty_memory_repairs_branches(self):
        code, out, err = invoke(["--home", self.home, "memory", "repairs", "--by-signature"])
        self.assertEqual(code, 0, err)
        self.assertIn("No plan repairs recorded", out)

    def test_resume_completed_task_branch(self):
        code, out, err = invoke(["--home", self.home, "run", "What is 6 * 7?"])
        self.assertEqual(code, 0, err)
        code, out, _ = invoke(["--home", self.home, "status", "--json"])
        task_id = json.loads(out)[0]["id"]
        code, out, err = invoke(["--home", self.home, "queue", "add", "--resume-task", task_id])
        self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", self.home, "queue", "work", "--limit", "20"])
        self.assertEqual(code, 0, err)
        self.assertIn("already completed", out)


if __name__ == "__main__":
    unittest.main()
