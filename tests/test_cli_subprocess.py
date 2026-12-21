import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CliSubprocessTests(unittest.TestCase):
    def _run(self, home: str, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-m", "agentlab", "--home", home, *args],
            cwd=ROOT, capture_output=True, text=True, timeout=120)

    def test_memory_conflicts_audit_and_prompts_json(self):
        with tempfile.TemporaryDirectory() as home:
            proc = self._run(home, "knowledge", "add", "rule", "verify",
                             "Use two independent checks.", "--confidence", "0.9")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            proc = self._run(home, "knowledge", "add", "rule", "verify",
                             "Use three independent checks.", "--confidence", "0.9")
            self.assertEqual(proc.returncode, 0, proc.stderr)

            proc = self._run(home, "run", "What is 2 + 2?")
            self.assertEqual(proc.returncode, 0, proc.stderr)

            proc = self._run(home, "memory", "conflicts", "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            conflicts = json.loads(proc.stdout)
            self.assertEqual(len(conflicts), 1)
            self.assertEqual(conflicts[0]["old_content"], "Use two independent checks.")

            proc = self._run(home, "memory", "forget", "rule", "verify",
                             "--reason", "outdated by subprocess test")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("Forgot", proc.stdout)

            proc = self._run(home, "knowledge", "audit", "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            audit = json.loads(proc.stdout)
            self.assertEqual(audit[0]["reason"], "outdated by subprocess test")

            proc = self._run(home, "memory", "prompts", "--json")
            self.assertEqual(proc.returncode, 0, proc.stderr)
            rows = json.loads(proc.stdout)
            self.assertTrue(rows)
            self.assertIn("ucb", rows[0])
            self.assertIn("rank", rows[0])
            self.assertEqual(rows[0]["rank"], 1)


if __name__ == "__main__":
    unittest.main()
