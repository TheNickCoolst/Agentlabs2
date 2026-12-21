import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from agentlab.cli import main
from agentlab.paths import MAX_JSON_IMPORT_BYTES, read_json_file, validate_io_path
from agentlab.redact import redact_text
from agentlab.store import (
    DEFAULT_BUSY_TIMEOUT_MS, MAX_KNOWLEDGE_CONTENT_CHARS, Store,
)
from agentlab.types import ModelError


def invoke(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = main(argv)
    return code, out.getvalue(), err.getvalue()


class SecurityLimitsTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.home = self.base / "home"

    def tearDown(self):
        self.tmp.cleanup()

    def test_io_path_rejects_parent_traversal_and_escapes(self):
        with self.assertRaises(ValueError):
            validate_io_path("../evil.json")
        nested = self.base / "nested" / ".." / "evil.json"
        with self.assertRaises(ValueError):
            validate_io_path(nested)
        allowed = self.base / "out" / "data.json"
        allowed.parent.mkdir(parents=True, exist_ok=True)
        self.assertEqual(validate_io_path(allowed, root=self.base), allowed)
        with self.assertRaises(ValueError):
            validate_io_path(self.base.parent / "outside.json", root=self.base)
        code, _, err = invoke(["--home", str(self.home), "knowledge", "export",
                               str(nested)])
        self.assertEqual(code, 1)
        self.assertIn("..", err)

    def test_redaction_hides_fake_api_key(self):
        fake = "sk-" + "test-1234567890abcdef"
        other = "sk-" + "live-999999"
        samples = [
            f"Authorization: Bearer {fake}",
            f"request failed for api_key={fake}",
            f"token: {fake}",
        ]
        for sample in samples:
            masked = redact_text(sample)
            self.assertNotIn(fake, masked)
            self.assertIn("***", masked)
        error = ModelError(f"model endpoint HTTP 401: bad key {fake} {other}")
        self.assertNotIn(fake, str(error))
        self.assertNotIn(other, str(error))
        self.assertIsNone(redact_text(None))

    def test_knowledge_content_limit_and_json_import_size_limit(self):
        store = Store(self.base / "limits.db")
        try:
            store.remember_knowledge("rule", "ok", "x" * MAX_KNOWLEDGE_CONTENT_CHARS)
            with self.assertRaises(ValueError):
                store.remember_knowledge(
                    "rule", "big", "x" * (MAX_KNOWLEDGE_CONTENT_CHARS + 1))
        finally:
            store.close()
        big_item = {"kind": "rule", "key": "big",
                    "content": "y" * (MAX_KNOWLEDGE_CONTENT_CHARS + 1)}
        path = self.base / "big_item.json"
        path.write_text(json.dumps([big_item]), encoding="utf-8")
        code, _, err = invoke(["--home", str(self.home), "knowledge", "import", str(path)])
        self.assertEqual(code, 1)
        self.assertIn("exceeds", err)
        code, out, _ = invoke(["--home", str(self.home), "knowledge", "list", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out), [])
        oversized = self.base / "oversized.json"
        oversized.write_bytes(b" " * (MAX_JSON_IMPORT_BYTES + 1))
        started = time.perf_counter()
        code, _, err = invoke(["--home", str(self.home), "knowledge", "import",
                               str(oversized)])
        elapsed = time.perf_counter() - started
        self.assertEqual(code, 1)
        self.assertIn("too large", err)
        self.assertLess(elapsed, 2.0)
        with self.assertRaises(ValueError):
            read_json_file(oversized)
        code, _, err = invoke(["--home", str(self.home), "memory", "import",
                               str(oversized)])
        self.assertEqual(code, 1)
        self.assertIn("too large", err)

    def test_sqlite_busy_timeout_env_validation_and_value(self):
        db_path = self.base / "busy.db"
        with patch.dict(os.environ, {"AGENTLAB_SQLITE_BUSY_TIMEOUT_MS": "1234"}):
            store = Store(db_path)
            try:
                self.assertEqual(store.busy_timeout_ms, 1234)
                row = store._conn.execute("PRAGMA busy_timeout").fetchone()
                self.assertEqual(int(row[0]), 1234)
            finally:
                store.close()
        with patch.dict(os.environ, {"AGENTLAB_SQLITE_BUSY_TIMEOUT_MS": ""}):
            store = Store(db_path)
            try:
                self.assertEqual(store.busy_timeout_ms, DEFAULT_BUSY_TIMEOUT_MS)
            finally:
                store.close()
        for bad in ("abc", "-5", "1.5", "9999999"):
            with patch.dict(os.environ, {"AGENTLAB_SQLITE_BUSY_TIMEOUT_MS": bad}):
                with self.assertRaises(ValueError):
                    Store(self.base / "bad_busy.db")
        with patch.dict(os.environ, {"AGENTLAB_SQLITE_BUSY_TIMEOUT_MS": "abc"}):
            code, _, err = invoke(["--home", str(self.home), "init"])
        self.assertEqual(code, 1)
        self.assertIn("AGENTLAB_SQLITE_BUSY_TIMEOUT_MS", err)

    def test_backup_during_active_transaction_passes_quick_check(self):
        source = Store(self.base / "source.db")
        try:
            source.set_meta("committed", {"ok": True})
            raw = sqlite3.connect(str(source.path))
            try:
                raw.execute("BEGIN IMMEDIATE")
                raw.execute("INSERT INTO meta(key,value) VALUES('uncommitted','1')")
                dest = self.base / "backup.db"
                source.backup(dest)
                raw.rollback()
            finally:
                raw.close()
        finally:
            source.close()
        copied = Store(dest)
        try:
            self.assertEqual(copied.integrity_check(), "ok")
            self.assertEqual(copied.get_meta("committed"), {"ok": True})
            self.assertIsNone(copied.get_meta("uncommitted"))
        finally:
            copied.close()


if __name__ == "__main__":
    unittest.main()
