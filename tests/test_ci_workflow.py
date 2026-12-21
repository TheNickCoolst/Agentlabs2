import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / ".github" / "workflows" / "ci.yml"
PYPROJECT = ROOT / "pyproject.toml"


class CloudCiWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.text = CI.read_text(encoding="utf-8")

    def test_pull_requests_run_tests_with_required_check_names(self):
        self.assertIn("pull_request:", self.text)
        self.assertIn("branches: [main]", self.text)
        self.assertIn("name: tests", self.text)
        self.assertIn("name: anti-slop guard", self.text)
        self.assertIn("name: dependency review", self.text)
        self.assertIn("python -m unittest discover -s tests", self.text)
        self.assertIn("coverage report --fail-under=80", self.text)

    def test_compat_matrix_covers_all_declared_python_versions(self):
        match = re.search(r'requires-python\s*=\s*">=(\d+\.\d+)"',
                          PYPROJECT.read_text(encoding="utf-8"))
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "3.10")
        matrix_line = next(
            (line for line in self.text.splitlines()
             if "python-version:" in line and "[" in line),
            "",
        )
        versions = re.findall(r'"(\d+\.\d+)"', matrix_line)
        self.assertEqual(versions, ["3.10", "3.11", "3.12", "3.13"])
        self.assertIn("name: python-compat", self.text)

    def test_workflow_stays_safe_and_pinned(self):
        self.assertNotIn("pull_request_target", self.text)
        self.assertNotIn("write-all", self.text)
        for ref in re.findall(r"uses:\s*([^\s#]+)", self.text):
            self.assertRegex(ref, r"@v\d+$", ref)


if __name__ == "__main__":
    unittest.main()
