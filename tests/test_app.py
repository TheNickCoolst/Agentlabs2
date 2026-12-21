import os
import tempfile
import unittest
from pathlib import Path

from agentlab.app import build_online_backend, default_home, parse_price_profiles


class AppTests(unittest.TestCase):
    def test_default_home_env(self):
        old = os.environ.get("AGENTLAB_HOME")
        try:
            os.environ["AGENTLAB_HOME"] = "/tmp/agentlab-home"
            self.assertEqual(default_home(), Path("/tmp/agentlab-home").expanduser())
        finally:
            if old is None:
                os.environ.pop("AGENTLAB_HOME", None)
            else:
                os.environ["AGENTLAB_HOME"] = old

    def test_build_online_backend_requires_config(self):
        with self.assertRaises(ValueError):
            build_online_backend({})

    def test_parse_price_profiles(self):
        profiles = parse_price_profiles({"AGENTLAB_PRICE_PROFILES": "fast=0.1,0.2"})
        self.assertEqual(profiles, {"fast": (0.1, 0.2)})
        with self.assertRaises(ValueError):
            parse_price_profiles({"AGENTLAB_PRICE_PROFILES": "bad"})
        with self.assertRaises(ValueError):
            parse_price_profiles({"AGENTLAB_PRICE_PROFILES": "fast=0.1,-0.2"})

    def test_build_online_backend_bad_timeout(self):
        with self.assertRaises(ValueError):
            build_online_backend({
                "AGENTLAB_BASE_URL": "http://x", "AGENTLAB_MODEL": "m",
                "AGENTLAB_MODEL_TIMEOUT_S": "not-a-number",
            })


if __name__ == "__main__":
    unittest.main()