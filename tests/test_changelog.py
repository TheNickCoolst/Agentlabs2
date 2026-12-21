import subprocess
import tempfile
import unittest
from pathlib import Path

from scripts.changelog import generate_changelog, main


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, text=True)


class ChangelogTests(unittest.TestCase):
    def test_changelog_is_deterministic_from_git_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            _git(repo, "init", "-q")
            _git(repo, "config", "user.email", "test@example.com")
            _git(repo, "config", "user.name", "Test")
            (repo / "a.txt").write_text("one\n", encoding="utf-8")
            _git(repo, "add", "a.txt")
            _git(repo, "commit", "-q", "-m", "Initial commit")
            (repo / "b.txt").write_text("two\n", encoding="utf-8")
            _git(repo, "add", "b.txt")
            _git(repo, "commit", "-q", "-m", "Add second feature", "-m", "Detailed body.")
            first = generate_changelog(repo, "HEAD")
            second = generate_changelog(repo, "HEAD")
            self.assertEqual(first, second)
            self.assertTrue(first.startswith("# Changelog\n"))
            self.assertIn("Initial commit", first)
            self.assertIn("Add second feature", first)
            self.assertIn("Detailed body.", first)
            self.assertLess(first.index("Initial commit"), first.index("Add second feature"))
            out = repo / "CHANGELOG.md"
            self.assertEqual(main(["--repo", str(repo), "--out", str(out)]), 0)
            self.assertEqual(out.read_text(encoding="utf-8"), first)
            only_first = generate_changelog(repo, "HEAD~1")
            self.assertNotIn("Add second feature", only_first)
            latest = generate_changelog(repo, "HEAD", max_count=1)
            self.assertIn("Add second feature", latest)
            self.assertNotIn("Initial commit", latest)


if __name__ == "__main__":
    unittest.main()
