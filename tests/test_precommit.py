import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from scripts.precommit_check import check_source_code, main

ROOT = Path(__file__).resolve().parents[1]
PASSING_TEST = (
    "import unittest\n"
    "class SampleTests(unittest.TestCase):\n"
    "    def test_ok(self):\n"
    "        self.assertEqual(1 + 1, 2)\n"
)
FAILING_TEST = (
    "import unittest\n"
    "class FailingTests(unittest.TestCase):\n"
    "    def test_fail(self):\n"
    "        self.assertEqual(1, 2)\n"
)
VALID_SOURCE_CODE = (
    "# SOURCE_CODE\n"
    "\n"
    "| Datei | Zeilen | SHA-256 |\n"
    "|---|---:|---|\n"
    "| `agentlab/sample.py` | 1 | `" + "0" * 64 + "` |\n"
    "\n"
    "## Dateiübersicht\n"
    "\n"
    "## Vollständiger Quelltext\n"
    "\n"
    "### `agentlab/sample.py`\n"
)


class PrecommitCheckTests(unittest.TestCase):
    def _run(self, root: Path) -> int:
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            return main(["--root", str(root), "--timeout", "60"])

    def test_hook_blocks_intentional_test_and_source_code_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tests = root / "tests"
            tests.mkdir()
            test_file = tests / "test_sample.py"
            test_file.write_text(PASSING_TEST, encoding="utf-8")
            source_code = root / "SOURCE_CODE.md"
            source_code.write_text(VALID_SOURCE_CODE, encoding="utf-8")
            self.assertEqual(self._run(root), 0)
            test_file.write_text(FAILING_TEST, encoding="utf-8")
            self.assertEqual(self._run(root), 1)
            test_file.write_text(PASSING_TEST, encoding="utf-8")
            source_code.write_text("broken\n", encoding="utf-8")
            self.assertEqual(self._run(root), 1)
            source_code.unlink()
            self.assertEqual(self._run(root), 1)

    def test_repository_source_code_structure_is_valid(self):
        self.assertEqual(check_source_code(ROOT), [])


if __name__ == "__main__":
    unittest.main()
