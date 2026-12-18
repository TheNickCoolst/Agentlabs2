import unittest

from agentlab.tools import (
    dataset_metrics, logic_solve, offline_synthesize_code, run_code_tests, safe_calc,
    text_stats, transform_text, validate_python_code,
)
from agentlab.types import ToolError


class CalculatorTests(unittest.TestCase):
    def test_exact_arithmetic(self):
        self.assertEqual(safe_calc("(18 + 6) * 3 - 14 / 2"), "65")
        self.assertEqual(safe_calc("2 ** 5 + 9 % 4"), "33")
        self.assertEqual(safe_calc("(42 / 6 + 5) * 4 - 7"), "41")
        self.assertEqual(safe_calc("64 % 7 + 11 * 3"), "34")

    def test_floats_and_functions(self):
        self.assertEqual(safe_calc("1 / 3"), "0.3333333333")
        self.assertEqual(safe_calc("0.1 + 0.2"), "0.3")
        self.assertEqual(safe_calc("sqrt(16) + max(2, 3) + abs(-4)"), "11")
        self.assertEqual(safe_calc("round(pi, 2)"), "3.14")
        self.assertEqual(safe_calc("-5 + +2"), "-3")

    def test_rejects_unsafe_or_invalid(self):
        for expression in [
            '__import__("os")', "(1).__class__", "open('/etc/passwd')", "9 ** 9 ** 9",
            "10 ** 12 * 10 ** 12", "1 / 0", "lambda: 1", "[x for x in range(5)]",
            "2 +", "", "a + 1", "sqrt(-1)", "True + 1", "abs(" * 30 + "1" + ")" * 30,
        ]:
            with self.subTest(expression=expression):
                with self.assertRaises(ToolError):
                    safe_calc(expression)


class TextAndDataTests(unittest.TestCase):
    def test_text_stats(self):
        self.assertEqual(text_stats("Agents plan, verify, and learn."),
                         "word_count=5; sentence_count=1; longest_word=Agents")
        self.assertEqual(text_stats("One two three. Four five!"),
                         "word_count=5; sentence_count=2; longest_word=three")
        self.assertEqual(text_stats("It works. Does it scale? Test it repeatedly."),
                         "word_count=8; sentence_count=3; longest_word=repeatedly")
        self.assertEqual(text_stats(""), "word_count=0; sentence_count=0; longest_word=")

    def test_transform_chain(self):
        self.assertEqual(
            transform_text("Agents Plan, Verify & Learn!", "lowercase then slug"),
            "agents-plan-verify-learn",
        )
        self.assertEqual(transform_text("  Multi-Agent  Systems__2026! ", "slug then upper"),
                         "MULTI-AGENT-SYSTEMS-2026")
        self.assertEqual(transform_text("beta Alpha gamma", ["sort_words", "upper"]),
                         "ALPHA BETA GAMMA")
        self.assertEqual(transform_text("one two three four", "reverse_words then upper"),
                         "FOUR THREE TWO ONE")
        self.assertEqual(transform_text("ÄÖÜ test", "slug"), "test")
        with self.assertRaises(ToolError):
            transform_text("x", "explode")

    def test_dataset_metrics(self):
        self.assertEqual(dataset_metrics("4, 9, 7, 10", "total, mean, range"),
                         "total=30; mean=7.5; range=6")
        self.assertEqual(dataset_metrics("2.5, 4.0, 7.5, 5.0", "total, mean, median, range"),
                         "total=19; mean=4.75; median=4.5; range=5")
        self.assertEqual(dataset_metrics("3, 8, 12, 5, 10, 2", "total, mean, median, range"),
                         "total=40; mean=6.6666666667; median=6.5; range=10")
        with self.assertRaises(ToolError):
            dataset_metrics("", "mean")
        with self.assertRaises(ToolError):
            dataset_metrics("1, 2", "variance")
        with self.assertRaises(ToolError):
            dataset_metrics("not numbers", "mean")

    def test_logic(self):
        self.assertEqual(logic_solve("sequence", "3, 7, 11, 15"), "19")
        self.assertEqual(logic_solve("sequence", "2, 6, 18, 54"), "162")
        self.assertEqual(logic_solve("sequence", "1, 4, 9, 16"), "25")
        self.assertEqual(logic_solve("boolean", "NOT (A AND B) OR C", "A=true, B=false, C=false"),
                         "true")
        self.assertEqual(logic_solve("boolean", "A AND (B OR NOT C)", "A=true, B=false, C=true"),
                         "false")
        self.assertEqual(logic_solve("boolean", "(A OR B) AND NOT C", "A=false, B=true, C=false"),
                         "true")
        with self.assertRaises(ToolError):
            logic_solve("sequence", "1, 2, 4, 9, 20")
        with self.assertRaises(ToolError):
            logic_solve("boolean", "A AND", "A=true")
        with self.assertRaises(ToolError):
            logic_solve("boolean", "A AND B", "A=true")
        with self.assertRaises(ToolError):
            logic_solve("boolean", "A; B", "A=true, B=false")


