import json
import unittest

from agentlab.planner import (
    compose_answer, extract_checks, parse_instruction, parse_plan_response, plan_structured,
    repair_plan, split_numbered_parts, validate_plan,
)
from agentlab.types import Plan, PlanValidationError, Subtask


class StructuredPlannerTests(unittest.TestCase):
    def test_multi_part_plan(self):
        goal = (
            "Complete all parts.\n"
            "(1) Calculate: (2 + 3) * 4.\n"
            '(2) Analyze the text: "One two. Three!"\n'
            "(3) Data: 1, 2, 3. Compute: total, mean.\n"
        )
        plan = plan_structured(goal)
        self.assertEqual(plan.planner, "structured")
        self.assertEqual([s.kind for s in plan.subtasks],
                         ["calculate", "text_stats", "dataset", "synthesize"])
        self.assertEqual(plan.root_id, "synth")
        self.assertEqual([s.part_label for s in plan.subtasks], ["part1", "part2", "part3", None])
        self.assertEqual(plan.subtasks[2].inputs, {"values": "1, 2, 3", "metrics": "total, mean"})
        self.assertEqual(plan.subtasks[3].depends_on, ["s1", "s2", "s3"])
        validate_plan(plan)

    def test_single_kinds(self):
        calc = plan_structured("What is 17 * 6 + 45 / 9?")
        self.assertEqual((calc.root_id, calc.subtasks[0].kind, calc.subtasks[0].inputs["expression"]),
                         ("step_1", "calculate", "17 * 6 + 45 / 9"))
        self.assertEqual(calc.subtasks[0].depends_on, [])
        trans = parse_instruction(
            'Transform the text: "Alpha Beta" Operation: reverse_words then upper.', "s1")
        self.assertEqual(trans.kind, "text_transform")
        self.assertEqual(trans.inputs["operations"], "reverse_words then upper")
        logic = parse_instruction(
            "Logic: Evaluate the boolean expression: A OR B with A=true, B=false.", "s1")
        self.assertEqual(logic.kind, "logic")
        self.assertEqual(logic.inputs["mode"], "boolean")
        seq = parse_instruction("Next number in the sequence: 1, 2, 3, 4.", "s1")
        self.assertEqual(seq.inputs["mode"], "sequence")
        units = parse_instruction("Convert: 2.5 km to m.", "s1")
        self.assertEqual((units.kind, units.inputs["from_unit"], units.inputs["to_unit"]),
                         ("units", "km", "m"))
        date = parse_instruction("Date: Add 10 days to 2026-01-01.", "s1")
        self.assertEqual((date.kind, date.inputs["mode"]), ("datetime", "add_days"))
        percent = parse_instruction("Discount: price 120 with discount 25%.", "s1")
        self.assertEqual((percent.kind, percent.inputs["mode"]), ("percent", "discount"))
        interest = parse_instruction(
            "Interest: principal 1000 at 5% for 3 years (simple).", "s1")
        self.assertEqual((interest.kind, interest.inputs["mode"]), ("percent", "simple_interest"))
        general = plan_structured("Tell me a story about a careful robot.")
        self.assertEqual(general.planner, "single")
        self.assertEqual(general.subtasks[0].kind, "general")

    def test_numbered_parts_must_be_sequential(self):
        self.assertIsNone(split_numbered_parts("(1) A\n(3) B"))
        self.assertIsNone(split_numbered_parts("just text"))
        self.assertEqual(len(split_numbered_parts("(1) A\n(2) B") or []), 2)

    def test_code_plan_extracts_checks(self):
        goal = (
            "Write a Python function `def slugify(text):` that makes slugs.\n"
            "Checks:\n"
            '- slugify("Hello World!") == "hello-world"\n'
            "- assert slugify('A B') == 'a-b'\n"
        )
        plan = plan_structured(goal)
        self.assertEqual(plan.planner, "code")
        self.assertEqual(plan.subtasks[0].kind, "code")
        self.assertEqual(plan.subtasks[0].inputs["function_name"], "slugify")
        self.assertEqual(plan.subtasks[0].inputs["tests"],
                         ['slugify("Hello World!") == "hello-world"', "slugify('A B') == 'a-b'"])
        self.assertEqual(extract_checks("no checks here"), [])

    def test_empty_goal_rejected(self):
        with self.assertRaises(ValueError):
            plan_structured("   ")

    def test_plan_validation_errors(self):
        def base(**overrides):
            fields = {"id": "a", "title": "a", "kind": "calculate", "instruction": "x"}
            fields.update(overrides)
            return Plan(goal="g", subtasks=[Subtask(**fields)], root_id="a")
        validate_plan(base())
        with self.assertRaises(PlanValidationError):
            validate_plan(base(depends_on=["a"]))
        with self.assertRaises(PlanValidationError):
            validate_plan(base(depends_on=["missing"]))
        with self.assertRaises(PlanValidationError):
            validate_plan(Plan(goal="g", subtasks=[], root_id="a"))
        duplicate = Plan(goal="g", subtasks=[
            Subtask(id="a", title="a", kind="calculate", instruction="x"),
            Subtask(id="a", title="a", kind="calculate", instruction="y"),
        ], root_id="a")
        with self.assertRaises(PlanValidationError):
            validate_plan(duplicate)
        cycle = Plan(goal="g", subtasks=[
            Subtask(id="a", title="a", kind="calculate", instruction="x", depends_on=["b"]),
            Subtask(id="b", title="b", kind="calculate", instruction="y", depends_on=["a"]),
        ], root_id="a")
        with self.assertRaises(PlanValidationError):
            validate_plan(cycle)
        with self.assertRaises(PlanValidationError):
            validate_plan(base(kind="shell"))
        with self.assertRaises(PlanValidationError):
            validate_plan(Plan(goal="g", subtasks=[
                Subtask(id="a", title="a", kind="calculate", instruction="x"),
                Subtask(id="b", title="b", kind="calculate", instruction="y"),
            ], root_id="a"))


