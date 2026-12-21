import http.server
import io
import json
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from agentlab.cli import main
from agentlab.store import Store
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


if __name__ == "__main__":
    unittest.main()
