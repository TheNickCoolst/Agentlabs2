import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CoverageHtmlTests(unittest.TestCase):
    def test_trace_report_marks_missing_lines_and_writes_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sample.py").write_text(
                "def used(value):\n"
                "    return value + 1\n"
                "\n"
                "def unused(value):\n"
                "    result = value * 2\n"
                "    return result\n",
                encoding="utf-8",
            )
            tests = root / "tests"
            tests.mkdir()
            (tests / "test_sample.py").write_text(
                "import sys\n"
                "import unittest\n"
                "from pathlib import Path\n"
                "sys.path.insert(0, str(Path(__file__).resolve().parents[1]))\n"
                "import sample\n"
                "\n"
                "class SampleTests(unittest.TestCase):\n"
                "    def test_used(self):\n"
                "        self.assertEqual(sample.used(3), 4)\n",
                encoding="utf-8",
            )
            out_dir = root / "htmlcov"
            proc = subprocess.run(
                [sys.executable, str(ROOT / "scripts" / "coverage_html.py"),
                 "--root", str(root), "--source", ".", "--tests", "tests",
                 "--out", str(out_dir)],
                capture_output=True, text=True, timeout=60)
            self.assertEqual(proc.returncode, 0, proc.stderr)
            index = out_dir / "index.html"
            self.assertTrue(index.is_file())
            index_text = index.read_text(encoding="utf-8")
            self.assertIn("Missing lines", index_text)
            self.assertIn("sample.py", index_text)
            page_text = (out_dir / "sample.py.html").read_text(encoding="utf-8")
            self.assertIn('class="line missing" id="L5"', page_text)
            self.assertIn('class="line missing" id="L6"', page_text)
            self.assertIn('class="line covered" id="L2"', page_text)
            self.assertIn("sample.py: missing lines", proc.stdout)


if __name__ == "__main__":
    unittest.main()
