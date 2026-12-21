import tempfile
import unittest
from pathlib import Path

from scripts.check_doc_links import check_links, extract_links, main

ROOT = Path(__file__).resolve().parents[1]


class DocLinkTests(unittest.TestCase):
    def test_repository_markdown_links_resolve(self):
        report = check_links(ROOT)
        self.assertTrue(report["ok"], report["broken"])
        self.assertGreater(report["checked"], 0)
        self.assertGreater(report["files"], 0)

    def test_broken_relative_link_fails_check_and_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "target.md").write_text("# Target\n", encoding="utf-8")
            good = root / "good.md"
            good.write_text("[target](target.md) and [anchor](#local)\n", encoding="utf-8")
            report = check_links(root)
            self.assertTrue(report["ok"], report["broken"])
            bad = root / "bad.md"
            bad.write_text("[missing](missing.md)\n", encoding="utf-8")
            report = check_links(root)
            self.assertFalse(report["ok"])
            self.assertEqual(report["broken"][0]["file"], "bad.md")
            self.assertEqual(report["broken"][0]["link"], "missing.md")
            self.assertEqual(main(["--root", str(root)]), 1)
            bad.write_text("[target](target.md#section)\n", encoding="utf-8")
            self.assertEqual(main(["--root", str(root)]), 0)

    def test_extract_links_ignores_external_and_code_blocks(self):
        text = (
            "[local](docs/a.md) [web](https://example.com) [anchor](#x)\n"
            "```\n[ignored](does-not-exist.md)\n```\n"
            "![image](img/pic.png \"title\")\n"
        )
        self.assertEqual(extract_links(text), ["docs/a.md", "img/pic.png"])


if __name__ == "__main__":
    unittest.main()
