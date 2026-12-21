import time
import unittest

from agentlab.tools import (
    convert_units, csv_table, dataset_metrics, date_solve, hash_text, logic_solve,
    offline_synthesize_code, percent_solve, regex_solve, run_code_tests, safe_calc,
    _seccomp_program, sort_median, statistics_metrics, text_stats, transform_text,
    validate_python_code,
)
from agentlab.types import ToolError


class CalculatorTests(unittest.TestCase):
    def test_floor_and_modulo_by_zero(self):
        for expression in ["1 // 0", "5 % 0"]:
            with self.subTest(expression=expression):
                with self.assertRaises(ToolError):
                    safe_calc(expression)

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


class BlockCToolsTests(unittest.TestCase):
    def test_statistics_metrics_and_validation(self):
        self.assertEqual(
            statistics_metrics("1, 2, 3, 4", "variance, stddev, p50, p90, p95"),
            "variance=1.25; stddev=1.1180339887; p50=2.5; p90=3.7; p95=3.85",
        )
        self.assertEqual(statistics_metrics("7", "variance, stddev, p50"),
                         "variance=0; stddev=0; p50=7")
        with self.assertRaises(ToolError):
            statistics_metrics("1, x", "mean")
        with self.assertRaises(ToolError):
            statistics_metrics("1, 2", "variance, p101")
        with self.assertRaises(ToolError):
            statistics_metrics("", "variance")

    def test_statistics_and_csv_edge_cases(self):
        with self.assertRaises(ToolError) as ctx:
            statistics_metrics([], "variance")
        self.assertIn("no numeric values", str(ctx.exception))
        self.assertEqual(statistics_metrics("5", "variance, stddev, p0, p50, p100"),
                         "variance=0; stddev=0; p0=5; p50=5; p100=5")
        self.assertEqual(statistics_metrics([1, 2, 3], "p50"), "p50=2")
        with self.assertRaises(ToolError) as ctx:
            csv_table("a,b", "rows")
        self.assertIn("at least one data row", str(ctx.exception))
        self.assertEqual(csv_table("a,b\n1,2", "rows, columns, sum(a)"),
                         "rows=1; columns=2; sum_a=1")

    def test_extended_units_and_compound_interest(self):
        self.assertEqual(convert_units("2", "ms", "us"), "2000 us")
        self.assertEqual(convert_units("2", "ms", "µs"), "2000 us")
        self.assertEqual(convert_units("1", "µs", "ms"), "0.001 ms")
        self.assertEqual(convert_units("500", "ms", "s"), "0.5 s")
        self.assertEqual(convert_units("1", "h", "min"), "60 min")
        self.assertEqual(convert_units("1", "d", "h"), "24 h")
        self.assertEqual(convert_units("2", "GB", "MB"), "2000 MB")
        self.assertEqual(convert_units("1", "TB", "GB"), "1000 GB")
        self.assertEqual(convert_units("1024", "KB", "MB"), "1.024 MB")
        with self.assertRaises(ToolError):
            convert_units("1", "ms", "m")
        self.assertEqual(percent_solve("compound_interest",
                                      {"principal": "1000", "rate": "5", "years": "3"}),
                         "1157.625")
        self.assertEqual(percent_solve("compound_interest",
                                      {"principal": "500", "rate": "10", "years": "2"}),
                         "605")
        self.assertEqual(percent_solve("compound_interest",
                                      {"principal": "100", "rate": "0", "years": "10"}),
                         "100")
        with self.assertRaises(ToolError):
            percent_solve("compound_interest",
                          {"principal": "100", "rate": "5", "years": "-1"})
        with self.assertRaises(ToolError):
            percent_solve("compound_interest",
                          {"principal": "100", "rate": "-100", "years": "1"})

    def test_timezone_offset_difference(self):
        self.assertEqual(date_solve("tz_offset_difference", {
            "start": "2026-01-01T12:00:00+01:00", "end": "2026-07-01T12:00:00+02:00"}), "1")
        self.assertEqual(date_solve("tz_offset_difference", {
            "start": "2026-07-01T12:00:00Z", "end": "2026-07-01T14:00:00+02:00"}), "2")
        self.assertEqual(date_solve("tz_offset_difference", {
            "start": "2026-07-01T12:00:00+02:00", "end": "2026-07-01T14:00:00+02:00"}), "0")
        with self.assertRaises(ToolError) as ctx:
            date_solve("tz_offset_difference", {
                "start": "2026-01-01T12:00:00", "end": "2026-01-01T12:00:00Z"})
        self.assertIn("UTC offset", str(ctx.exception))
        with self.assertRaises(ToolError):
            date_solve("tz_offset_difference", {
                "start": "not-a-date+01:00", "end": "2026-01-01T12:00:00Z"})

    def test_hash_known_vectors(self):
        sha_empty = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"
        sha_abc = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
        self.assertEqual(hash_text("sha256", ""), sha_empty)
        self.assertEqual(hash_text("SHA-256", "abc"), sha_abc)
        self.assertEqual(hash_text("crc32", "123456789"), "cbf43926")
        self.assertEqual(hash_text("CRC32", ""), "00000000")
        with self.assertRaises(ToolError):
            hash_text("md5", "abc")
        with self.assertRaises(ToolError):
            hash_text("sha256", "a" * 10001)

    def test_sort_median_duplicates_and_negatives(self):
        self.assertEqual(sort_median("3, -1, 2, 2", "sorted, median"),
                         "sorted=-1, 2, 2, 3; median=2")
        self.assertEqual(sort_median([4, -1, 2, 2], "sorted, median"),
                         "sorted=-1, 2, 2, 4; median=2")
        self.assertEqual(sort_median("5, -5, 0, 2.5", "sorted, median"),
                         "sorted=-5, 0, 2.5, 5; median=1.25")
        self.assertEqual(sort_median("7", "sorted, median"), "sorted=7; median=7")
        with self.assertRaises(ToolError):
            sort_median("", "median")
        with self.assertRaises(ToolError):
            sort_median("1, x", "sorted")
        with self.assertRaises(ToolError):
            sort_median("1, 2", "mean")

    def test_csv_table_metrics_and_errors(self):
        table = "name,score\nAnn,10\nBob,20\nCid,30"
        self.assertEqual(
            csv_table(table, "rows, columns, sum(score), count(score>15), count(name=Ann)"),
            "rows=3; columns=2; sum_score=60; count_score_gt_15=2; count_name_eq_Ann=1",
        )
        self.assertEqual(csv_table("a,b\n1,2\n3,4", "filter(a>=3), count(b!=2)"),
                         "count_a_gte_3=1; count_b_ne_2=1")
        for bad, spec in [
            ("", "rows"),
            ("name,score\nAnn", "rows"),
            ("name,score\nAnn,10,extra", "rows"),
            ("name,name\nA,B", "rows"),
            ("bad name\nA", "rows"),
        ]:
            with self.subTest(bad=bad):
                with self.assertRaises(ToolError):
                    csv_table(bad, spec)
        with self.assertRaises(ToolError) as ctx:
            csv_table(table, "sum(missing)")
        self.assertIn("unknown CSV column", str(ctx.exception))
        with self.assertRaises(ToolError) as ctx:
            csv_table("name,score\nAnn,x", "sum(score)")
        self.assertIn("non-numeric value", str(ctx.exception))

    def test_regex_find_count_replace_and_limits(self):
        self.assertEqual(regex_solve("count", r"\d+", "Order 12 and 345"), "2")
        self.assertEqual(regex_solve("find", r"\d+", "Order 12 and 345"), '["12", "345"]')
        self.assertEqual(regex_solve("find", r"z", "abc"), "[]")
        self.assertEqual(regex_solve("replace", r"\d+", "Order 12 and 345", "#"),
                         "Order # and #")
        with self.assertRaises(ToolError) as ctx:
            regex_solve("count", "(a", "abc")
        self.assertIn("invalid regex pattern", str(ctx.exception))
        with self.assertRaises(ToolError) as ctx:
            regex_solve("count", "a" * 201, "abc")
        self.assertIn("pattern is too long", str(ctx.exception))
        with self.assertRaises(ToolError) as ctx:
            regex_solve("count", "a", "a" * 4001)
        self.assertIn("text is too long", str(ctx.exception))
        with self.assertRaises(ToolError) as ctx:
            regex_solve("count", "a", "a" * 300)
        self.assertIn("too many matches", str(ctx.exception))
        with self.assertRaises(ToolError) as ctx:
            regex_solve("replace", "a", "a" * 100, "x" * 100)
        self.assertIn("result is too long", str(ctx.exception))

    def test_regex_branch_coverage(self):
        self.assertEqual(regex_solve("count", r"[ab]+", "a b c"), "2")
        self.assertEqual(regex_solve("count", r"(a){2}", "aa aa"), "2")
        self.assertEqual(regex_solve("count", r"(a)b", "ab ab"), "2")
        self.assertEqual(regex_solve("count", r"(?:a)+", "aaa"), "1")
        self.assertEqual(regex_solve("count", r"(?P<x>a)", "a a"), "2")
        self.assertEqual(regex_solve("count", r"(?=a)a", "aa"), "2")

    def test_regex_redos_and_backtracking_limits(self):
        hostile = [
            ("(a+)+$", "nested quantifier"),
            ("(a+)*b", "nested quantifier"),
            ("(a|a)+$", "alternation"),
            ("(a)\\1", "backreferences"),
            ("a{1000}", "repetition count"),
        ]
        for pattern, message in hostile:
            started = time.perf_counter()
            with self.subTest(pattern=pattern):
                with self.assertRaises(ToolError) as ctx:
                    regex_solve("count", pattern, "a" * 80 + "!", timeout_s=0.5)
                self.assertIn("unsafe regex rejected", str(ctx.exception))
                self.assertIn(message, str(ctx.exception))
            self.assertLess(time.perf_counter() - started, 1.0)
        started = time.perf_counter()
        with self.assertRaises(TimeoutError) as ctx:
            regex_solve("count", "a*" * 8 + "b", "a" * 80 + "!", timeout_s=0.05)
        self.assertIsInstance(ctx.exception, ToolError)
        self.assertIn("regex timed out after", str(ctx.exception))
        self.assertIn("(limit 0.050s)", str(ctx.exception))
        self.assertIn("backtracking", str(ctx.exception))
        self.assertLess(time.perf_counter() - started, 2.0)
        with self.assertRaises(TimeoutError):
            regex_solve("count", "a*" * 8 + "b", "a" * 80 + "!", timeout_s=0.05)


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

    def test_validate_python_code_allowed_import(self):
        validate_python_code("from math import sqrt\ndef f():\n    return sqrt(4)")

    def test_validate_python_code_banned_import_name(self):
        with self.assertRaises(ToolError):
            validate_python_code("from math import *\ndef f():\n    return 1")

    def test_seccomp_program_branches(self):
        self.assertIsNone(_seccomp_program("unknown-arch"))
        program = _seccomp_program("x86_64")
        self.assertIsInstance(program, list)
        program2 = _seccomp_program("aarch64")
        self.assertTrue(program2 is None or isinstance(program2, list))


class CoverageBehaviorTests(unittest.TestCase):
    def test_transform_text_requires_operation(self):
        with self.assertRaises(ToolError):
            transform_text("abc", "")

    def test_logic_empty_boolean_raises(self):
        with self.assertRaises(ToolError):
            logic_solve("boolean", "")

    def test_convert_units_unknown_target_raises(self):
        with self.assertRaises(ToolError):
            convert_units(1, "m", "lightyear")

    def test_safe_calc_deep_nesting_raises(self):
        with self.assertRaises(ToolError):
            safe_calc("1+" * 26 + "2")


if __name__ == "__main__":
    unittest.main()