class LlmPlanParsingTests(unittest.TestCase):
    def test_parses_fenced_json_with_dependencies(self):
        text = "```json\n" + json.dumps({"subtasks": [
            {"id": "s1", "title": "first", "kind": "calculate", "instruction": "compute a",
             "depends_on": [], "part_label": "part1"},
            {"id": "s2", "title": "second", "kind": "general", "instruction": "explain",
             "depends_on": ["s1"], "part_label": "part2"},
            {"id": "s3", "title": "third", "kind": "text_stats", "instruction": "count",
             "depends_on": []},
        ]}) + "\n```"
        plan = parse_plan_response(text, "goal", max_subtasks=12)
        self.assertEqual(plan.planner, "llm")
        self.assertEqual(plan.root_id, "synth")
        self.assertEqual(plan.subtasks[-1].depends_on, ["s2", "s3"])
        self.assertEqual(plan.subtask("s2").part_label, "part2")
        self.assertEqual(plan.subtask("s3").part_label, "part1")
        validate_plan(plan)

    def test_single_subtask_has_no_synth(self):
        text = json.dumps({"subtasks": [{"id": "only", "kind": "general",
                                         "instruction": "solve it"}]})
        plan = parse_plan_response(text, "goal")
        self.assertEqual(plan.root_id, "only")
        self.assertEqual(len(plan.subtasks), 1)
        self.assertEqual(plan.subtasks[0].kind, "general")

    def test_rejects_bad_plans(self):
        bad_payloads = [
            "not json",
            json.dumps({"subtasks": []}),
            json.dumps({"subtasks": [{"id": "s1", "kind": "shell", "instruction": "x"}]}),
            json.dumps({"subtasks": [{"id": "s1", "kind": "general", "instruction": ""}]}),
            json.dumps({"subtasks": [{"id": "s1", "kind": "general", "instruction": "x",
                                      "depends_on": ["nope"]}]}),
            json.dumps({"subtasks": [
                {"id": "s1", "kind": "general", "instruction": "x", "depends_on": ["s2"]},
                {"id": "s2", "kind": "general", "instruction": "y", "depends_on": ["s1"]},
            ]}),
            json.dumps({"subtasks": [{"id": "s1", "kind": "general", "instruction": "x"}] * 12}),
            json.dumps({"subtasks": [{"id": "s1", "kind": "general", "instruction": "x" * 9000}]}),
            json.dumps({"subtasks": "wrong"}),
        ]
        for text in bad_payloads:
            with self.subTest(text=text[:80]):
                with self.assertRaises(PlanValidationError):
                    parse_plan_response(text, "goal", max_subtasks=12)

    def test_huge_ids_are_sanitised(self):
        text = json.dumps({"subtasks": [
            {"id": "x" * 200, "kind": "general", "instruction": "a"},
            {"id": "x" * 200, "kind": "general", "instruction": "b"},
        ]})
        plan = parse_plan_response(text, "goal")
        self.assertEqual(len({s.id for s in plan.subtasks}), len(plan.subtasks))

    def test_compose_answer(self):
        goal = "(1) Calculate: 1 + 1.\n(2) Calculate: 2 + 2.\n"
        plan = plan_structured(goal)
        deps = {"s1": {"answer": "2"}, "s2": {"answer": "4"}}
        self.assertEqual(compose_answer(plan, deps), "part1=2 | part2=4")

    def test_validate_plan_errors(self):
        from agentlab.types import PlanValidationError
        plan = Plan(goal="g", subtasks=[Subtask(id="s1", title="t", kind="calculate",
                                                instruction="x", inputs="bad", depends_on=[])],
                    root_id="s1")
        with self.assertRaises(PlanValidationError):
            validate_plan(plan)
        plan2 = Plan(goal="g", subtasks=[Subtask(id="s1", title="t", kind="calculate",
                                                 instruction="", inputs={}, depends_on=[])],
                     root_id="s1")
        with self.assertRaises(PlanValidationError):
            validate_plan(plan2)
        plan3 = Plan(goal="g", subtasks=[Subtask(id="s1", title="t", kind="calculate",
                                                 instruction="x", inputs={}, part_label="bad label",
                                                 depends_on=[])], root_id="s1")
        with self.assertRaises(PlanValidationError):
            validate_plan(plan3)

    def test_repair_plan_unknown_returns_none(self):
        plan = plan_structured("What is 2 + 2?")
        self.assertIsNone(repair_plan(plan, "missing"))

    def test_compose_answer_non_synthesize_root(self):
        plan = Plan(goal="g", subtasks=[Subtask(id="s1", title="t", kind="calculate",
                                                instruction="x", inputs={}, depends_on=[])],
                    root_id="s1")
        result = compose_answer(plan, {"s1": {"answer": "42"}})
        self.assertEqual(result, "42")

    def test_parse_plan_response_errors(self):
        from agentlab.types import PlanValidationError
        with self.assertRaises(PlanValidationError):
            parse_plan_response("not json", "g")
        with self.assertRaises(PlanValidationError):
            parse_plan_response('{"subtasks": [42]}', "g")
        with self.assertRaises(PlanValidationError):
            parse_plan_response('{"subtasks": [{"id":"s1","kind":"calculate","instruction":"x"}, {"id":"s2","kind":"calculate","instruction":"y"}]}',
                                "g", max_subtasks=1)


if __name__ == "__main__":
    unittest.main()
