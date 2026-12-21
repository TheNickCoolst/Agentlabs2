import json
import tempfile
import unittest
from pathlib import Path

from agentlab.reproducibility import build_manifest, check_manifest, corpus_hash
from scripts.reproduce_check import main


class ReproducibilityTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        (self.base / "agentlab").mkdir()
        (self.base / "agentlab" / "mod.py").write_text("x = 1\n", encoding="utf-8")
        (self.base / "results").mkdir()
        self.result_file = self.base / "results" / "r.json"
        self.result_file.write_text('{"ok": true}', encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_manifest_roundtrip_and_mismatch_detection(self):
        manifest = build_manifest(self.base, [self.result_file])
        self.assertEqual(manifest["version"], 1)
        self.assertIn("agentlab/mod.py", manifest["code"])
        self.assertEqual(manifest["corpus"]["sha256"], corpus_hash())
        self.assertIn("results/r.json", manifest["results"])
        self.assertTrue(check_manifest(manifest, self.base)["ok"])
        (self.base / "agentlab" / "mod.py").write_text("x = 2\n", encoding="utf-8")
        report = check_manifest(manifest, self.base)
        self.assertFalse(report["ok"])
        self.assertEqual(report["mismatches"][0]["kind"], "code")
        self.assertEqual(report["mismatches"][0]["path"], "agentlab/mod.py")
        manifest2 = build_manifest(self.base, [self.result_file])
        self.result_file.write_text('{"ok": false}', encoding="utf-8")
        report = check_manifest(manifest2, self.base)
        self.assertEqual([item["kind"] for item in report["mismatches"]], ["results"])
        manifest2["corpus"]["sha256"] = "0" * 64
        report = check_manifest(manifest2, self.base)
        self.assertIn("corpus", [item["kind"] for item in report["mismatches"]])

    def test_script_writes_and_checks_manifest(self):
        manifest_path = self.base / "manifest.json"
        args = ["--base", str(self.base), "--manifest", str(manifest_path),
                "--results", "results/r.json", "--write"]
        self.assertEqual(main(args), 0)
        self.assertTrue(manifest_path.exists())
        saved = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertIn("results/r.json", saved["results"])
        self.assertEqual(main(["--base", str(self.base), "--manifest", str(manifest_path)]), 0)
        (self.base / "agentlab" / "mod.py").write_text("x = 3\n", encoding="utf-8")
        self.assertEqual(main(["--base", str(self.base), "--manifest", str(manifest_path)]), 1)
        self.assertEqual(main(["--base", str(self.base),
                               "--manifest", str(self.base / "missing.json")]), 1)


if __name__ == "__main__":
    unittest.main()
