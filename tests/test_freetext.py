import unittest

from agentlab.freetext import FREETEXT_TASKS, check_freetext_leakage, leakage_report, validate_no_leakage


class FreetextTests(unittest.TestCase):
    def test_validate_no_leakage_flags_leaks(self):
        with self.assertRaises(ValueError):
            validate_no_leakage(FREETEXT_TASKS)

    def test_check_freetext_leakage_detects_ft4(self):
        report = check_freetext_leakage(FREETEXT_TASKS[3])
        self.assertTrue(report["leaked"])

    def test_leakage_report_no_leaks(self):
        report = leakage_report(FREETEXT_TASKS)
        self.assertEqual(report["checked"], sum(1 for t in FREETEXT_TASKS if t.grading == "rubric"))
        expected_leaked = sum(
            1 for t in FREETEXT_TASKS
            if t.grading == "rubric" and check_freetext_leakage(t)["leaked"])
        self.assertEqual(report["leaked"], expected_leaked)
        self.assertIsInstance(report["tasks"], list)

    def test_check_freetext_leakage_clean_task(self):
        report = check_freetext_leakage(FREETEXT_TASKS[0])
        self.assertFalse(report["leaked"])
        self.assertEqual(report["matches"], [])


if __name__ == "__main__":
    unittest.main()