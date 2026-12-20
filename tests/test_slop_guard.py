import importlib.util
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUARD_PATH = ROOT / ".github" / "scripts" / "slop_guard.py"
SPEC = importlib.util.spec_from_file_location("slop_guard", GUARD_PATH)
slop_guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(slop_guard)


def rules(findings, severity=None):
    return {rule for sev, rule, _ in findings if severity is None or sev == severity}


class LineRuleTests(unittest.TestCase):
    def test_flags_hardcoded_secrets(self):
        for secret in [
            "token = '" + "ghp_" + "A" * 30 + "'",
            "key = '" + "AKIA" + "ABCDEFGHIJKLMNOP" + "'",
            "api = '" + "sk-" + "ant-" + "A" * 30 + "'",
            "-----BEGIN " + "PRIVATE KEY-----",
        ]:
            with self.subTest(secret=secret[:20]):
                self.assertIn("hardcoded-secret", rules(slop_guard.check_line("app.py", secret)))

    def test_flags_debug_leftovers(self):
        for line in [
            "    " + "breakpoint" + "()",
            "    pdb." + "set_trace" + "()",
            "  " + "debugger" + ";",
            "print(" + "'DEBUG value', x)",
        ]:
            with self.subTest(line=line):
                self.assertIn("debug-leftover", rules(slop_guard.check_line("app.py", line), "error"))

    def test_flags_bad_python_error_handling(self):
        self.assertIn("bare-except", rules(slop_guard.check_line("app.py", "    except:")))
        self.assertIn("silent-except", rules(slop_guard.check_line(
            "app.py", "    except Exception: pass")))
        self.assertIn("dynamic-exec", rules(slop_guard.check_line(
            "app.py", "result = " + "eval" + "(text)")))
        self.assertIn("dynamic-exec", rules(slop_guard.check_line(
            "app.py", "mod = " + "__import__" + "(name)")))

    def test_allows_specific_exception_and_normal_calls(self):
        for line in [
            "    except ValueError as exc:",
            "    except OSError:",
            "    raise ValueError(exc)",
            "value = self.evaluate(expr)",
            "def eval_expression(text):",
        ]:
            with self.subTest(line=line):
                self.assertEqual(
                    [f for f in slop_guard.check_line("app.py", line) if f[0] == "error"], []
                )

    def test_flags_conflict_marker_in_any_file(self):
        marker = "<" * 7 + " HEAD"
        self.assertIn("conflict-marker", rules(slop_guard.check_line("README.md", marker)))

    def test_ignore_mark_suppresses_all_findings(self):
        line = "result = " + "eval" + "(text)  # slop-ignore: sandbox harness"
        self.assertEqual(slop_guard.check_line("app.py", line), [])

    def test_console_log_and_todo_are_warnings_only(self):
        findings = slop_guard.check_line("web.ts", "  console." + "log('x')")
        self.assertEqual([f for f in findings if f[0] == "error"], [])
        self.assertIn("cleanup", rules(findings, "warning"))
        todo = slop_guard.check_line("app.py", "# TODO: finish this")
        self.assertEqual([f for f in todo if f[0] == "error"], [])

    def test_skips_lockfiles_and_binaries(self):
        self.assertTrue(slop_guard.should_skip("package-lock.json"))
        self.assertTrue(slop_guard.should_skip("node_modules/pkg/index.js"))
        self.assertTrue(slop_guard.should_skip("native/libfast_factor.so"))
        self.assertFalse(slop_guard.should_skip("agentlab/engine.py"))


class DiffParsingTests(unittest.TestCase):
    def test_parses_added_lines_with_numbers(self):
        diff = (
            "--- a/app.py\n"
            "+++ b/app.py\n"
            "@@ -1,2 +1,3 @@\n"
            " keep\n"
            "-old\n"
            "+new line\n"
            "+second line\n"
        )
        self.assertEqual(
            list(slop_guard.parse_added_lines(diff)),
            [("app.py", 2, "new line"), ("app.py", 3, "second line")],
        )

    def test_deleted_file_is_ignored(self):
        diff = "--- a/gone.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x = 1\n"
        self.assertEqual(list(slop_guard.parse_added_lines(diff)), [])


