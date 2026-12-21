import http.server
import io
import json
import os
import signal
import sqlite3
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from agentlab import config as config_module
from agentlab.cli import AgentLab, build_parser, main
from agentlab.planner import plan_hash, plan_structured, validate_plan
from agentlab.store import Store
from agentlab.types import Plan, Usage
from agentlab.watch import watch_goal_file


def invoke(argv, stdin_text=None):
    out, err = io.StringIO(), io.StringIO()
    patcher = patch("sys.stdin", io.StringIO(stdin_text)) if stdin_text is not None else None
    if patcher is not None:
        patcher.start()
    try:
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
    finally:
        if patcher is not None:
            patcher.stop()
    return code, out.getvalue(), err.getvalue()


class ProductWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = str(self.root / "home")

    def tearDown(self):
        self.tmp.cleanup()

    def test_batch_jsonl_dedupes_jobs_and_reports_errors(self):
        batch = self.root / "batch.jsonl"
        batch.write_text(
            '{"goal": "What is 6 * 7?", "label": "batch"}\n'
            '{"goal": "What is 6 * 7?"}\n'
            "\n"
            '{"goal": "What is 2 + 2?"}\n',
            encoding="utf-8",
        )
        code, out, err = invoke(["--home", self.home, "queue", "add", "--batch", str(batch),
                                 "--json"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertEqual(result["created"], 2)
        self.assertEqual(result["deduped"], 1)
        self.assertEqual(len(result["job_ids"]), 3)
        self.assertEqual(len(set(result["job_ids"])), 2)
        _, listed, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        jobs = json.loads(listed)
        self.assertEqual({job["payload"]["goal"] for job in jobs},
                         {"What is 6 * 7?", "What is 2 + 2?"})
        self.assertEqual({job["label"] for job in jobs}, {"batch", None})
        code, out, err = invoke(["--home", self.home, "queue", "add", "--batch", str(batch),
                                 "--json"])
        self.assertEqual(code, 0, err)
        again = json.loads(out)
        self.assertEqual((again["created"], again["deduped"]), (0, 3))
        _, listed, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        self.assertEqual(len(json.loads(listed)), 2)
        code, out, err = invoke(
            ["--home", self.home, "queue", "add", "--batch", "-", "--json"],
            stdin_text='{"goal": "What is 9 + 9?"}\n')
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["created"], 1)
        bad = self.root / "bad.jsonl"
        bad.write_text("not json\n", encoding="utf-8")
        code, _, err = invoke(["--home", self.home, "queue", "add", "--batch", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("batch line 1", err)
        bad.write_text('{"goal": ""}\n', encoding="utf-8")
        code, _, err = invoke(["--home", self.home, "queue", "add", "--batch", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("goal", err)

    def test_template_crud_and_run_template_substitution(self):
        code, out, err = invoke(
            ["--home", self.home, "template", "add", "math", "--text", "What is {a} * {b}?"])
        self.assertEqual(code, 0, err)
        self.assertIn("Stored template math", out)
        code, out, err = invoke(["--home", self.home, "template", "list", "--json"])
        self.assertEqual(code, 0, err)
        rows = json.loads(out)
        self.assertEqual([row["name"] for row in rows], ["math"])
        code, out, err = invoke(["--home", self.home, "template", "show", "math"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out, "What is {a} * {b}?\n")
        template_file = self.root / "template.txt"
        template_file.write_text("Use {{braces}} and {value}", encoding="utf-8")
        code, _, err = invoke(["--home", self.home, "template", "add", "raw",
                               "--file", str(template_file)])
        self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", self.home, "run", "--template", "math",
                                 "--var", "a=6", "--var", "b=7", "--json"])
        self.assertEqual(code, 0, err)
        task = json.loads(out)
        self.assertEqual(task["status"], "completed")
        self.assertEqual(task["answer"], "42")
        self.assertEqual(task["goal"], "What is 6 * 7?")
        code, _, err = invoke(["--home", self.home, "run", "--template", "math",
                               "--var", "a=6"])
        self.assertEqual(code, 1)
        self.assertIn("missing template variable: b", err)
        code, _, err = invoke(["--home", self.home, "run", "--template", "missing"])
        self.assertEqual(code, 1)
        self.assertIn("unknown template", err)
        code, _, _ = invoke(["--home", self.home, "run", "--template", "math",
                             "--var", "a=6", "extra goal"])
        self.assertEqual(code, 1)
        code, _, _ = invoke(["--home", self.home, "run"])
        self.assertEqual(code, 1)
        code, _, err = invoke(["--home", self.home, "template", "delete", "math"])
        self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "template", "show", "math"])
        self.assertEqual(code, 1)
        self.assertIn("Unknown template", err)
        code, _, _ = invoke(["--home", self.home, "template", "delete", "missing"])
        self.assertEqual(code, 1)

    def test_export_task_markdown_contains_status_answer_and_trace(self):
        code, out, err = invoke(["--home", self.home, "run", "What is 6 * 7?", "--json"])
        self.assertEqual(code, 0, err)
        task_id = json.loads(out)["id"]
        report = self.root / "report.md"
        code, out, err = invoke(["--home", self.home, "export", task_id, str(report)])
        self.assertEqual(code, 0, err)
        self.assertIn("Exported task", out)
        text = report.read_text(encoding="utf-8")
        self.assertIn("# Task report", text)
        self.assertIn("Status: completed", text)
        self.assertIn("## Answer", text)
        self.assertIn("42", text)
        self.assertIn("## Trace", text)
        self.assertIn("subtask_completed", text)
        self.assertIn("## Attempts", text)
        code, _, err = invoke(["--home", self.home, "export", "missing", str(report)])
        self.assertEqual(code, 1)
        self.assertIn("Unknown task", err)

    def test_compare_tasks_shows_answer_token_and_verification_diff(self):
        code, out, err = invoke(["--home", self.home, "run", "What is 6 * 7?", "--json"])
        self.assertEqual(code, 0, err)
        first = json.loads(out)["id"]
        code, out, err = invoke(["--home", self.home, "run",
                                 "What is (10 + 7) * 2?", "--json"])
        self.assertEqual(code, 0, err)
        second = json.loads(out)["id"]
        code, out, err = invoke(["--home", self.home, "compare", first, second])
        self.assertEqual(code, 0, err)
        self.assertIn("## Answer diff", out)
        self.assertIn("-42", out)
        self.assertIn("+34", out)
        self.assertIn("## Tokens", out)
        self.assertIn("prompt_tokens", out)
        self.assertIn("## Verification", out)
        code, out, err = invoke(["--home", self.home, "compare", first, second, "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertFalse(data["answers_equal"])
        self.assertIn("-42", data["answer_diff"])
        self.assertIn("+34", data["answer_diff"])
        self.assertGreater(data["tokens"]["delta"]["total_tokens"], 0)
        self.assertTrue(data["verification"]["changed"])
        code, out, err = invoke(["--home", self.home, "compare", first, first])
        self.assertEqual(code, 0, err)
        self.assertIn("Answers are identical.", out)
        code, _, err = invoke(["--home", self.home, "compare", first, "missing"])
        self.assertEqual(code, 1)
        self.assertIn("Unknown task", err)

    def test_watch_bounded_change_enqueues_one_job(self):
        goal_file = self.root / "goal.txt"
        goal_file.write_text("What is 1 + 1?", encoding="utf-8")
        store = Store(Path(self.home) / "agentlab.db")
        try:
            changed = {"done": False}

            def fake_sleep(_seconds):
                if not changed["done"]:
                    changed["done"] = True
                    goal_file.write_text("What is 6 * 7?", encoding="utf-8")

            result = watch_goal_file(
                store, goal_file, interval=0.0, max_jobs=1, max_polls=4,
                label="watch", sleep=fake_sleep)
            self.assertEqual(result["polls"], 2)
            self.assertEqual(len(result["jobs"]), 1)
            self.assertEqual(result["jobs"][0]["goal"], "What is 6 * 7?")
            jobs = store.list_jobs(limit=10)
            self.assertEqual(len(jobs), 1)
            self.assertEqual(jobs[0]["payload"]["goal"], "What is 6 * 7?")
            self.assertEqual(jobs[0]["label"], "watch")
            self.assertEqual(jobs[0]["status"], "queued")
            no_change = watch_goal_file(
                store, goal_file, interval=0.0, max_polls=1, sleep=fake_sleep)
            self.assertEqual(no_change["jobs"], [])
        finally:
            store.close()
        code, out, err = invoke(["--home", self.home, "watch", str(goal_file),
                                 "--max-polls", "1", "--interval", "0", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["polls"], 1)
        code, _, err = invoke(["--home", self.home, "watch", str(self.root / "missing.txt"),
                               "--max-polls", "1"])
        self.assertEqual(code, 1)
        self.assertIn("watch file not found", err)

    def test_queue_schedule_keeps_job_queued_until_time(self):
        future = 4102444800.0
        code, _, err = invoke(["--home", self.home, "queue", "add", "--goal", "What is 6 * 7?"])
        self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", self.home, "queue", "schedule", "1",
                                 "--at", str(future), "--json"])
        self.assertEqual(code, 0, err)
        job = json.loads(out)
        self.assertEqual(job["status"], "queued")
        self.assertEqual(job["scheduled_at"], future)
        code, out, err = invoke(["--home", self.home, "queue", "list", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)[0]["scheduled_at"], future)
        code, out, err = invoke(["--home", self.home, "queue", "work", "--limit", "1"])
        self.assertEqual(code, 0, err)
        self.assertEqual(out.strip(), "")
        _, listed, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        row = json.loads(listed)[0]
        self.assertEqual((row["status"], row["attempts"]), ("queued", 0))
        code, out, err = invoke(["--home", self.home, "queue", "schedule", "1",
                                 "--at", "0", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["scheduled_at"], 0.0)
        code, out, err = invoke(["--home", self.home, "queue", "work", "--limit", "1"])
        self.assertEqual(code, 0, err)
        self.assertIn("done", out)
        code, _, err = invoke(["--home", self.home, "queue", "schedule", "1",
                               "--at", "2030-01-01T00:00:00Z"])
        self.assertEqual(code, 1)
        self.assertIn("only queued jobs", err)
        code, _, err = invoke(["--home", self.home, "queue", "schedule", "99", "--at", "0"])
        self.assertEqual(code, 1)
        self.assertIn("unknown job", err)
        code, _, err = invoke(["--home", self.home, "queue", "schedule", "1", "--at", "bad"])
        self.assertEqual(code, 1)
        self.assertIn("--at", err)
        code, out, err = invoke(["--home", self.home, "queue", "add", "--goal", "What is 2 + 2?",
                                 "--at", "2030-01-01T00:00:00Z"])
        self.assertEqual(code, 0, err)
        self.assertIn("Queued job", out)
        _, listed, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        scheduled = [item for item in json.loads(listed) if item["payload"]["goal"] == "What is 2 + 2?"][0]
        self.assertEqual(scheduled["scheduled_at"], 1893456000.0)

    def test_webhook_posts_job_finished_and_failures_do_not_block(self):
        received = []
        done = threading.Event()

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0"))
                received.append(json.loads(self.rfile.read(length).decode("utf-8")))
                done.set()
                self.send_response(204)
                self.end_headers()

            def log_message(self, *args):
                return

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            port = server.server_address[1]
            invoke(["--home", self.home, "queue", "add", "--goal", "What is 6 * 7?", "--label", "hook"])
            code, _, err = invoke(["--home", self.home, "queue", "work", "--limit", "1",
                                   "--webhook-url", f"http://127.0.0.1:{port}/hook"])
            self.assertEqual(code, 0, err)
            self.assertTrue(done.wait(2.0))
            self.assertEqual(len(received), 1)
            event = received[0]
            self.assertEqual(event["event"], "job_finished")
            self.assertEqual(event["job_id"], 1)
            self.assertEqual(event["status"], "done")
            self.assertEqual(event["label"], "hook")
            self.assertEqual(event["result_task_id"], "job_1")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)
        invoke(["--home", self.home, "queue", "add", "--goal", "What is 8 + 1?"])
        code, out, err = invoke(["--home", self.home, "queue", "work", "--limit", "1",
                                 "--webhook-url", "ftp://example.invalid/hook"])
        self.assertEqual(code, 0, err)
        self.assertIn("done", out)
        self.assertIn("webhook failed", err)
        self.assertIn("http:// or https://", err)
        invoke(["--home", self.home, "queue", "add", "--goal", "What is 3 + 3?"])
        with patch.dict(os.environ, {"AGENTLAB_WEBHOOK_URL": "http://127.0.0.1:1/hook"}):
            code, out, err = invoke(["--home", self.home, "queue", "work", "--limit", "1"])
        self.assertEqual(code, 0, err)
        self.assertIn("done", out)
        self.assertIn("webhook failed", err)
        _, listed, _ = invoke(["--home", self.home, "queue", "list", "--status", "failed", "--json"])
        self.assertEqual(json.loads(listed), [])

    def test_archive_export_and_import_preserve_ids(self):
        code, out, err = invoke(["--home", self.home, "run", "What is 6 * 7?", "--json"])
        self.assertEqual(code, 0, err)
        first_id = json.loads(out)["id"]
        code, out, err = invoke(["--home", self.home, "run", "What is 8 + 1?", "--json"])
        self.assertEqual(code, 0, err)
        second_id = json.loads(out)["id"]
        archive = self.root / "tasks.jsonl"
        code, out, err = invoke(["--home", self.home, "archive", "export", str(archive), "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["tasks"], 2)
        lines = [json.loads(line) for line in archive.read_text(encoding="utf-8").splitlines()]
        self.assertEqual({line["task"]["id"] for line in lines}, {first_id, second_id})
        store = Store(Path(self.home) / "agentlab.db")
        try:
            store._conn.execute(
                "UPDATE tasks SET created_at=? WHERE id=?",
                ("2020-01-01T00:00:00+00:00", first_id))
            store._conn.commit()
        finally:
            store.close()
        old_archive = self.root / "old.jsonl"
        code, out, err = invoke(["--home", self.home, "archive", "export", str(old_archive),
                                 "--older-than-days", "30", "--status", "completed", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["tasks"], 1)
        other_home = str(self.root / "other-home")
        code, out, err = invoke(["--home", other_home, "archive", "import", str(archive), "--json"])
        self.assertEqual(code, 0, err)
        counts = json.loads(out)
        self.assertEqual(counts["tasks"], 2)
        self.assertEqual(counts["subtasks"], 2)
        self.assertEqual(counts["attempts"], 2)
        self.assertGreaterEqual(counts["events"], 2)
        code, out, err = invoke(["--home", other_home, "status", "--json"])
        self.assertEqual(code, 0, err)
        tasks = json.loads(out)
        self.assertEqual({task["id"] for task in tasks}, {first_id, second_id})
        self.assertEqual({task["id"]: task["answer"] for task in tasks},
                         {first_id: "42", second_id: "9"})
        source_store = Store(Path(self.home) / "agentlab.db")
        target_store = Store(Path(other_home) / "agentlab.db")
        try:
            for task_id in (first_id, second_id):
                self.assertEqual([row["id"] for row in source_store.list_attempts(task_id)],
                                 [row["id"] for row in target_store.list_attempts(task_id)])
                self.assertEqual([row["id"] for row in source_store.list_events(task_id)],
                                 [row["id"] for row in target_store.list_events(task_id)])
        finally:
            source_store.close()
            target_store.close()
        code, out, err = invoke(["--home", other_home, "archive", "import", str(archive), "--json"])
        self.assertEqual(code, 0, err)
        _, listed, _ = invoke(["--home", other_home, "status", "--json"])
        self.assertEqual(len(json.loads(listed)), 2)
        code, _, err = invoke(["--home", other_home, "archive", "import", str(self.root / "missing.jsonl")])
        self.assertEqual(code, 1)
        self.assertIn("archive file not found", err)
        bad = self.root / "bad.jsonl"
        bad.write_text("not-json\n", encoding="utf-8")
        code, _, err = invoke(["--home", other_home, "archive", "import", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("archive line 1", err)
        invalid = self.root / "invalid.jsonl"
        invalid.write_text('{"version": 2, "task": {"id": "x"}}\n', encoding="utf-8")
        code, _, err = invoke(["--home", other_home, "archive", "import", str(invalid)])
        self.assertEqual(code, 1)
        self.assertIn("version 1", err)
        code, _, err = invoke(["--home", self.home, "archive", "export", str(old_archive),
                               "--older-than-days", "-1"])
        self.assertEqual(code, 1)

    def test_profiles_isolate_budget_and_policy_values(self):
        policy = {"explore": {"code": 3}, "prompt_strategy": "fixed_base"}
        code, out, err = invoke([
            "--home", self.home, "profile", "set", "small", "--max-tokens", "900",
            "--max-parallel", "2", "--policy-json", json.dumps(policy), "--json"])
        self.assertEqual(code, 0, err)
        small = json.loads(out)
        self.assertEqual(small["name"], "small")
        self.assertEqual(small["budget"]["max_tokens"], 900)
        self.assertEqual(small["budget"]["max_parallel"], 2)
        self.assertEqual(small["policy"], policy)
        code, out, err = invoke(["--home", self.home, "profile", "set", "big",
                                 "--max-tokens", "9000", "--json"])
        self.assertEqual(code, 0, err)
        big = json.loads(out)
        self.assertEqual(big["budget"]["max_tokens"], 9000)
        self.assertEqual(big["budget"]["max_parallel"], 4)
        self.assertEqual(big["policy"], {"explore": {"code": 2}, "prompt_strategy": "ucb"})
        code, out, err = invoke(["--home", self.home, "profile", "list", "--json"])
        self.assertEqual(code, 0, err)
        rows = json.loads(out)
        self.assertEqual([row["name"] for row in rows], ["big", "small"])
        by_name = {row["name"]: row for row in rows}
        self.assertEqual(by_name["small"]["budget"]["max_tokens"], 900)
        self.assertEqual(by_name["big"]["budget"]["max_tokens"], 9000)
        code, out, err = invoke(["--home", self.home, "profile", "show", "small", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["policy"], policy)
        code, _, err = invoke(["--home", self.home, "profile", "show", "missing"])
        self.assertEqual(code, 1)
        self.assertIn("Unknown profile", err)
        code, out, err = invoke(["--home", self.home, "--profile", "small", "run",
                                 "What is 6 * 7?", "--json"])
        self.assertEqual(code, 0, err)
        task_id = json.loads(out)["id"]
        code, out, err = invoke(["--home", self.home, "status", task_id, "--json"])
        self.assertEqual(code, 0, err)
        config = json.loads(out)["task"]["config"]
        self.assertEqual(config["budget"]["max_tokens"], 900)
        self.assertEqual(config["budget"]["max_parallel"], 2)
        self.assertEqual(config["policy"], policy)
        with patch.dict(os.environ, {"AGENTLAB_PROFILE": "big"}):
            code, out, err = invoke(["--home", self.home, "run", "What is 8 + 1?", "--json"])
        self.assertEqual(code, 0, err)
        task_id = json.loads(out)["id"]
        code, out, err = invoke(["--home", self.home, "status", task_id, "--json"])
        self.assertEqual(code, 0, err)
        config = json.loads(out)["task"]["config"]
        self.assertEqual(config["budget"]["max_tokens"], 9000)
        self.assertEqual(config["budget"]["max_parallel"], 4)
        self.assertEqual(config["policy"]["prompt_strategy"], "ucb")
        code, out, err = invoke(["--home", self.home, "profile", "set", "small",
                                 "--max-cost-usd", "0.5", "--json"])
        self.assertEqual(code, 0, err)
        updated = json.loads(out)
        self.assertEqual(updated["budget"]["max_tokens"], 900)
        self.assertEqual(updated["budget"]["max_cost_usd"], 0.5)
        code, _, err = invoke(["--home", self.home, "profile", "set", "bad name"])
        self.assertEqual(code, 1)
        self.assertIn("profile name", err)
        code, _, err = invoke(["--home", self.home, "profile", "set", "badpolicy",
                               "--policy-json", "{"])
        self.assertEqual(code, 1)
        self.assertIn("--policy-json", err)
        code, _, err = invoke(["--home", self.home, "--profile", "missing", "run",
                               "What is 6 * 7?"])
        self.assertEqual(code, 1)
        self.assertIn("unknown profile", err)
        code, out, err = invoke(["--home", self.home, "profile", "delete", "small"])
        self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "profile", "delete", "small"])
        self.assertEqual(code, 1)
        code, out, err = invoke(["--home", self.home, "profile", "show", "big"])
        self.assertEqual(code, 0, err)
        self.assertIn("Profile: big", out)

    def test_quickstart_is_idempotent_and_offline(self):
        env = {"AGENTLAB_BASE_URL": "http://127.0.0.1:9", "AGENTLAB_MODEL": "unreachable"}
        with patch.dict(os.environ, env):
            code, out, err = invoke(["--home", self.home, "quickstart", "--json"])
            self.assertEqual(code, 0, err)
            first = json.loads(out)
            self.assertEqual(first["task_id"], "quickstart_demo")
            self.assertEqual(first["status"], "completed")
            self.assertEqual(first["answer"], "42")
            self.assertEqual(Path(first["home"]).resolve(), Path(self.home).resolve())
            self.assertEqual(len(first["next_steps"]), 3)
            code, out2, err = invoke(["--home", self.home, "quickstart", "--json"])
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out2), first)
        _, listed, _ = invoke(["--home", self.home, "status", "--json"])
        tasks = json.loads(listed)
        self.assertEqual(len(tasks), 1)
        self.assertEqual(tasks[0]["id"], "quickstart_demo")
        _, jobs, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        self.assertEqual(json.loads(jobs), [])
        code, out, err = invoke(["--home", self.home, "quickstart"])
        self.assertEqual(code, 0, err)
        self.assertIn("Quickstart complete (offline).", out)
        self.assertIn("First run: quickstart_demo status=completed answer=42", out)
        _, listed, _ = invoke(["--home", self.home, "status", "--json"])
        self.assertEqual(len(json.loads(listed)), 1)

    def test_task_rename_and_delete_keep_subtask_references_consistent(self):
        code, out, err = invoke(["--home", self.home, "queue", "add", "--goal", "What is 6 * 7?",
                                 "--json"])
        self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "queue", "work", "--limit", "1"])
        self.assertEqual(code, 0, err)
        _, listed, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        job = json.loads(listed)[0]
        old_id = job["result_task_id"]
        store = Store(Path(self.home) / "agentlab.db")
        try:
            self.assertGreater(len(store.list_subtasks(old_id)), 0)
            self.assertGreater(len(store.list_attempts(old_id)), 0)
            self.assertGreater(len(store.list_events(old_id)), 0)
        finally:
            store.close()
        code, out, err = invoke(["--home", self.home, "task", "rename", old_id,
                                 "renamed-task", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["task"]["id"], "renamed-task")
        self.assertEqual(data["subtasks"], 1)
        code, out, err = invoke(["--home", self.home, "status", "renamed-task", "--json"])
        self.assertEqual(code, 0, err)
        status_data = json.loads(out)
        self.assertEqual(status_data["task"]["id"], "renamed-task")
        self.assertTrue(all(row["task_id"] == "renamed-task"
                            for row in status_data["subtasks"]))
        self.assertTrue(all(row["task_id"] == "renamed-task"
                            for row in status_data["attempts"]))
        _, listed, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        self.assertEqual(json.loads(listed)[0]["result_task_id"], "renamed-task")
        code, _, err = invoke(["--home", self.home, "status", old_id])
        self.assertEqual(code, 1)
        code, out, err = invoke(["--home", self.home, "task", "rename", "renamed-task",
                                 "--goal", "What is 7 * 7?", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["task"]["goal"], "What is 7 * 7?")
        code, _, err = invoke(["--home", self.home, "task", "rename", "renamed-task",
                               "renamed-task"])
        self.assertEqual(code, 1)
        self.assertIn("unchanged", err)
        invoke(["--home", self.home, "run", "What is 2 + 2?", "--json"])
        _, listed, _ = invoke(["--home", self.home, "status", "--json"])
        other_id = next(row["id"] for row in json.loads(listed) if row["id"] != "renamed-task")
        code, _, err = invoke(["--home", self.home, "task", "rename", other_id,
                               "renamed-task"])
        self.assertEqual(code, 1)
        self.assertIn("already exists", err)
        with patch("builtins.input", return_value="n"):
            code, _, err = invoke(["--home", self.home, "task", "delete", "renamed-task"])
        self.assertEqual(code, 1)
        self.assertIn("aborted", err)
        code, out, err = invoke(["--home", self.home, "--yes", "task", "delete",
                                 "renamed-task", "--json"])
        self.assertEqual(code, 0, err)
        counts = json.loads(out)
        self.assertEqual(counts["subtasks"], 1)
        self.assertGreaterEqual(counts["attempts"], 1)
        self.assertGreaterEqual(counts["events"], 1)
        code, _, err = invoke(["--home", self.home, "status", "renamed-task"])
        self.assertEqual(code, 1)
        store = Store(Path(self.home) / "agentlab.db")
        try:
            self.assertEqual(store.list_subtasks("renamed-task"), [])
            self.assertEqual(store.list_attempts("renamed-task"), [])
            self.assertEqual(store.list_events("renamed-task"), [])
            self.assertEqual(len(store.list_jobs()), 1)
            self.assertIsNone(store.list_jobs()[0]["result_task_id"])
        finally:
            store.close()
        code, _, err = invoke(["--home", self.home, "task", "delete", "missing"])
        self.assertEqual(code, 1)
        self.assertIn("Unknown task", err)

    def test_init_force_requires_confirmation_and_keeps_existing_db(self):
        code, out, err = invoke(["--home", self.home, "init"])
        self.assertEqual(code, 0, err)
        self.assertIn("offline-v1", out)
        invoke(["--home", self.home, "run", "What is 6 * 7?", "--json"])
        db_path = Path(self.home) / "agentlab.db"
        code, out, err = invoke(["--home", self.home, "init"])
        self.assertEqual(code, 0, err)
        self.assertIn("Already initialized", out)
        _, listed, _ = invoke(["--home", self.home, "status", "--json"])
        self.assertEqual(len(json.loads(listed)), 1)
        before = db_path.read_bytes()
        with patch("builtins.input", return_value="n"):
            code, _, err = invoke(["--home", self.home, "init", "--force"])
        self.assertEqual(code, 1)
        self.assertIn("aborted", err)
        self.assertEqual(db_path.read_bytes(), before)
        _, listed, _ = invoke(["--home", self.home, "status", "--json"])
        self.assertEqual(len(json.loads(listed)), 1)
        code, up, err = invoke(["--home", self.home, "--yes", "init", "--force"])
        self.assertEqual(code, 0, err)
        self.assertIn("offline-v1", up)
        _, listed, _ = invoke(["--home", self.home, "status", "--json"])
        self.assertEqual(json.loads(listed), [])

    @unittest.skipUnless(config_module.tomllib is not None, "tomllib requires Python 3.11+")
    def test_agentlab_toml_config_and_cli_flag_override(self):
        config = self.root / "agentlab.toml"
        config.write_text(
            "[budget]\nmax_tokens = 5000\nmax_parallel = 2\nmax_attempts = 2\n"
            "[policy]\nprompt_strategy = \"fixed_base\"\n"
            "[policy.explore]\ncode = 3\n"
            "[backend]\nbase_url = \"http://127.0.0.1:9/v1\"\n"
            "model = \"cfg-model\"\nmodel_quality = 0.77\n"
            "api_key = \"local-dummy-key\"\n",
            encoding="utf-8",
        )
        code, out, err = invoke(["--home", self.home, "--config", str(config),
                                 "run", "What is 6 * 7?", "--offline-only", "--json"])
        self.assertEqual(code, 0, err)
        task = json.loads(out)
        self.assertEqual(task["status"], "completed")
        self.assertEqual(task["config"]["budget"]["max_tokens"], 5000)
        self.assertEqual(task["config"]["budget"]["max_parallel"], 2)
        self.assertEqual(task["config"]["policy"]["prompt_strategy"], "fixed_base")
        self.assertEqual(task["config"]["policy"]["explore"], {"code": 3})
        code, out, err = invoke(["--home", self.home, "--config", str(config),
                                 "run", "What is 8 + 8?", "--offline-only",
                                 "--max-tokens", "9000", "--max-parallel", "3", "--json"])
        self.assertEqual(code, 0, err)
        overridden = json.loads(out)["config"]["budget"]
        self.assertEqual(overridden["max_tokens"], 9000)
        self.assertEqual(overridden["max_parallel"], 3)
        self.assertEqual(overridden["max_attempts"], 2)
        code, out, err = invoke(["--home", self.home, "--config", str(config),
                                 "config", "show", "--json"])
        self.assertEqual(code, 0, err)
        shown = json.loads(out)
        self.assertEqual(shown["config_path"], str(config))
        self.assertEqual(shown["budget"]["max_tokens"], 5000)
        self.assertEqual(shown["policy"]["prompt_strategy"], "fixed_base")
        self.assertEqual(shown["backend"]["api_key"], "***")
        names = [row["name"] for row in shown["router"]]
        self.assertIn("offline-v1", names)
        self.assertIn("api:cfg-model", names)
        bad = self.root / "bad.toml"
        bad.write_text("[budget]\nmax_tokens = 0\n", encoding="utf-8")
        code, _, err = invoke(["--home", self.home, "--config", str(bad),
                               "config", "show"])
        self.assertEqual(code, 1)
        self.assertIn("invalid [budget]", err)
        bad.write_text("[unknown]\nx = 1\n", encoding="utf-8")
        code, _, err = invoke(["--home", self.home, "--config", str(bad),
                               "config", "show"])
        self.assertEqual(code, 1)
        self.assertIn("unknown config section", err)
        code, _, err = invoke(["--home", self.home, "--config", str(self.root / "none.toml"),
                               "config", "show"])
        self.assertEqual(code, 1)
        self.assertIn("config file not found", err)

    def test_trace_jsonl_matches_event_count(self):
        code, out, err = invoke(["--home", self.home, "run", "What is 6 * 7?", "--json"])
        self.assertEqual(code, 0, err)
        task_id = json.loads(out)["id"]
        code, out, err = invoke(["--home", self.home, "trace", task_id,
                                 "--limit", "1000", "--json"])
        self.assertEqual(code, 0, err)
        events = json.loads(out)["events"]
        self.assertGreater(len(events), 0)
        code, out, err = invoke(["--home", self.home, "trace", task_id,
                                 "--limit", "1000", "--format", "jsonl"])
        self.assertEqual(code, 0, err)
        lines = [line for line in out.splitlines() if line.strip()]
        self.assertEqual(len(lines), len(events))
        decoded = [json.loads(line) for line in lines]
        self.assertEqual([row["id"] for row in decoded], [row["id"] for row in events])
        self.assertEqual([row["type"] for row in decoded], [row["type"] for row in events])
        self.assertTrue(all("data" in row for row in decoded))
        code, out, err = invoke(["--home", self.home, "trace", task_id,
                                 "--format", "jsonl", "--event-type", "subtask_completed"])
        self.assertEqual(code, 0, err)
        filtered = [json.loads(line) for line in out.splitlines() if line.strip()]
        self.assertGreater(len(filtered), 0)
        self.assertTrue(all(row["type"] == "subtask_completed" for row in filtered))
        code, _, err = invoke(["--home", self.home, "trace", task_id,
                               "--json", "--format", "jsonl"])
        self.assertEqual(code, 1)
        self.assertIn("--json", err)

    def test_config_show_is_reproducible_from_args_and_db(self):
        code, first, err = invoke(["--home", self.home, "config", "show", "--json"])
        self.assertEqual(code, 0, err)
        code, second, err = invoke(["--home", self.home, "config", "show", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(first, second)
        data = json.loads(first)
        self.assertIsNone(data["config_path"])
        self.assertEqual(data["budget"]["max_tokens"], 20000)
        self.assertEqual(data["policy"]["prompt_strategy"], "ucb")
        self.assertIn("offline-v1", [row["name"] for row in data["router"]])
        invoke(["--home", self.home, "profile", "set", "small", "--max-tokens", "555"])
        code, out, err = invoke(["--home", self.home, "--profile", "small",
                                 "config", "show", "--max-tokens", "7777", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertEqual(data["profile"], "small")
        self.assertEqual(data["budget"]["max_tokens"], 7777)
        code, out, err = invoke(["--home", self.home, "config", "show"])
        self.assertEqual(code, 0, err)
        self.assertIn("Router profiles:", out)
        self.assertIn("offline-v1", out)

    def test_cli_exit_codes_for_success_pause_budget_error_and_lease(self):
        code, out, err = invoke(["--home", self.home, "run", "What is 6 * 7?", "--json"])
        self.assertEqual(code, 0, err)
        goal = ("Complete all parts. Report as part1=<answer> | part2=<answer>.\n"
                "(1) Calculate: 6 * 7.\n(2) Calculate: 2 + 2.")
        code, out, err = invoke(["--home", self.home, "run", "--max-steps", "1",
                                 "--max-parallel", "1", goal])
        self.assertEqual(code, 2, err)
        self.assertIn("Status: paused", out)
        code, out, err = invoke(["--home", self.home, "run", "--max-tokens", "1",
                                 "What is 12 * 12?"])
        self.assertEqual(code, 3, err)
        self.assertIn("budget", out.lower())
        self.assertIn("Next: agentlab resume", out)
        budget_home = str(self.root / "budget-home")
        invoke(["--home", budget_home, "queue", "add", "--goal", "What is 6 * 7?"])
        with patch.object(Store, "update_job", return_value=False):
            code, out, err = invoke(["--home", budget_home, "queue", "work", "--limit", "1"])
        self.assertEqual(code, 4, err)
        self.assertIn("lease lost", err)
        self.assertIn("Next: agentlab queue list", err)
        code, _, err = invoke(["--home", self.home, "status", "missing"])
        self.assertEqual(code, 1)
        self.assertIn("Next: agentlab status", err)

    def test_global_quiet_verbose_keep_json_byte_identical(self):
        argv = ["--home", self.home, "run", "--dry-run", "What is 6 * 7?", "--json"]
        code, normal_json, err = invoke(argv)
        self.assertEqual(code, 0, err)
        code, quiet_json, err = invoke(["--home", self.home, "--quiet"] + argv[2:])
        self.assertEqual(code, 0, err)
        code, verbose_json, err = invoke(["--home", self.home, "--verbose"] + argv[2:])
        self.assertEqual(code, 0, err)
        self.assertEqual(normal_json, quiet_json)
        self.assertEqual(normal_json, verbose_json)
        text_argv = ["--home", self.home, "run", "--dry-run", "What is 6 * 7?"]
        code, normal_text, err = invoke(text_argv)
        self.assertEqual(code, 0, err)
        code, quiet_text, err = invoke(["--home", self.home, "--quiet"] + text_argv[2:])
        self.assertEqual(code, 0, err)
        self.assertEqual(quiet_text, "")
        code, verbose_text, err = invoke(["--home", self.home, "--verbose"] + text_argv[2:])
        self.assertEqual(code, 0, err)
        self.assertIn("[verbose]", verbose_text)
        self.assertGreater(len(verbose_text.splitlines()), len(normal_text.splitlines()))
        code, _, err = invoke(["--home", self.home, "--quiet", "--verbose", "status"])
        self.assertEqual(code, 1)
        self.assertIn("not allowed with argument", err)
        self.assertIn("Next: ", err)

    def test_completion_bash_and_zsh_include_all_parser_commands_and_options(self):
        parser = build_parser()
        commands: list[str] = []
        options: set[str] = set()

        def walk(current, prefix=""):
            for action in current._actions:
                for opt in action.option_strings:
                    options.add(opt)
                if hasattr(action, "choices") and isinstance(action.choices, dict):
                    for name, child in action.choices.items():
                        path = f"{prefix} {name}".strip()
                        commands.append(path)
                        walk(child, path)

        walk(parser)
        for shell, marker in (("bash", "complete -F _agentlab_completion agentlab"),
                              ("zsh", "#compdef agentlab")):
            code, out, err = invoke(["completion", shell])
            self.assertEqual(code, 0, err)
            self.assertIn(marker, out)
            for path in commands:
                self.assertIn(f"# command: {path}", out)
                for word in path.split():
                    self.assertIn(word, out)
            for option in options:
                self.assertIn(option, out)

    def test_status_follow_polls_and_stops_cleanly_on_interrupt(self):
        code, out, err = invoke(["--home", self.home, "run", "What is 6 * 7?", "--json"])
        self.assertEqual(code, 0, err)
        task_id = json.loads(out)["id"]
        store = Store(Path(self.home) / "agentlab.db")
        try:
            store.update_task(task_id, status="running")
        finally:
            store.close()
        polls = {"count": 0}

        def finish_on_sleep(_seconds):
            polls["count"] += 1
            store = Store(Path(self.home) / "agentlab.db")
            try:
                store.update_task(task_id, status="completed")
            finally:
                store.close()

        with patch("agentlab.cli.time.sleep", side_effect=finish_on_sleep):
            code, out, err = invoke(["--home", self.home, "status", task_id,
                                     "--follow", "--poll-interval", "0.01"])
        self.assertEqual(code, 0, err)
        self.assertEqual(polls["count"], 1)
        self.assertIn(f"{task_id} status=running", out)
        self.assertIn(f"{task_id} status=completed", out)
        self.assertIn("Status: completed", out)
        store = Store(Path(self.home) / "agentlab.db")
        try:
            store.update_task(task_id, status="running")
        finally:
            store.close()
        with patch("agentlab.cli.time.sleep", side_effect=KeyboardInterrupt):
            code, out, err = invoke(["--home", self.home, "status", task_id,
                                     "--follow", "--poll-interval", "0.01"])
        self.assertEqual(code, 130)
        self.assertIn("Interrupted while following", err)
        self.assertIn("Next: agentlab status", err)
        self.assertNotIn("Traceback", err)
        code, _, err = invoke(["--home", self.home, "status", "--follow"])
        self.assertEqual(code, 1)
        self.assertIn("status --follow needs a task_id", err)
        self.assertIn("Next: agentlab", err)

    def test_cli_errors_include_next_step_hints_for_pause_budget_and_lease(self):
        goal = ("Complete all parts. Report as part1=<answer> | part2=<answer>.\n"
                "(1) Calculate: 6 * 7.\n(2) Calculate: 2 + 2.")
        code, out, err = invoke(["--home", self.home, "run", "--max-steps", "1",
                                 "--max-parallel", "1", goal])
        self.assertEqual(code, 2, err)
        self.assertIn("Next: agentlab resume", out)
        code, out, err = invoke(["--home", self.home, "run", "--max-tokens", "1",
                                 "What is 13 * 13?"])
        self.assertEqual(code, 3, err)
        self.assertIn("--max-tokens", out)
        self.assertIn("Next: agentlab resume", out)
        lease_home = str(self.root / "lease-home")
        invoke(["--home", lease_home, "queue", "add", "--goal", "What is 6 * 7?"])
        with patch.object(Store, "update_job", return_value=False):
            code, out, err = invoke(["--home", lease_home, "queue", "work", "--limit", "1"])
        self.assertEqual(code, 4, err)
        self.assertIn("Next: agentlab queue list --verbose", err)
        code, out, err = invoke(["--home", self.home, "run", "--template", "missing"])
        self.assertEqual(code, 1)
        self.assertIn("Next: agentlab template list", err)
        code, out, err = invoke(["--home", self.home, "--profile", "missing",
                                 "run", "What is 6 * 7?"])
        self.assertEqual(code, 1)
        self.assertIn("Next: agentlab profile list", err)

    def test_doctor_fix_repairs_home_old_jobs_columns_and_wal_idempotently(self):
        code, out, err = invoke(["--home", self.home, "doctor", "--fix", "--json"])
        self.assertEqual(code, 0, err)
        first = json.loads(out)
        self.assertTrue(first["ok"])
        self.assertTrue(any("created home directory" in action for action in first["fix"]))
        code, out2, err = invoke(["--home", self.home, "doctor", "--fix", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out2)["fix"], [])
        old_home = self.root / "old-home"
        old_home.mkdir()
        db_path = old_home / "agentlab.db"
        conn = sqlite3.connect(db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute(
            "CREATE TABLE jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, "
            "payload_json TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'queued', "
            "result_task_id TEXT, error TEXT, label TEXT, created_at TEXT NOT NULL, "
            "updated_at TEXT NOT NULL)")
        conn.execute(
            "INSERT INTO jobs(kind,payload_json,status,label,created_at,updated_at) "
            "VALUES('run',?,'queued','legacy','2026-01-01T00:00:00+00:00',"
            "'2026-01-01T00:00:00+00:00')", (json.dumps({"goal": "What is 2 + 2?"}),))
        conn.commit()
        wal_path = Path(str(db_path) + "-wal")
        self.assertGreater(wal_path.stat().st_size, 0)
        try:
            code, out, err = invoke(["--home", str(old_home), "doctor", "--fix", "--json"])
            self.assertEqual(code, 0, err)
            data = json.loads(out)
            self.assertTrue(any("added missing jobs columns" in action for action in data["fix"]))
            self.assertTrue(any("checkpointed WAL sidecar" in action for action in data["fix"]))
            store = Store(db_path)
            try:
                job = store.get_job(1)
                self.assertIsNotNone(job)
                self.assertEqual(job["payload"]["goal"], "What is 2 + 2?")
                self.assertEqual(job["label"], "legacy")
                self.assertEqual(job["attempts"], 0)
                self.assertIsNone(job["scheduled_at"])
                self.assertEqual(store.integrity_check(), "ok")
            finally:
                store.close()
            code, out, err = invoke(["--home", str(old_home), "doctor", "--fix", "--json"])
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["fix"], [])
            store = Store(db_path)
            try:
                self.assertEqual(store.get_job(1)["payload"]["goal"], "What is 2 + 2?")
            finally:
                store.close()
        finally:
            conn.close()
        code, out, err = invoke(["--home", str(old_home), "doctor", "--fix"])
        self.assertEqual(code, 0, err)
        self.assertIn("Fix: nothing to repair", out)

    def test_queue_work_until_done_time_limit_and_sigterm_releases_lease(self):
        for goal in ("What is 2 + 2?", "What is 6 * 7?", "What is 8 + 1?"):
            code, _, err = invoke(["--home", self.home, "queue", "add", "--goal", goal])
            self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "queue", "work", "--until-done",
                               "--limit", "1", "--offline-only"])
        self.assertEqual(code, 0, err)
        _, listed, _ = invoke(["--home", self.home, "queue", "list", "--json"])
        jobs = json.loads(listed)
        self.assertEqual(len(jobs), 3)
        self.assertTrue(all(job["status"] == "done" for job in jobs))
        slow_home = str(self.root / "slow-home")
        invoke(["--home", slow_home, "queue", "add", "--goal", "What is 1 + 1?"])
        invoke(["--home", slow_home, "queue", "add", "--goal", "What is 2 + 2?"])

        def slow_run(_app, _goal, **kwargs):
            time.sleep(0.06)
            return {"id": kwargs.get("task_id") or "job_slow", "status": "completed",
                    "answer": "slow"}

        with patch.object(AgentLab, "run", slow_run):
            code, _, err = invoke(["--home", slow_home, "queue", "work", "--until-done",
                                   "--time-limit", "0.02", "--offline-only"])
        self.assertEqual(code, 0, err)
        _, listed, _ = invoke(["--home", slow_home, "queue", "list", "--json"])
        jobs = json.loads(listed)
        self.assertEqual(sum(1 for job in jobs if job["status"] == "done"), 1)
        self.assertEqual(sum(1 for job in jobs if job["status"] == "queued"), 1)
        code, _, err = invoke(["--home", slow_home, "queue", "work", "--time-limit", "-1"])
        self.assertEqual(code, 1)
        self.assertIn("time_limit", err)
        sig_home = str(self.root / "sig-home")
        invoke(["--home", sig_home, "queue", "add", "--goal", "What is 3 + 3?"])

        def signal_run(_app, _goal, **kwargs):
            cancel_check = kwargs.get("cancel_check")
            self.assertIsNotNone(cancel_check)
            os.kill(os.getpid(), signal.SIGTERM)
            self.assertTrue(cancel_check())
            return {"id": kwargs.get("task_id") or "job_sig", "status": "paused",
                    "error": "cancelled by user"}

        with patch.object(AgentLab, "run", signal_run):
            code, _, err = invoke(["--home", sig_home, "queue", "work", "--until-done",
                                   "--offline-only"])
        self.assertEqual(code, 0, err)
        _, listed, _ = invoke(["--home", sig_home, "queue", "list", "--json"])
        jobs = json.loads(listed)
        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0]["status"], "cancelled")
        self.assertIsNone(jobs[0]["lease_owner"])
        self.assertIsNone(jobs[0]["lease_expires_at"])

    def test_dry_run_shows_cost_and_token_estimate_without_model_call(self):
        env = {
            "AGENTLAB_BASE_URL": "http://127.0.0.1:9", "AGENTLAB_MODEL": "fake-model",
            "AGENTLAB_PROMPT_COST_PER_1K": "1.0", "AGENTLAB_COMPLETION_COST_PER_1K": "2.0",
        }
        with patch.dict(os.environ, env):
            code, out, err = invoke(
                ["--home", self.home, "run", "--dry-run", "--json", "Calculate: 6 * 7."])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertTrue(data["dry_run"])
        self.assertEqual(data["model_calls"], 0)
        self.assertEqual(data["cost_model"], "api:fake-model")
        self.assertGreater(data["estimated_prompt_tokens"], 0)
        self.assertGreater(data["estimated_first_round_cost_usd"], 0)
        self.assertGreater(data["worst_case_cost_usd"], 0)
        self.assertEqual(data["budget_max_cost_usd"], 0.0)
        self.assertTrue(data["fits_cost_budget"])
        self.assertEqual(data["plan_hash"], plan_hash(plan_structured("Calculate: 6 * 7.")))
        validate_plan(Plan.from_dict(data["plan"]))
        _, listed, _ = invoke(["--home", self.home, "status", "--json"])
        self.assertEqual(json.loads(listed), [])
        with patch.dict(os.environ, env):
            code, out, err = invoke(["--home", self.home, "run", "--dry-run",
                                     "--max-cost-usd", "0.000001", "Calculate: 6 * 7."])
        self.assertEqual(code, 0, err)
        self.assertIn("Dry run: no model call was made.", out)
        self.assertIn("Cost estimate:", out)
        self.assertIn("fits=False", out)

    def test_run_from_file_and_stdin_match_direct_plan(self):
        goal = "What is (10 + 7) * 2?"
        code, direct, err = invoke(["--home", self.home, "run", "--dry-run", goal, "--json"])
        self.assertEqual(code, 0, err)
        direct_data = json.loads(direct)
        goal_file = self.root / "goal.txt"
        goal_file.write_text("\n" + goal + "\n", encoding="utf-8")
        code, out, err = invoke(["--home", self.home, "run", "--dry-run",
                                 "--from-file", str(goal_file), "--json"])
        self.assertEqual(code, 0, err)
        file_data = json.loads(out)
        self.assertEqual(file_data["plan_hash"], direct_data["plan_hash"])
        self.assertEqual(file_data["plan"], direct_data["plan"])
        code, out, err = invoke(["--home", self.home, "run", "--dry-run",
                                 "--from-file", "-", "--json"], stdin_text=goal + "\n")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["plan_hash"], direct_data["plan_hash"])
        code, out, err = invoke(["--home", self.home, "run", "--from-file", str(goal_file),
                                 "--json"])
        self.assertEqual(code, 0, err)
        task = json.loads(out)
        self.assertEqual(task["status"], "completed")
        self.assertEqual(task["answer"], "34")
        empty = self.root / "empty-goal.txt"
        empty.write_text("  \n", encoding="utf-8")
        code, _, err = invoke(["--home", self.home, "run", "--from-file", str(empty)])
        self.assertEqual(code, 1)
        self.assertIn("goal file is empty", err)
        code, _, err = invoke(["--home", self.home, "run", "--from-file",
                               str(self.root / "missing-goal.txt")])
        self.assertEqual(code, 1)
        self.assertIn("cannot read goal file", err)
        code, _, err = invoke(["--home", self.home, "run", "--from-file", str(goal_file),
                               "extra goal"])
        self.assertEqual(code, 1)
        self.assertIn("not a combination", err)
        code, _, err = invoke(["--home", self.home, "run", "--from-file", str(goal_file),
                               "--template", "math"])
        self.assertEqual(code, 1)
        self.assertIn("not a combination", err)

    def test_doctor_env_masks_api_keys_and_tokens(self):
        api_key_value = "plain-key-material-12345"
        token_value = "token-material-67890"
        env = {
            "AGENTLAB_API_KEY": api_key_value,
            "AGENTLAB_ACCESS_TOKEN": token_value,
            "AGENTLAB_BASE_URL": "http://user:pass@127.0.0.1:11434/v1",
            "AGENTLAB_MODEL": "qwen-test",
            "OTHER_API_KEY": token_value,
        }
        with patch.dict(os.environ, env):
            code, out, err = invoke(["--home", self.home, "doctor", "--env", "--json"])
        self.assertEqual(code, 0, err)
        entries = {item["name"]: item["value"] for item in json.loads(out)["env"]}
        self.assertEqual(entries["AGENTLAB_API_KEY"], "***")
        self.assertEqual(entries["AGENTLAB_ACCESS_TOKEN"], "***")
        self.assertEqual(entries["AGENTLAB_MODEL"], "qwen-test")
        self.assertEqual(entries["AGENTLAB_BASE_URL"], "http://***@127.0.0.1:11434/v1")
        self.assertNotIn("OTHER_API_KEY", entries)
        for value in (api_key_value, token_value, "user:pass"):
            self.assertNotIn(value, out + err)
        with patch.dict(os.environ, env):
            code, out, err = invoke(["--home", self.home, "doctor", "--env"])
        self.assertEqual(code, 0, err)
        self.assertIn("AGENTLAB_API_KEY=***", out)
        self.assertIn("AGENTLAB_MODEL=qwen-test", out)
        self.assertNotIn(api_key_value, out)
        self.assertNotIn(token_value, out)
        with patch.dict(os.environ, {}, clear=True):
            code, out, err = invoke(["--home", self.home, "doctor", "--env"])
        self.assertEqual(code, 0, err)
        self.assertIn("No AGENTLAB_* variables are set.", out)

    def test_accessible_text_output_and_json_control_char_sanitizing(self):
        code, out, err = invoke(["--home", self.home, "queue", "add",
                                 "--goal", "What is 2 + 2?", "--label",
                                 "Pr\u00fcfung \x1b[31mrot\x07", "--json"])
        self.assertEqual(code, 0, err)
        data = json.loads(out)
        self.assertNotIn("\x1b", out)
        self.assertNotIn("\x07", out)
        self.assertEqual(data["job_id"], 1)
        code, out, err = invoke(["--home", self.home, "queue", "list", "--json"])
        self.assertEqual(code, 0, err)
        jobs = json.loads(out)
        self.assertEqual(jobs[0]["label"], "Pr\u00fcfung rot")
        with patch.dict(os.environ, {"NO_COLOR": "1", "COLUMNS": "80"}, clear=False):
            code, out, err = invoke(["--home", self.home, "queue", "list"])
        self.assertEqual(code, 0, err)
        self.assertIn("Pruefung rot", out)
        self.assertNotIn("\u00fc", out)
        self.assertTrue(out.isascii())
        with patch.dict(os.environ, {"COLUMNS": "24", "NO_COLOR": "1"}, clear=False):
            code, out, err = invoke(["--home", self.home, "queue", "list"])
        self.assertEqual(code, 0, err)
        self.assertTrue(out.isascii())
        self.assertTrue(all(len(line) <= 24 for line in out.splitlines()))

    def test_job_priority_order_and_fifo_within_priority(self):
        store = Store(Path(self.home) / "agentlab.db")
        try:
            low = store.enqueue_job("run", {"goal": "low"}, priority=0)
            high1 = store.enqueue_job("run", {"goal": "high1"}, priority=5)
            high2 = store.enqueue_job("run", {"goal": "high2"}, priority=5)
            neg = store.enqueue_job("run", {"goal": "neg"}, priority=-2)
            with self.assertRaises(ValueError):
                store.enqueue_job("run", {"goal": "bad"}, priority=True)
            first = store.claim_next_job("w1", lease_seconds=30.0)
            self.assertEqual(first["id"], high1)
            self.assertEqual(first["priority"], 5)
            self.assertEqual(store.claim_next_job("w1", lease_seconds=30.0)["id"], high2)
            self.assertEqual(store.claim_next_job("w1", lease_seconds=30.0)["id"], low)
            self.assertEqual(store.claim_next_job("w1", lease_seconds=30.0)["id"], neg)
            self.assertIsNone(store.claim_next_job("w1", lease_seconds=30.0))
            self.assertEqual([e["event_type"] for e in store.list_job_events(high1)],
                             ["enqueued", "claimed"])
            self.assertEqual(store.list_job_events(high1)[1]["data"]["priority"], 5)
        finally:
            store.close()
        code, out, err = invoke(["--home", self.home, "queue", "add", "--goal",
                                 "What is 2 + 2?", "--priority", "7", "--json"])
        self.assertEqual(code, 0, err)
        job_id = json.loads(out)["job_id"]
        code, out, err = invoke(["--home", self.home, "queue", "list", "--json"])
        self.assertEqual(code, 0, err)
        job = [item for item in json.loads(out) if item["id"] == job_id][0]
        self.assertEqual(job["priority"], 7)
        batch = self.root / "priority.jsonl"
        batch.write_text('{"goal": "What is 3 + 3?", "priority": 4}\n', encoding="utf-8")
        code, out, err = invoke(["--home", self.home, "queue", "add", "--batch",
                                 str(batch), "--json"])
        self.assertEqual(code, 0, err)
        store = Store(Path(self.home) / "agentlab.db")
        try:
            batch_job = store.list_jobs()[0]
            self.assertEqual(batch_job["priority"], 4)
        finally:
            store.close()

    def test_heartbeat_failures_warn_after_three_without_losing_job(self):
        store = Store(Path(self.home) / "agentlab.db")
        try:
            job_id = store.enqueue_job("run", {"goal": "heartbeat"})
            claimed = store.claim_next_job("w1", lease_seconds=30.0, now=100.0)
            self.assertEqual(claimed["id"], job_id)
            for index in range(1, 3):
                result = store.record_heartbeat_failure(job_id, "w1", "timeout")
                self.assertTrue(result["ok"])
                self.assertFalse(result["warning"])
                self.assertFalse(result["lost"])
                self.assertEqual(result["heartbeat_failures"], index)
            third = store.record_heartbeat_failure(job_id, "w1", "timeout")
            self.assertTrue(third["warning"])
            self.assertFalse(third["lost"])
            job = store.get_job(job_id)
            self.assertEqual(job["status"], "running")
            self.assertEqual(job["lease_owner"], "w1")
            self.assertEqual(job["heartbeat_failures"], 3)
            events = store.list_job_events(job_id)
            self.assertEqual([e["event_type"] for e in events].count("heartbeat_failed"), 3)
            self.assertEqual([e["event_type"] for e in events].count("heartbeat_warning"), 1)
            warning = [e for e in events if e["event_type"] == "heartbeat_warning"][0]
            self.assertFalse(warning["data"]["job_lost"])
            self.assertEqual(warning["data"]["threshold"], 3)
            # A successful heartbeat resets the counter and the owner can still finish.
            self.assertTrue(store.heartbeat_job(job_id, "w1", lease_seconds=30.0, now=101.0))
            self.assertEqual(store.get_job(job_id)["heartbeat_failures"], 0)
            self.assertTrue(store.update_job(job_id, "done", owner="w1"))
            self.assertEqual(store.get_job(job_id)["status"], "done")
        finally:
            store.close()

    def test_dead_letter_after_failures_requires_manual_retry(self):
        store = Store(Path(self.home) / "agentlab.db")
        try:
            job_id = store.enqueue_job("run", {"goal": "will fail"})
            self.assertEqual(store.claim_next_job("w1", lease_seconds=30.0)["id"], job_id)
            self.assertTrue(store.update_job(job_id, "failed", owner="w1",
                                             error="boom 1", dead_letter_after=2))
            first = store.get_job(job_id)
            self.assertEqual((first["status"], first["failures"], first["dead_letter"]),
                             ("failed", 1, 0))
            self.assertEqual(store.claim_next_job("w1", lease_seconds=30.0), None)
            self.assertTrue(store.update_job(job_id, "queued", error=None))
            self.assertEqual(store.claim_next_job("w1", lease_seconds=30.0)["id"], job_id)
            self.assertTrue(store.update_job(job_id, "failed", owner="w1",
                                             error="boom 2", dead_letter_after=2))
            dead = store.get_job(job_id)
            self.assertEqual((dead["status"], dead["failures"], dead["dead_letter"], dead["error"]),
                             ("failed", 2, 1, "boom 2"))
            # Dead-letter jobs are not replayed automatically.
            self.assertIsNone(store.claim_next_job("w1", lease_seconds=30.0))
            self.assertEqual(store.recover_expired_jobs(now=time.time() + 1000), 0)
            self.assertEqual(store.get_job(job_id)["status"], "failed")
            event_types = [e["event_type"] for e in store.list_job_events(job_id)]
            self.assertEqual(event_types.count("dead_letter"), 1)
            retried = store.retry_job(job_id)
            self.assertEqual((retried["status"], retried["failures"],
                              retried["dead_letter"], retried["error"]),
                             ("queued", 0, 0, None))
            self.assertEqual(store.claim_next_job("w1", lease_seconds=30.0)["id"], job_id)
        finally:
            store.close()
        code, out, err = invoke(["--home", self.home, "queue", "work",
                                 "--dead-letter-after", "0"])
        self.assertEqual(code, 1)
        self.assertIn("dead_letter_after must be a positive integer", err)

    def test_job_events_cover_claim_heartbeat_reclaim_and_finish(self):
        store = Store(Path(self.home) / "agentlab.db")
        try:
            job_id = store.enqueue_job("run", {"goal": "forensics"})
            claimed = store.claim_next_job("victim", lease_seconds=1.0, now=100.0)
            self.assertEqual(claimed["id"], job_id)
            self.assertTrue(store.heartbeat_job(job_id, "victim", lease_seconds=1.0, now=100.5))
            events = store.list_job_events(job_id)
            self.assertEqual([e["event_type"] for e in events],
                             ["enqueued", "claimed", "heartbeat"])
            self.assertEqual(events[1]["data"]["owner"], "victim")
            self.assertEqual(events[1]["data"]["attempt"], 1)
            self.assertEqual(events[2]["data"]["owner"], "victim")
            # Lease expires (stale owner) and a rescuer reclaims the job.
            self.assertEqual(store.recover_expired_jobs(now=200.0), 1)
            reclaimed = store.list_job_events(job_id)[-1]
            self.assertEqual(reclaimed["event_type"], "reclaimed")
            self.assertEqual(reclaimed["data"]["previous_owner"], "victim")
            self.assertEqual(reclaimed["data"]["outcome"], "queued")
            self.assertIsNone(reclaimed["data"]["reclaimed_by"])
            rescuer = store.claim_next_job("rescuer", lease_seconds=30.0, now=200.0)
            self.assertEqual(rescuer["id"], job_id)
            self.assertEqual(rescuer["attempts"], 2)
            self.assertFalse(store.update_job(job_id, "done", owner="victim"))
            self.assertTrue(store.update_job(job_id, "done", owner="rescuer",
                                             result_task_id="task-x"))
            events = store.list_job_events(job_id)
            types = [e["event_type"] for e in events]
            self.assertEqual(types, ["enqueued", "claimed", "heartbeat", "reclaimed",
                                     "claimed", "finished"])
            self.assertEqual(events[-1]["data"]["status"], "done")
            self.assertEqual(events[-1]["data"]["owner"], "rescuer")
            self.assertEqual(events[-1]["data"]["result_task_id"], "task-x")
            self.assertEqual(events[-1]["data"]["attempts"], 2)
            self.assertFalse(events[-1]["data"]["dead_letter"])
        finally:
            store.close()
        code, out, err = invoke(["--home", self.home, "queue", "events", "1", "--json"])
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertEqual(payload["job_id"], 1)
        self.assertEqual(payload["events"][-1]["event_type"], "finished")

    def test_archive_move_old_completed_tasks_shrinks_db_and_keeps_search_consistent(self):
        goals = ["What is 2 + 2?", "What is 6 * 7?", "What is 5 + 5?"]
        for goal in goals:
            code, _, err = invoke(["--home", self.home, "run", goal])
            self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", self.home, "status", "--json"])
        self.assertEqual(code, 0, err)
        tasks = {row["goal"]: row["id"] for row in json.loads(out)}
        old_id = tasks[goals[0]]
        failed_id = tasks[goals[1]]
        recent_id = tasks[goals[2]]
        db_path = Path(self.home) / "agentlab.db"
        conn = sqlite3.connect(str(db_path))
        try:
            old_stamp = "2000-01-01T00:00:00+00:00"
            conn.execute(
                "UPDATE tasks SET status='completed', created_at=?, answer=? WHERE id=?",
                (old_stamp, "X" * 300000, old_id))
            conn.execute(
                "UPDATE tasks SET status='failed', created_at=?, error='boom' WHERE id=?",
                (old_stamp, failed_id))
            conn.commit()
        finally:
            conn.close()
        store = Store(db_path)
        try:
            store.checkpoint_wal()
        finally:
            store.close()
        size_before = db_path.stat().st_size
        archive_file = self.root / "old_completed.jsonl"
        code, out, err = invoke(["--home", self.home, "--yes", "archive", "move",
                                 str(archive_file), "--older-than-days", "30", "--json"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertEqual(result["tasks"], 1)
        self.assertEqual(result["task_ids"], [old_id])
        self.assertEqual(result["deleted"]["tasks"], 1)
        self.assertLess(result["size_after"], size_before)
        self.assertLess(db_path.stat().st_size, size_before)
        lines = archive_file.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["task"]["id"], old_id)
        code, out, err = invoke(["--home", self.home, "status", "--json"])
        self.assertEqual(code, 0, err)
        remaining = {row["id"] for row in json.loads(out)}
        self.assertEqual(remaining, {failed_id, recent_id})
        store = Store(db_path)
        try:
            self.assertIsNone(store.get_task(old_id))
            self.assertEqual(store.list_attempts(old_id), [])
            self.assertEqual(store.list_events(old_id), [])
        finally:
            store.close()
        code, out, _ = invoke(["--home", self.home, "status", "--search", "2 + 2", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), [])
        code, out, _ = invoke(["--home", self.home, "status", "--search", "6 * 7", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual([row["id"] for row in json.loads(out)], [failed_id])
        other_home = self.root / "restored_home"
        code, out, err = invoke(["--home", str(other_home), "archive", "import",
                                 str(archive_file), "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["tasks"], 1)
        code, out, _ = invoke(["--home", str(other_home), "status", "--search", "2 + 2",
                               "--json"])
        self.assertEqual(code, 0)
        self.assertEqual([row["id"] for row in json.loads(out)], [old_id])
        code, out, _ = invoke(["--home", self.home, "archive", "move",
                               str(self.root / "dry.jsonl"), "--dry-run", "--json"])
        self.assertEqual(code, 0)
        dry = json.loads(out)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["deleted"], {})
        self.assertFalse((self.root / "dry.jsonl").exists())

    def test_db_retain_prunes_old_rows_and_protects_running_data(self):
        store = Store(Path(self.home) / "agentlab.db")
        plan = plan_structured("What is 2 + 2?")
        try:
            store.remember_knowledge("rule", "old0", "old unused", source="test")
            store.remember_knowledge("rule", "oldused", "old used", source="test")
            store.remember_knowledge("rule", "new0", "new item", source="test")
            store.create_task("t_run", "What is 2 + 2?", plan, {}, Usage())
            store.update_task("t_run", status="running")
            store.create_task("t_done", "What is 6 * 7?", plan, {}, Usage())
            store.update_task("t_done", status="completed")
            for task_id in ("t_run", "t_done"):
                store.add_attempt(
                    task_id=task_id, subtask_id="s1", role="worker", model="offline",
                    prompt_variant="base", attempt_no=1, prompt_tokens=1,
                    completion_tokens=1, cost_usd=0.0, latency_ms=1.0,
                    verified=True, reward=1.0)
                store.add_event(task_id, "old_event", {"x": 1})
            j_open = store.enqueue_job("run", {"goal": "open"})
            j_done = store.enqueue_job("run", {"goal": "done"})
            store.update_job(j_done, "done")
        finally:
            store.close()
        conn = sqlite3.connect(str(Path(self.home) / "agentlab.db"))
        try:
            old_stamp = "2000-01-01T00:00:00+00:00"
            conn.execute("UPDATE attempts SET created_at=?", (old_stamp,))
            conn.execute("UPDATE events SET created_at=?", (old_stamp,))
            conn.execute("UPDATE job_events SET created_at=?", (old_stamp,))
            conn.execute("UPDATE knowledge SET updated_at=? WHERE key IN ('old0','oldused')",
                         (old_stamp,))
            conn.execute("UPDATE knowledge SET uses=1 WHERE key='oldused'")
            conn.commit()
        finally:
            conn.close()
        args = ["--home", self.home, "db", "retain", "--attempts-days", "7",
                "--events-days", "7", "--job-events-days", "7",
                "--knowledge-days", "7", "--dry-run", "--json"]
        code, out, err = invoke(args)
        self.assertEqual(code, 0, err)
        dry = json.loads(out)
        self.assertTrue(dry["dry_run"])
        self.assertEqual(dry["deleted"], {"attempts": 1, "events": 1,
                                         "job_events": 2, "knowledge": 1})
        self.assertEqual(dry["total"], 5)
        code, out, err = invoke(["--home", self.home, "--yes", "db", "retain",
                                 "--attempts-days", "7", "--events-days", "7",
                                 "--job-events-days", "7", "--knowledge-days", "7",
                                 "--vacuum", "--json"])
        self.assertEqual(code, 0, err)
        result = json.loads(out)
        self.assertFalse(result["dry_run"])
        self.assertEqual(result["deleted"], {"attempts": 1, "events": 1,
                                           "job_events": 2, "knowledge": 1})
        self.assertEqual(result["vacuum"]["integrity"], "ok")
        store = Store(Path(self.home) / "agentlab.db")
        try:
            self.assertEqual(len(store.list_attempts("t_run")), 1)
            self.assertEqual(store.list_attempts("t_done"), [])
            self.assertEqual([e["type"] for e in store.list_events("t_run")], ["old_event"])
            self.assertEqual(store.list_events("t_done"), [])
            self.assertGreaterEqual(len(store.list_job_events(j_open)), 1)
            self.assertEqual(store.list_job_events(j_done), [])
            self.assertEqual({row["key"] for row in store.list_knowledge()},
                             {"oldused", "new0"})
        finally:
            store.close()
        code, _, err = invoke(["--home", self.home, "db", "retain", "--dry-run"])
        self.assertEqual(code, 1)
        self.assertIn("at least one positive", err)

    def test_queue_export_import_roundtrip_without_duplicates(self):
        for goal, priority, label in (("What is 2 + 2?", 5, "alpha"),
                                      ("What is 3 + 3?", 1, None)):
            args = ["--home", self.home, "queue", "add", "--goal", goal,
                    "--priority", str(priority), "--json"]
            if label:
                args.extend(["--label", label])
            code, out, err = invoke(args)
            self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "queue", "add", "--goal",
                               "What is 4 + 4?", "--priority", "9"])
        self.assertEqual(code, 0, err)
        code, _, err = invoke(["--home", self.home, "queue", "cancel", "3"])
        self.assertEqual(code, 0, err)
        store1 = Store(Path(self.home) / "agentlab.db")
        try:
            claimed = store1.claim_next_job("w1", lease_seconds=30.0)
            self.assertEqual(claimed["id"], 1)
            self.assertEqual(claimed["status"], "running")
        finally:
            store1.close()
        export_path = self.root / "queue_open.json"
        code, out, err = invoke(["--home", self.home, "queue", "export",
                                 str(export_path), "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["jobs"], 2)
        snapshot = json.loads(export_path.read_text(encoding="utf-8"))
        self.assertEqual(snapshot["version"], 1)
        self.assertEqual([job["id"] for job in snapshot["jobs"]], [1, 2])
        self.assertEqual([job["priority"] for job in snapshot["jobs"]], [5, 1])
        self.assertEqual([job["payload"]["goal"] for job in snapshot["jobs"]],
                         ["What is 2 + 2?", "What is 3 + 3?"])
        other_home = str(self.root / "queue_target")
        code, out, err = invoke(["--home", other_home, "queue", "import",
                                 str(export_path), "--json"])
        self.assertEqual(code, 0, err)
        imported = json.loads(out)
        self.assertEqual((imported["imported"], imported["skipped"], imported["remapped"]),
                         (2, 0, 0))
        code, out, err = invoke(["--home", other_home, "queue", "list", "--json"])
        self.assertEqual(code, 0, err)
        jobs = json.loads(out)
        self.assertEqual([(job["id"], job["status"], job["priority"],
                           job["payload"]["goal"]) for job in sorted(jobs, key=lambda j: j["id"])],
                         [(1, "queued", 5, "What is 2 + 2?"),
                          (2, "queued", 1, "What is 3 + 3?")])
        code, out, err = invoke(["--home", other_home, "queue", "import",
                                 str(export_path), "--json"])
        self.assertEqual(code, 0, err)
        again = json.loads(out)
        self.assertEqual((again["imported"], again["skipped"], again["remapped"]),
                         (0, 2, 0))
        code, out, err = invoke(["--home", other_home, "queue", "list", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual(len(json.loads(out)), 2)
        code, out, err = invoke(["--home", other_home, "queue", "work", "--limit", "5",
                                 "--offline-only"])
        self.assertEqual(code, 0, err)
        code, out, err = invoke(["--home", other_home, "queue", "list", "--json"])
        self.assertEqual(code, 0, err)
        self.assertEqual({job["status"] for job in json.loads(out)}, {"done"})
        bad = self.root / "bad_queue.json"
        bad.write_text(json.dumps({"version": 2, "jobs": []}), encoding="utf-8")
        code, _, err = invoke(["--home", other_home, "queue", "import", str(bad)])
        self.assertEqual(code, 1)
        self.assertIn("version 1", err)

    def test_verify_positional_example_interactive_and_exit_codes(self):
        code, out, err = invoke(["--home", self.home, "verify", "What is 2 + 2?"],
                                stdin_text="4\n")
        self.assertEqual(code, 0, err)
        self.assertIn("Answer:", out)
        self.assertIn("PASS", out)
        code, out, err = invoke(["--home", self.home, "verify", "What is 2 + 2?"],
                                stdin_text="5\n")
        self.assertEqual(code, 1)
        self.assertIn("FAIL", out)
        code, out, err = invoke(["--home", self.home, "verify", "What is 2 + 2?",
                                 "--answer", "4"])
        self.assertEqual(code, 0, err)
        self.assertIn("PASS", out)
        code, _, err = invoke(["--home", self.home, "verify", "What is 2 + 2?"],
                              stdin_text="")
        self.assertEqual(code, 1)
        self.assertIn("answer is required", err)


if __name__ == "__main__":
    unittest.main()
