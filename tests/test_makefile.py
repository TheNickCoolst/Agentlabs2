import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class MakefileTests(unittest.TestCase):
    def test_make_test_runs_tests_and_benchmark_and_propagates_errors(self):
        make = shutil.which("make")
        if make is None:
            self.skipTest("make is not installed")
        dry = subprocess.run([make, "-n", "test"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertIn("unittest discover", dry.stdout)
        self.assertIn("agentlab benchmark", dry.stdout)
        ok = subprocess.run(
            [make, "test", "TEST_CMD=true", "BENCHMARK_CMD=true"],
            cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        test_fail = subprocess.run(
            [make, "test", "TEST_CMD=false", "BENCHMARK_CMD=true"],
            cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(test_fail.returncode, 0)
        bench_fail = subprocess.run(
            [make, "test", "TEST_CMD=true", "BENCHMARK_CMD=false"],
            cwd=ROOT, capture_output=True, text=True)
        self.assertNotEqual(bench_fail.returncode, 0)


if __name__ == "__main__":
    unittest.main()
