import unittest

from agentlab.templates import parse_variables, render_template, validate_template_name


class TemplatesTests(unittest.TestCase):
    def test_validate_template_name(self):
        self.assertEqual(validate_template_name("report.v1"), "report.v1")
        with self.assertRaises(ValueError):
            validate_template_name("-bad")
        with self.assertRaises(ValueError):
            validate_template_name("a b")

    def test_render_template_escape_and_missing(self):
        self.assertEqual(render_template("{{ {x} }}", {"x": "v"}), "{ v }")
        with self.assertRaises(ValueError):
            render_template("{missing}", {})

    def test_parse_variables(self):
        self.assertEqual(parse_variables(["A=1", "B=two"]), {"A": "1", "B": "two"})
        with self.assertRaises(ValueError):
            parse_variables(["noequals"])
        with self.assertRaises(ValueError):
            parse_variables(["1bad=value"])


if __name__ == "__main__":
    unittest.main()