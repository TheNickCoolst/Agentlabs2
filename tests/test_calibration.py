import unittest

from agentlab.calibration import (
    DEFAULT_CHARS_PER_TOKEN, estimate_with_factor, fit_chars_per_token,
    samples_from_online_data,
)
from scripts.calibrate_tokens import calibrate


class CalibrationTests(unittest.TestCase):
    def test_fit_reduces_error_on_consistent_samples(self):
        samples = [(500, 100), (1000, 200), (250, 50), (400, 80)]
        result = fit_chars_per_token(samples)
        self.assertTrue(result["ok"])
        self.assertEqual(result["samples"], 4)
        self.assertAlmostEqual(result["chars_per_token"], 5.0, places=3)
        self.assertLess(result["mean_abs_error_calibrated"],
                        result["mean_abs_error_default"])
        self.assertEqual(estimate_with_factor("1234567890", 5.0), 2)
        self.assertEqual(DEFAULT_CHARS_PER_TOKEN, 4.0)

    def test_empty_or_invalid_samples_do_not_invent_factor(self):
        result = fit_chars_per_token([(0, 10), (100, 0)])
        self.assertFalse(result["ok"])
        self.assertEqual(result["samples"], 0)

    def test_samples_from_records_and_insufficient_historical_file(self):
        data = {"records": [
            {"prompt_chars": 200, "prompt_tokens": 50,
             "completion_chars": 20, "completion_tokens": 5},
            {"prompt_tokens": 30, "completion_tokens": 2},
        ]}
        samples = samples_from_online_data(data)
        self.assertEqual(samples, [(200.0, 50.0), (20.0, 5.0)])
        missing = calibrate("does-not-exist.json")
        self.assertEqual(missing["status"], "missing_input")
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "online.json"
            path.write_text('{"records": [{"prompt_tokens": 10}]}', encoding="utf-8")
            result = calibrate(path)
            self.assertEqual(result["status"], "insufficient_data")
            self.assertEqual(result["default_chars_per_token"], 4.0)

    def test_samples_from_samples_list(self):
        data = {"samples": [{"chars": 10, "tokens": 2}, {"prompt_chars": 20, "prompt_tokens": 4},
                            {"chars": 0, "tokens": 1}]}
        samples = samples_from_online_data(data)
        self.assertEqual(samples, [(10.0, 2.0), (20.0, 4.0), (0.0, 1.0)])


if __name__ == "__main__":
    unittest.main()
