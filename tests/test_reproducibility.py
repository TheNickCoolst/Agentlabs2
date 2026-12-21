import tempfile
import unittest
from pathlib import Path

from agentlab.reproducibility import build_manifest, check_manifest, sha256_bytes


class ReproducibilityTests(unittest.TestCase):
    def test_sha256_bytes(self):
        self.assertEqual(sha256_bytes(b"abc"), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")

    def test_check_manifest_detects_changed_result(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "agentlab").mkdir()
            (root / "agentlab" / "x.py").write_text("x = 1\n", encoding="utf-8")
            result = root / "result.json"
            result.write_text("{}", encoding="utf-8")
            manifest = build_manifest(root, [result])
            result.write_text("{ }", encoding="utf-8")
            checked = check_manifest(manifest, root)
            self.assertFalse(checked["ok"])
            self.assertTrue(any(m["kind"] == "results" for m in checked["mismatches"]))


if __name__ == "__main__":
    unittest.main()