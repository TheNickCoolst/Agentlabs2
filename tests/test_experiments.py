import json
import tempfile
import unittest
from pathlib import Path

from agentlab.experiments import (
    SCHEMA_VERSION, add_experiment, load_archive, save_archive, validate_archive,
    validate_entry,
)


class ExperimentArchiveTests(unittest.TestCase):
    def test_schema_validation_accepts_valid_and_rejects_invalid(self):
        entry = {"iteration": 1, "hypothesis": "Cache reduces tokens",
                 "change": "Add cache", "metric": "mean_tokens_per_task", "value": 12.5}
        self.assertEqual(validate_entry(entry), [])
        archive = {"schema_version": SCHEMA_VERSION, "entries": [entry]}
        self.assertEqual(validate_archive(archive), [])
        missing = validate_entry({k: v for k, v in entry.items() if k != "change"})
        self.assertIn("missing field: change", missing)
        bad_type = dict(entry, value={"not": "a scalar"})
        self.assertTrue(any("value must be" in msg for msg in validate_entry(bad_type)))
        dup = {"schema_version": SCHEMA_VERSION, "entries": [entry, dict(entry)]}
        self.assertTrue(any("duplicate iteration" in msg for msg in validate_archive(dup)))
        self.assertIn("schema_version must be", validate_archive(
            {"schema_version": 99, "entries": []})[0])
        self.assertEqual(validate_archive([]), ["archive must be an object"])

    def test_add_experiment_persists_and_validates(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "archive.json"
            entry = {"iteration": 1, "hypothesis": "H", "change": "C",
                     "metric": "success_rate", "value": 1.0, "notes": "ok"}
            archive = add_experiment(path, entry)
            self.assertEqual(len(archive["entries"]), 1)
            loaded = load_archive(path)
            self.assertEqual(loaded["schema_version"], 1)
            self.assertEqual(loaded["entries"][0]["metric"], "success_rate")
            with self.assertRaises(ValueError):
                add_experiment(path, {"iteration": 2, "hypothesis": "H"})
            self.assertEqual(len(load_archive(path)["entries"]), 1)
            with self.assertRaises(ValueError):
                save_archive(path, {"schema_version": 1, "entries": [{"bad": True}]})
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["entries"][0]["hypothesis"], "H")

    def test_validate_entry_notes_must_be_string(self):
        entry = {"iteration": 1, "hypothesis": "H", "change": "C",
                 "metric": "m", "value": 1.0, "notes": 5}
        self.assertTrue(any("notes must be a string" in msg for msg in validate_entry(entry)))

    def test_load_archive_missing_returns_empty(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(load_archive(Path(tmp) / "missing.json"),
                             {"schema_version": SCHEMA_VERSION, "entries": []})


if __name__ == "__main__":
    unittest.main()
