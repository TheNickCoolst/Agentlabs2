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

    def test_check_manifest_missing_code_and_result(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "agentlab").mkdir()
            (root / "agentlab" / "x.py").write_text("x = 1\n", encoding="utf-8")
            manifest = {
                "version": 1,
                "code": {"agentlab/missing.py": "deadbeef"},
                "corpus": {"sha256": __import__("agentlab.reproducibility", fromlist=["corpus_hash"]).corpus_hash(), "tasks": 1},
                "results": {"missing.json": "deadbeef"},
            }
            checked = check_manifest(manifest, root)
            self.assertFalse(checked["ok"])
            self.assertTrue(any(m["kind"] == "code" and m["problem"] == "missing" for m in checked["mismatches"]))
            self.assertTrue(any(m["kind"] == "results" and m["problem"] == "missing" for m in checked["mismatches"]))

    def test_hash_code_tree_empty_without_package(self):
        with tempfile.TemporaryDirectory() as td:
            from agentlab.reproducibility import hash_code_tree
            self.assertEqual(hash_code_tree(td), {})


if __name__ == "__main__":
    unittest.main()