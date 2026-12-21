import random
import tempfile
import unittest
from pathlib import Path

from agentlab.prompts import (
    PromptRegistry, _clip_lesson, bound_lesson_records, bound_lessons,
    compose_system_prompt,
)
from agentlab.store import Store
from agentlab.types import AgentSpec


class PromptsTests(unittest.TestCase):
    def test_compose_unknown_variant(self):
        spec = AgentSpec(name="a", role="Generalist", kind="x", system_prompt="", allowed_tools=[], subtask_id="s")
        with self.assertRaises(ValueError):
            compose_system_prompt(spec, "nope")

    def test_registry_unknown_strategy(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "agentlab.db")
            try:
                with self.assertRaises(ValueError):
                    PromptRegistry(store, strategy="nope")
                registry = PromptRegistry(store, strategy="ucb")
                with self.assertRaises(ValueError):
                    registry.set_strategy("nope")
            finally:
                store.close()

    def test_choose_no_variants_returns_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "agentlab.db")
            try:
                registry = PromptRegistry(store, strategy="ucb")
                registry.variants_for = lambda role: ()
                self.assertEqual(registry.choose("worker", random.Random(1)), "base")
            finally:
                store.close()

    def test_choose_untried_returns_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "agentlab.db")
            try:
                registry = PromptRegistry(store, strategy="ucb")
                registry.variants_for = lambda role: ("a", "b")
                registry.stats = lambda role: {}
                self.assertEqual(registry.choose("worker", random.Random(1), exploit=False), "a")
            finally:
                store.close()

    def test_clip_lesson_short_remaining(self):
        self.assertEqual(_clip_lesson("abcdef", 2), "ab")

    def test_clip_lesson_three_remaining(self):
        self.assertEqual(_clip_lesson("abcdef", 3), "abc")

    def test_bound_lessons_continue(self):
        result = bound_lessons(["hello", "world"], max_chars=5)
        self.assertEqual(result, ["hello"])

    def test_bound_lessons_does_not_stop_on_exact_fit(self):
        result = bound_lessons(["hello", "world"], max_chars=10)
        self.assertEqual(result, ["hello", "world"])

    def test_bound_lesson_records_continue(self):
        result = bound_lesson_records([("k1", "hello"), ("k2", "world")], max_chars=5)
        self.assertEqual(result, [("k1", "hello")])


if __name__ == "__main__":
    unittest.main()