class WorkflowRuleTests(unittest.TestCase):
    def test_flags_unsafe_triggers_and_permissions(self):
        text = (
            "on:\n"
            "  pull_request_target:\n"
            "    types: [opened]\n"
            "permissions: write-all\n"
        )
        found = {rule for _, _, rule, _ in slop_guard.check_workflow_text("bad.yml", text)}
        self.assertIn("unsafe-trigger", found)
        self.assertIn("broad-permissions", found)

    def test_flags_unpinned_actions(self):
        for ref in ["actions/checkout@main", "actions/checkout@latest", "actions/checkout"]:
            with self.subTest(ref=ref):
                text = f"steps:\n  - uses: {ref}\n"
                found = {rule for _, _, rule, _ in slop_guard.check_workflow_text("bad.yml", text)}
                self.assertIn("unpinned-action", found)

    def test_accepts_tag_or_sha_and_local_actions(self):
        for ref in ["actions/checkout@v4", "actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683", "./.github/actions/local"]:
            with self.subTest(ref=ref):
                text = f"steps:\n  - uses: {ref}\n"
                self.assertEqual(slop_guard.check_workflow_text("ok.yml", text), [])

    def test_comments_are_ignored(self):
        text = "# pull_request_target is explained here\nsteps:\n  - uses: actions/checkout@v4\n"
        self.assertEqual(slop_guard.check_workflow_text("ok.yml", text), [])

    def test_warns_about_costly_and_self_hosted_runners(self):
        for runner, rule in [
            ("macos-latest", "costly-runner"),
            ("windows-latest", "costly-runner"),
            ("[self-hosted, linux]", "self-hosted-runner"),
        ]:
            with self.subTest(runner=runner):
                text = f"jobs:\n  x:\n    runs-on: {runner}\n"
                found = slop_guard.check_workflow_text("cost.yml", text)
                self.assertEqual([(sev, r) for sev, _, r, _ in found], [("warning", rule)])
        ok = "jobs:\n  x:\n    runs-on: ubuntu-latest\n"
        self.assertEqual(slop_guard.check_workflow_text("ok.yml", ok), [])

    def test_warns_about_schedules_more_often_than_hourly(self):
        for cron in ['"*/5 * * * *"', '"* * * * *"', '"* 3 * * *"']:
            with self.subTest(cron=cron):
                text = f"on:\n  schedule:\n    - cron: {cron}\n"
                found = slop_guard.check_workflow_text("freq.yml", text)
                self.assertEqual([(sev, r) for sev, _, r, _ in found], [("warning", "frequent-schedule")])
        for cron in ['"17 * * * *"', '"43 3 * * 1"']:
            with self.subTest(cron=cron):
                text = f"on:\n  schedule:\n    - cron: {cron}\n"
                self.assertEqual(slop_guard.check_workflow_text("ok.yml", text), [])


class GitDiffIntegrationTests(unittest.TestCase):
    def _git(self, repo, *args):
        subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)

    def test_scan_diff_only_reports_new_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            self._git(repo, "init", "-q")
            self._git(repo, "config", "user.email", "test@example.com")
            self._git(repo, "config", "user.name", "Test")
            source = repo / "app.py"
            source.write_text("def ok():\n    return 1\n", encoding="utf-8")
            self._git(repo, "add", "app.py")
            self._git(repo, "commit", "-q", "-m", "base")
            self.assertEqual(slop_guard.scan_diff(repo, "HEAD"), [])

            source.write_text(
                "def ok():\n    return 1\n\n"
                "def bad():\n"
                "    x = " + "eval" + "(input())\n"
                "    return x  # TODO\n",
                encoding="utf-8",
            )
            problems = slop_guard.scan_diff(repo, "HEAD")
            rules_found = {(p["rule"], p["line"], p["severity"]) for p in problems}
            self.assertIn(("dynamic-exec", 5, "error"), rules_found)
            self.assertIn(("cleanup", 6, "warning"), rules_found)

    def test_scan_paths_reports_whole_file_and_skips_missing(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "bad.ts"
            target.write_text("const x = 1;\nconsole." + "log(x);\n", encoding="utf-8")
            problems = slop_guard.scan_paths(root, ["bad.ts", "missing.ts"])
            self.assertEqual(len(problems), 1)
            self.assertEqual(problems[0]["severity"], "warning")

    def test_check_workflows_reads_workflow_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            wf = root / ".github" / "workflows"
            wf.mkdir(parents=True)
            (wf / "ci.yml").write_text("on: [pull_request]\njobs:\n  x:\n    steps:\n      - uses: actions/checkout@v4\n", encoding="utf-8")
            (wf / "bad.yml").write_text("on: [pull_request_target]\n", encoding="utf-8")
            found = slop_guard.check_workflows(root)
            self.assertEqual([(p["file"], p["rule"]) for p in found], [(".github/workflows/bad.yml", "unsafe-trigger")])


class CommandLineTests(unittest.TestCase):
    def test_returns_one_on_error_and_zero_with_ignore(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "app.py"
            target.write_text("x = " + "eval" + "(y)\n", encoding="utf-8")
            self.assertEqual(slop_guard.main(["--root", str(root), "--files", "app.py", "--no-workflows"]), 1)
            target.write_text("x = " + "eval" + "(y)  # slop-ignore: harness\n", encoding="utf-8")
            self.assertEqual(slop_guard.main(["--root", str(root), "--files", "app.py", "--no-workflows"]), 0)

    def test_real_repository_passes_workflow_check(self):
        problems = slop_guard.check_workflows(ROOT)
        self.assertEqual(problems, [])

    def test_guard_script_itself_has_no_findings(self):
        problems = slop_guard.scan_paths(ROOT, [".github/scripts/slop_guard.py"])
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
