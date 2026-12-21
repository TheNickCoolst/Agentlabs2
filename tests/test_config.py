import tempfile
import unittest
from pathlib import Path

from agentlab.config import backend_env, load_config, resolve_config_path


class ConfigTests(unittest.TestCase):
    def test_resolve_missing_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(resolve_config_path(None))

    def test_load_valid_config(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "agentlab.toml"
            path.write_text(
                '[budget]\nmax_tokens = 1000\n\n'
                '[policy]\nprompt_strategy = "ucb"\n\n'
                '[backend]\nmodel = "m"\nlocal = true\n',
                encoding="utf-8",
            )
            config = load_config(str(path))
            self.assertEqual(config["budget"]["max_tokens"], 1000)
            self.assertEqual(config["policy"]["prompt_strategy"], "ucb")
            self.assertEqual(config["backend"]["model"], "m")
            self.assertEqual(backend_env(config), {
                "AGENTLAB_MODEL": "m",
                "AGENTLAB_LOCAL": "1",
            })

    def test_unknown_section_raises(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "agentlab.toml"
            path.write_text("[foo]\nbar = 1\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(str(path))

    def test_backend_env_skips_unknown_and_empty_values(self):
        config = {"backend": {"foo": "bar", "model": None, "local": ""}}
        self.assertEqual(backend_env(config), {})

    def test_missing_file_raises(self):
        with self.assertRaises(ValueError):
            load_config("/definitely/missing/agentlab.toml")


if __name__ == "__main__":
    unittest.main()