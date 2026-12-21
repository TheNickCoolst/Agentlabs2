"""Fuzz and robustness tests: malformed input must fail safely, never crash or hang."""
import ast
import json
import random
import re
import unittest
from fractions import Fraction

from agentlab.planner import (
    parse_instruction, parse_plan_response, plan_structured, split_numbered_parts, validate_plan,
)
from agentlab.tools import dataset_metrics, safe_calc, text_stats, transform_text
from agentlab.types import Plan, PlanValidationError, Subtask, ToolError, validate_policy_dict
from agentlab.verification import metrics_equal, parse_key_values, verify_subtask

_NOISE_ALPHABET = "abcxyz0123456789_+-*/%()[]{}.,'\"\\;: ="


def _random_text(rng, max_len=30):
    return "".join(rng.choice(_NOISE_ALPHABET) for _ in range(rng.randint(0, max_len)))


def _fraction_eval(node):
    if isinstance(node, ast.Expression):
        return _fraction_eval(node.body)
    if isinstance(node, ast.Constant):
        return Fraction(node.value)
    if isinstance(node, ast.UnaryOp):
        value = _fraction_eval(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left, right = _fraction_eval(node.left), _fraction_eval(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
    raise ValueError("unexpected node")


def _gen_expression(rng, depth=0):
    if depth >= 2 or rng.random() < 0.4:
        return str(rng.randint(1, 15))
    op = rng.choice(["+", "-", "*", "/"])
    return f"({_gen_expression(rng, depth + 1)} {op} {_gen_expression(rng, depth + 1)})"


def _gen_property_expression(rng, depth=0):
    if depth >= 3 or rng.random() < 0.35:
        if rng.random() < 0.2:
            return f"{rng.randint(0, 9)}.{rng.randint(0, 99)}"
        return str(rng.randint(0, 20))
    op = rng.choice(["+", "-", "*", "/", "+", "-", "*"])
    left = _gen_property_expression(rng, depth + 1)
    right = _gen_property_expression(rng, depth + 1)
    if rng.random() < 0.15:
        left = "-" + left
    if rng.random() < 0.15:
        right = "-" + right
    return f"({left} {op} {right})"


class CalculatorFuzzTests(unittest.TestCase):
    def test_random_expressions_match_exact_fraction_reference(self):
        rng = random.Random(20261221)
        checked = 0
        for _ in range(400):
            expr = _gen_expression(rng)
            try:
                expected = _fraction_eval(ast.parse(expr, mode="eval"))
            except ZeroDivisionError:
                continue
            got = safe_calc(expr)
            self.assertRegex(got, r"^-?\d+(?:\.\d+)?$")
            self.assertLessEqual(abs(float(got) - float(expected)), 1e-6, f"{expr} -> {got} != {expected}")
            checked += 1
        self.assertGreater(checked, 350)

    def test_property_1000_expressions_match_python_reference(self):
        rng = random.Random(81001)
        checked = 0
        attempts = 0
        while checked < 1000:
            attempts += 1
            self.assertLess(attempts, 2000)
            expr = _gen_property_expression(rng)
            try:
                expected = _fraction_eval(ast.parse(expr, mode="eval"))
            except ZeroDivisionError:
                continue
            got = safe_calc(expr)
            expected_float = float(expected)
            tolerance = max(1e-6, abs(expected_float) * 1e-9)
            self.assertAlmostEqual(float(got), expected_float, delta=tolerance,
                                   msg=f"{expr} -> {got} != {expected}")
            checked += 1
        self.assertEqual(checked, 1000)

    def test_dangerous_expressions_are_rejected(self):
        for expr in [
            "__import__('os').system('echo pwned')",  # slop-ignore: test input
            "().__class__.__base__.__subclasses__()",
            "open('/etc/passwd').read()",
            "lambda: 1",
            "(1).__class__",
            "exec('1')",  # slop-ignore: test input
            "eval('1')",  # slop-ignore: test input
            "globals()['__builtins__']",
            "1 if True else 2",
            "2 ** 999",
            "1 / 0",
            "1 << 1000000",
            "a + b",
            "'x' * 10",
            "[x for x in range(3)]",
            "{1: 2}",
            "f'{1}'",
            "1 .__class__",
            "9**9**9",
            "round(1, 99)",
            "sqrt(-1)",
        ]:
            with self.subTest(expr=expr):
                with self.assertRaises(ToolError):
                    safe_calc(expr)

    def test_random_noise_never_raises_unexpected_exceptions(self):
        rng = random.Random(7)
        for _ in range(300):
            text = _random_text(rng)
            try:
                result = safe_calc(text)
            except ToolError:
                continue
            self.assertRegex(result, r"^-?\d+(?:\.\d+)?$")
            self.assertLessEqual(len(result), 60)

    def test_long_and_deeply_nested_input_is_rejected(self):
        with self.assertRaises(ToolError):
            safe_calc("(" * 200 + "1" + ")" * 200)
        with self.assertRaises(ToolError):
            safe_calc("1+" * 200 + "1")
        with self.assertRaises(ToolError):
            safe_calc("abs(" * 40 + "1" + ")" * 40)


class ToolFuzzTests(unittest.TestCase):
    def test_text_stats_matches_independent_count_on_unicode_noise(self):
        samples = [
            "ÄÖÜ agents, plan & verify! 123 45.6",
            "   ...   ",
            "word " * 200,
            "a-b c'd e2f",
            "Emoji 😀 test? Yes!",
        ]
        rng = random.Random(11)
        for _ in range(40):
            samples.append("".join(rng.choice("abcÄÖ 123.,!?-_'😀") for _ in range(rng.randint(0, 80))))
        for text in samples:
            result = text_stats(text)
            words = len(re.findall(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*", text))
            self.assertIn(f"word_count={words};", result, text)
            self.assertRegex(result, r"^word_count=\d+; sentence_count=\d+; longest_word=[^;]*$")

    def test_dataset_metrics_round_numbers_and_rejects_garbage(self):
        for values in [[1, 2, 3], [4, 9, 7, 10], [-5, 0, 5], [2.5, 7.5]]:
            text = ", ".join(str(v) for v in values)
            parsed = parse_key_values(dataset_metrics(text, "total, mean, range"))
            self.assertAlmostEqual(float(parsed["total"]), sum(values), places=6)
            self.assertAlmostEqual(float(parsed["mean"]), sum(values) / len(values), places=6)
            self.assertAlmostEqual(float(parsed["range"]), max(values) - min(values), places=6)
        parsed_mixed = parse_key_values(dataset_metrics("1, x, 3", "total, count"))
        self.assertEqual(parsed_mixed, {"total": "4", "count": "2"})
        for bad in ["", "not numbers", "x, y"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ToolError):
                    dataset_metrics(bad, "mean")

    def test_transform_text_rejects_unknown_operations_among_noise(self):
        rng = random.Random(3)
        for _ in range(60):
            ops = " then ".join(rng.choice(["lower", "upper", "slug", "explode", "reverse_words"]) for _ in range(rng.randint(1, 4)))
            try:
                result = transform_text("Agent Lab 2026", ops)
            except ToolError:
                self.assertIn("explode", ops)
                continue
            self.assertIsInstance(result, str)


class PlannerFuzzTests(unittest.TestCase):
    def test_random_goal_text_never_crashes_planner(self):
        rng = random.Random(99)
        for _ in range(200):
            text = _random_text(rng, 80).strip()
            subtask = parse_instruction(text, "step_1")
            self.assertIsInstance(subtask, Subtask)
            self.assertTrue(subtask.kind)
            if not text:
                with self.assertRaises(ValueError):
                    plan_structured(text)
            else:
                plan = plan_structured(text)
                validate_plan(plan)
                self.assertGreaterEqual(len(plan.subtasks), 1)

    def test_generated_numbered_lists_round_trip(self):
        rng = random.Random(5)
        for count in (2, 3, 5, 9):
            parts = [f"Calculate: {rng.randint(1, 20)} + {rng.randint(1, 20)}." for _ in range(count)]
            goal = "Complete all parts.\n" + "\n".join(f"({i}) {p}" for i, p in enumerate(parts, 1))
            parsed = split_numbered_parts(goal)
            self.assertEqual(len(parsed or []), count)
            plan = plan_structured(goal)
            self.assertEqual(len(plan.subtasks), count + 1)
            self.assertEqual([s.kind for s in plan.subtasks[:-1]], ["calculate"] * count)
            validate_plan(plan)
        self.assertIsNone(split_numbered_parts("(1) A\n(2) B\n(4) D"))
        self.assertIsNone(split_numbered_parts("(2) A\n(1) B"))

    def test_random_planner_payloads_only_succeed_or_raise_validation_error(self):
        rng = random.Random(81234)
        payloads = [_random_text(rng, 120) for _ in range(200)]
        for _ in range(160):
            payload = {"subtasks": []}
            for _ in range(rng.randint(0, 5)):
                payload["subtasks"].append({
                    "id": rng.choice([None, 1, [], "s1", "x" * 80, "synth"]),
                    "kind": rng.choice(["general", "calculate", "shell", [], None, {}]),
                    "instruction": rng.choice(["do it", "", None, 5, "x" * 500]),
                    "title": rng.choice(["t", None, [], 7]),
                    "depends_on": rng.choice([[], ["s1"], "s1", [1], None]),
                    "part_label": rng.choice([None, "part1", "bad label", [], 3]),
                })
            payloads.append(json.dumps(payload))
        payloads.extend([
            '{"subtasks":[{"kind":[],"instruction":"x"}]}',
            '{"subtasks":[{"kind":{},"instruction":"x"}]}',
            "{" + "[" * 5000 + "}",
            "```json\n{\"subtasks\": []}\n```",
        ])
        for text in payloads:
            try:
                plan = parse_plan_response(text, "goal", max_subtasks=12)
            except PlanValidationError:
                continue
            validate_plan(plan)
            self.assertTrue(plan.subtasks)

    def test_deep_numbering_and_long_digits_fail_safely(self):
        rng = random.Random(82002)
        huge = "9" * 5000
        for text in (
            f"({huge}) A\n(2) B",
            f"{huge}. A\n2. B",
            f"({huge}) A\n" + "\n".join(f"({i}) B" for i in range(2, 8)),
        ):
            self.assertIsNone(split_numbered_parts(text))
            plan = plan_structured(text)
            validate_plan(plan)
        for count in (2, 5, 12, 40, 130):
            lines = []
            for number in range(1, count + 1):
                marker = rng.choice([f"({number})", f"{number}.", f"{number})"])
                indent = "  " * rng.randint(0, 8)
                lines.append(
                    f"{indent}{marker} Calculate: {rng.randint(0, 99)} + {rng.randint(0, 99)}.")
            goal = "Complete all parts.\n" + "\n".join(lines)
            parsed = split_numbered_parts(goal)
            self.assertEqual(len(parsed or []), count)
            try:
                plan = plan_structured(goal)
            except PlanValidationError:
                self.assertGreater(count, 12)
                continue
            validate_plan(plan)
            self.assertEqual(len(plan.subtasks), count + 1)
        nested = ["1. Calculate: 1 + 1."]
        for depth in range(1, 80):
            nested.append("  " * min(depth, 12) + f"{depth}.1 Calculate: {depth} + 1.")
        plan = plan_structured("Complete all parts.\n" + "\n".join(nested))
        validate_plan(plan)
        for _ in range(100):
            goal = _random_text(rng, 200).strip()
            if not goal:
                continue
            try:
                plan = plan_structured(goal)
            except PlanValidationError:
                continue
            validate_plan(plan)

    def test_validate_plan_rejects_bad_graphs(self):
        def make(subtasks, root="s1"):
            return Plan(goal="test", subtasks=subtasks, root_id=root, planner="structured")

        def sub(sid, deps=(), kind="general"):
            return Subtask(id=sid, title="t", kind=kind, instruction="do it", inputs={},
                           depends_on=list(deps), verifier={}, part_label=None, ordinal=0)

        bad_graphs = [
            make([sub("s1", ["s2"]), sub("s2", ["s1"])], root="s2"),      # cycle
            make([sub("s1"), sub("s1")]),                                   # duplicate id
            make([sub("s1", ["missing"])]),                                 # unknown dependency
            make([sub("s1", ["s1"])]),                                      # self dependency
            make([sub("s1")], root="other"),                                # missing root
            make([]),                                                       # empty
            make([Subtask(id="bad id", title="t", kind="general", instruction="x", inputs={},
                          depends_on=[], verifier={}, part_label=None, ordinal=0)]),
            make([Subtask(id="s1", title="t", kind="nope", instruction="x", inputs={},
                          depends_on=[], verifier={}, part_label=None, ordinal=0)]),
        ]
        for plan in bad_graphs:
            with self.subTest(plan=plan):
                with self.assertRaises(PlanValidationError):
                    validate_plan(plan)

    def test_policy_validation_rejects_random_bad_shapes(self):
        for bad in [None, [], "x", 5, {"unknown": 1}, {"explore": []},
                    {"explore": {"code": 0}}, {"explore": {"code": 6}},
                    {"explore": {"code": True}}, {"explore": {"nope": 2}},
                    {"prompt_strategy": "greedy"}]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_policy_dict(bad)
        self.assertEqual(validate_policy_dict({"explore": {"code": 1}, "prompt_strategy": "ucb"})["explore"], {})
        self.assertEqual(validate_policy_dict({})["prompt_strategy"], "ucb")


class VerifierRobustnessTests(unittest.TestCase):
    def test_parse_key_values_rejects_malformed_strings(self):
        for text in ["", ";", "a=", "=1", "a=1; a=2", "a=1; b", "1a=2"]:
            with self.subTest(text=text):
                self.assertIsNone(parse_key_values(text))
        self.assertEqual(parse_key_values("A = 1 ; b=two"), {"a": "1", "b": "two"})

    def test_metrics_equal_reports_missing_and_wrong_values(self):
        ok, _ = metrics_equal("total=3; mean=1.5", "mean=1.5; total=3")
        self.assertTrue(ok)
        ok, message = metrics_equal("total=3", "total=3; mean=1.5")
        self.assertFalse(ok)
        self.assertIn("mean", message)
        ok, message = metrics_equal("total=4; mean=1.5", "total=3; mean=1.5")
        self.assertFalse(ok)
        self.assertIn("total", message)

    def test_unknown_kind_and_blank_answer_fail_closed(self):
        sub = Subtask(id="s", title="t", kind="unknown_kind", instruction="x", inputs={},
                      depends_on=[], verifier={}, part_label=None, ordinal=0)
        result = verify_subtask(sub, "something")
        self.assertFalse(result.passed)
        self.assertIn("no verifier", result.message)
        general = Subtask(id="s", title="t", kind="general", instruction="x", inputs={},
                          depends_on=[], verifier={}, part_label=None, ordinal=0)
        self.assertFalse(verify_subtask(general, "   ").passed)


if __name__ == "__main__":
    unittest.main()
