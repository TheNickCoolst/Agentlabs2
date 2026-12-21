import math
import unittest

from agentlab.scheduling import format_schedule_time, parse_schedule_time


class SchedulingTests(unittest.TestCase):
    def test_epoch_and_iso_inputs(self):
        self.assertEqual(parse_schedule_time("0"), 0.0)
        self.assertEqual(parse_schedule_time("2024-01-01T00:00:00Z"), 1704067200.0)
        self.assertEqual(parse_schedule_time("2024-01-01T00:00:00"), 1704067200.0)

    def test_format_round_trips(self):
        epoch = parse_schedule_time("2024-06-15T12:30:45Z")
        self.assertEqual(format_schedule_time(epoch), "2024-06-15T12:30:45Z")

    def test_invalid_inputs_raise(self):
        for raw in ["", "   ", "nan", "-1", "not-a-date"]:
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    parse_schedule_time(raw)

    def test_finite_check(self):
        with self.assertRaises(ValueError):
            parse_schedule_time("inf")


if __name__ == "__main__":
    unittest.main()