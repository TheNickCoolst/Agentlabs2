import io
import json
import tempfile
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


if __name__ == "__main__":
    unittest.main()
