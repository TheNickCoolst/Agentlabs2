import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agentlab import config as config_module
from agentlab.config import backend_env, load_config, resolve_config_path

TOML_AVAILABLE = config_module.tomllib is not None
toml_only = unittest.skipUnless(TOML_AVAILABLE, "tomllib requires Python 3.11+")


class ConfigTests(unittest.TestCase):
    def test_resolve_missing_returns_none(self):
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(resolve_config_path(None))

    @toml_only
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

    @toml_only
    def test_unknown_section_raises(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "agentlab.toml"
            path.write_text("[foo]\nbar = 1\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                load_config(str(path))

    def test_backend_env_skips_unknown_and_empty_values(self):
        config = {"backend": {"foo": "bar", "model": None, "local": ""}}
        self.assertEqual(backend_env(config), {})

    @toml_only
    def test_missing_file_raises(self):
        with self.assertRaises(ValueError):
            load_config("/definitely/missing/agentlab.toml")

    def test_missing_tomllib_raises_clear_error(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "agentlab.toml"
            path.write_text("[budget]\nmax_tokens = 1000\n", encoding="utf-8")
            with patch.object(config_module, "tomllib", None):
                with self.assertRaises(ValueError) as ctx:
                    load_config(str(path))
        self.assertIn("tomllib is required", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()