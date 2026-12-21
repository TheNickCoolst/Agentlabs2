import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


class ExampleSuiteTests(unittest.TestCase):
    def test_three_examples_run_and_match_expected_output(self):
        scripts = sorted(EXAMPLES.glob("*.py"))
        self.assertEqual(len(scripts), 3)
        for script in scripts:
            expected_path = script.parent / f"{script.stem}.expected.txt"
            self.assertTrue(expected_path.is_file(), expected_path)
            with self.subTest(example=script.name):
                proc = subprocess.run(
                    [sys.executable, str(script)], cwd=ROOT, capture_output=True,
                    text=True, timeout=60)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stdout, expected_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
