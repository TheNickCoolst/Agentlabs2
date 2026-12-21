import unittest

from agentlab.models import OfflineBackend, ModelRequest, estimate_tokens, solve_direct_offline
from agentlab.types import UnsupportedError


class ModelsTests(unittest.TestCase):
    def test_estimate_tokens_empty(self):
        self.assertEqual(estimate_tokens(""), 1)

    def test_estimate_tokens_four_chars(self):
        self.assertEqual(estimate_tokens("abcd"), 1)

    def test_solve_direct_offline_unsupported(self):
        with self.assertRaises(UnsupportedError):
            solve_direct_offline("Calculate 2+2")
        self.assertEqual(solve_direct_offline("What is 2+2?"), "4")

    def test_offline_backend_unsupported_kinds(self):
        backend = OfflineBackend()
        for kind in ("foo", "plan", "synthesize"):
            req = ModelRequest(role="worker", kind=kind, instruction="",
                               system_prompt="", user_prompt="", goal="x")
            with self.subTest(kind=kind):
                with self.assertRaises(UnsupportedError):
                    backend.complete(req)

    def test_offline_backend_calculate(self):
        backend = OfflineBackend()
        req = ModelRequest(role="worker", kind="calculate", instruction="",
                           system_prompt="", user_prompt="", goal="x",
                           inputs={"expression": "2+2"})
        response = backend.complete(req)
        self.assertEqual(response.text, "4")


if __name__ == "__main__":
    unittest.main()