class SandboxTests(unittest.TestCase):
    def test_recipes_pass_their_checks(self):
        code = offline_synthesize_code("Write a Python function `def slugify(text):` ...")
        result = run_code_tests(code, ['slugify("Hello World!") == "hello-world"',
                                       'slugify("  AgentLab__2026  ") == "agentlab-2026"'])
        self.assertTrue(result.ok)
        self.assertTrue(result.all_passed)
        fib = offline_synthesize_code("def fibonacci(n): return")
        self.assertTrue(run_code_tests(fib, ["fibonacci(10) == 55", "fibonacci(20) == 6765"]).all_passed)
        pal = offline_synthesize_code("def is_palindrome(text):")
        self.assertTrue(run_code_tests(pal, ['is_palindrome("A man, a plan, a canal: Panama") == True']).all_passed)
        words = offline_synthesize_code("def count_words(text):")
        self.assertTrue(run_code_tests(words, ['count_words("A a A") == {"a": 3}']).all_passed)

    def test_partial_failure_is_reported(self):
        """A wrong result fails only the affected check, not sandbox execution."""
        result = run_code_tests("def f(x):\n    return x + 1", ["f(1) == 2", "f(1) == 3"])
        self.assertTrue(result.ok)
        self.assertEqual((result.passed, result.total), (1, 2))
        self.assertFalse(result.all_passed)
        self.assertEqual(result.results, [True, False])

    def test_rejects_dangerous_code(self):
        payloads = [
            "def f():\n    import os\n    return os.getcwd()",
            "def f():\n    return open('/etc/passwd').read()",
            "def f():\n    return ().__class__.__bases__",
            "def f(x):\n    return '{0.__class__}'.format(x)",
            "def f():\n    return eval('1 + 1')",
            "def f():\n    class X:\n        pass\n    return 1",
            "def f():\n    return __import__('os').system('echo hacked')",
            "x = 1",
            "def f(:\n    pass",
        ]
        for code in payloads:
            with self.subTest(code=code):
                result = run_code_tests(code, ["f() == 1"])
                self.assertFalse(result.ok)
                self.assertTrue(result.error)

    def test_rejects_injected_checks(self):
        code = "def f():\n    return 1"
        for test in ["__import__('os').system('echo hacked') == 0",
                     "open('/etc/passwd').read() != ''",
                     "f.__globals__ == {}",
                     "'{0.__class__}'.format(f) != ''"]:
            with self.subTest(test=test):
                result = run_code_tests(code, [test])
                self.assertFalse(result.ok)
                self.assertNotIn("hacked", result.error)

    def test_infinite_loop_times_out(self):
        result = run_code_tests("def f():\n    while True:\n        pass", ["f() == 1"],
                                timeout_s=0.5)
        self.assertFalse(result.ok)
        self.assertIn("timeout", result.error.lower())
        self.assertLess(result.duration_ms, 5000)
        self.assertFalse(result.all_passed)

    def test_runtime_exception_is_reported(self):
        result = run_code_tests("def f():\n    return 1 / 0", ["f() == 1"])
        self.assertTrue(result.ok)  # the harness ran; the check itself failed
        self.assertEqual((result.passed, result.total), (0, 1))
        self.assertFalse(result.all_passed)
        top_level = run_code_tests("def f():\n    return 1 / 0\nf()", ["f() == 1"])
        self.assertFalse(top_level.ok)
        self.assertIn("ZeroDivisionError", top_level.error)

    def test_validate_code_requires_function(self):
        with self.assertRaises(ToolError):
            validate_python_code("value = 3")


if __name__ == "__main__":
    unittest.main()
