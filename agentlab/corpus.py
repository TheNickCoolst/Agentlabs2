"""Reproducible benchmark corpus with hand-written ground truth (no oracle leakage into agents)."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class BenchmarkTask:
    id: str
    category: str
    split: str
    goal: str
    grading: str  # "parts" | "scalar" | "code" | "rubric"
    expected: dict[str, str] | str | None = None
    tests: tuple[str, ...] = field(default_factory=tuple)
    tags: tuple[str, ...] = field(default_factory=tuple)
    rubric: tuple[dict[str, Any], ...] = field(default_factory=tuple)


def _multi(task_id: str, split: str, parts: list[str], expected: list[str]) -> BenchmarkTask:
    labels = " | ".join(f"part{i}=<answer>" for i in range(1, len(parts) + 1))
    goal = (
        f"Complete all parts. Report the final answer as {labels} .\n"
        + "\n".join(f"({i}) {part}" for i, part in enumerate(parts, start=1))
    )
    return BenchmarkTask(
        id=task_id, category="multi_part", split=split, goal=goal, grading="parts",
        expected={f"part{i}": value for i, value in enumerate(expected, start=1)},
    )


def _single(task_id: str, split: str, goal: str, expected: str) -> BenchmarkTask:
    return BenchmarkTask(id=task_id, category="single_part", split=split, goal=goal,
                         grading="scalar", expected=expected)


def _code(task_id: str, split: str, goal: str, tests: list[str]) -> BenchmarkTask:
    return BenchmarkTask(id=task_id, category="code", split=split, goal=goal.strip() + "\n",
                         grading="code", tests=tuple(tests))


CORPUS: list[BenchmarkTask] = [
    # ------------------------------------------------------------ dev: multi_part
    _multi("D-M1", "dev", [
        "Calculate: (18 + 6) * 3 - 14 / 2.",
        'Analyze the text: "Agents plan, verify, and learn."',
        "Data: 4, 9, 7, 10. Compute: total, mean, range.",
    ], ["65", "word_count=5; sentence_count=1; longest_word=Agents",
        "total=30; mean=7.5; range=6"]),
    _multi("D-M2", "dev", [
        'Transform the text: "Agents Plan, Verify & Learn!" Operation: lowercase then slug.',
        "Logic: Next number in the sequence: 3, 7, 11, 15.",
    ], ["agents-plan-verify-learn", "19"]),
    _multi("D-M3", "dev", [
        "Calculate: 7 * (9 - 4) + 12 / 3.",
        "Logic: Evaluate the boolean expression: NOT (A AND B) OR C with A=true, B=false, C=false.",
        "Data: 12, 5, 20, 8, 15. Compute: total, median, max, min.",
    ], ["39", "true", "total=60; median=12; max=20; min=5"]),
    _multi("D-M4", "dev", [
        "Calculate: 2 ** 5 + 9 % 4.",
        'Transform the text: "beta Alpha gamma" Operation: sort_words then upper.',
        'Analyze the text: "One two three. Four five!"',
        "Logic: Next number in the sequence: 1, 4, 9, 16.",
    ], ["33", "ALPHA BETA GAMMA", "word_count=5; sentence_count=2; longest_word=three", "25"]),
    # ---------------------------------------------------------- dev: single_part
    _single("D-S1", "dev", "What is (13 + 7) * 5 - 12 / 4?", "97"),
    _single("D-S2", "dev", 'Analyze the text: "One agent. Many tasks."',
            "word_count=4; sentence_count=2; longest_word=agent"),
    # ----------------------------------------------------------------- dev: code
    _code("D-C1", "dev", """
Write a Python function `def slugify(text):` that converts text to a lowercase ASCII slug: keep letters and digits, replace each run of other characters with one hyphen, and remove leading or trailing hyphens.
Checks:
- slugify("Hello World!") == "hello-world"
- slugify("  AgentLab__2026  ") == "agentlab-2026"
- slugify("ÄÖÜ test") == "test"
""", ['slugify("Hello World!") == "hello-world"',
          'slugify("  AgentLab__2026  ") == "agentlab-2026"',
          'slugify("ÄÖÜ test") == "test"']),
    _code("D-C2", "dev", """
Write a Python function `def fibonacci(n):` that returns the n-th Fibonacci number with fibonacci(0) == 0 and fibonacci(1) == 1.
Checks:
- fibonacci(0) == 0
- fibonacci(1) == 1
- fibonacci(10) == 55
""", ["fibonacci(0) == 0", "fibonacci(1) == 1", "fibonacci(10) == 55"]),

    # ----------------------------------------------------------- test: multi_part
    _multi("T-M1", "test", [
        "Calculate: (42 / 6 + 5) * 4 - 7.",
        'Analyze the text: "Verify first; then repeat. Errors teach better prompts!"',
        "Data: 3, 8, 12, 5, 10, 2. Compute: total, mean, median, range.",
    ], ["41", "word_count=8; sentence_count=2; longest_word=prompts",
        "total=40; mean=6.6666666667; median=6.5; range=10"]),
    _multi("T-M2", "test", [
        'Transform the text: "  Multi-Agent  Systems__2026! " Operation: slug then upper.',
        "Logic: Next number in the sequence: 2, 6, 18, 54.",
        "Calculate: (15 - 3) * (8 + 2) / 6.",
    ], ["MULTI-AGENT-SYSTEMS-2026", "162", "20"]),
    _multi("T-M3", "test", [
        "Calculate: 100 / (5 ** 2) + 3 * (7 - 2).",
        'Analyze the text: "Small steps compound. Careful checks catch silent errors."',
        "Data: 18, 4, 9, 11, 6, 7. Compute: total, mean, median, min.",
    ], ["19", "word_count=8; sentence_count=2; longest_word=compound",
        "total=55; mean=9.1666666667; median=8; min=4"]),
    _multi("T-M4", "test", [
        'Transform the text: "one two three four" Operation: reverse_words then upper.',
        "Data: 2.5, 4.0, 7.5, 5.0. Compute: total, mean, median, range.",
        "Logic: Evaluate the boolean expression: (A OR B) AND NOT C with A=false, B=true, C=false.",
    ], ["FOUR THREE TWO ONE", "total=19; mean=4.75; median=4.5; range=5", "true"]),
    _multi("T-M5", "test", [
        "Calculate: 9 * 8 - 45 / 9 + 2 ** 3.",
        "Logic: Next number in the sequence: 5, 10, 20, 40.",
        'Analyze the text: "Parallel agents explore. One integrator selects."',
        'Transform the text: "Learn From Every Error" Operation: lower then slug.',
    ], ["75", "80", "word_count=6; sentence_count=2; longest_word=integrator",
        "learn-from-every-error"]),
    _multi("T-M6", "test", [
        "Data: 20, 15, 5, 10. Compute: total, mean, max, min, count.",
        "Calculate: (3 + 5) * (12 - 4) / 16.",
        "Logic: Evaluate the boolean expression: A AND (B OR NOT C) with A=true, B=false, C=true.",
    ], ["total=50; mean=12.5; max=20; min=5; count=4", "4", "false"]),
    _multi("T-M7", "test", [
        'Analyze the text: "It works. Does it scale? Test it repeatedly."',
        "Calculate: 64 % 7 + 11 * 3.",
        "Data: 6, 6, 8, 10, 10. Compute: total, mean, median, range.",
    ], ["word_count=8; sentence_count=3; longest_word=repeatedly", "34",
        "total=40; mean=8; median=8; range=4"]),
    _multi("T-M8", "test", [
        'Transform the text: "FAIL FAST, LEARN, RETRY." Operation: lower then slug.',
        "Logic: Next number in the sequence: 1, 2, 4, 8.",
        "Calculate: 14 + 6 * (5 - 2) ** 2 / 9.",
        "Data: 9, 3, 7, 1. Compute: median, range, max.",
    ], ["fail-fast-learn-retry", "16", "20", "median=5; range=8; max=9"]),
    _multi("T-M9", "test", [
        "Calculate: (81 / 9) ** 2 - 6 * 7.",
        "Logic: Evaluate the boolean expression: NOT A OR (B AND C) with A=true, B=true, C=false.",
        'Analyze the text: "Plan. Delegate. Verify. Integrate."',
    ], ["39", "false", "word_count=4; sentence_count=4; longest_word=Integrate"]),
    _multi("T-M10", "test", [
        "Data: 11, 14, 9, 16, 10. Compute: total, mean, median, range.",
        'Transform the text: "  __Agent Lab 2026__ " Operation: slug.',
        "Calculate: 8 * (4 + 3) - (20 / 5) ** 2.",
    ], ["total=60; mean=12; median=11; range=7", "agent-lab-2026", "40"]),

    # ---------------------------------------------------------- test: single_part
    _single("T-S1", "test", "What is 17 * 6 + 45 / 9?", "107"),
    _single("T-S2", "test", 'Analyze the text: "Fast, simple, and correct."',
            "word_count=4; sentence_count=1; longest_word=correct"),
    _single("T-S3", "test", 'Transform the text: "Alpha Beta Gamma" Operation: reverse_words.',
            "Gamma Beta Alpha"),
    _single("T-S4", "test", "Data: 5, 10, 15, 20. Compute: mean, median, range.",
            "mean=12.5; median=12.5; range=15"),
    _single("T-S5", "test", "Next number in the sequence: 10, 20, 40, 80.", "160"),
    _single("T-S6", "test",
            "Evaluate the boolean expression: (A AND B) OR NOT C with A=true, B=false, C=true.",
            "false"),

    # ----------------------------------------------------------------- test: code
    _code("T-C1", "test", """
Write a Python function `def is_palindrome(text):` that returns True when text is a palindrome after ignoring case and non-alphanumeric characters; otherwise False.
Checks:
- is_palindrome("A man, a plan, a canal: Panama") == True
- is_palindrome("AgentLab") == False
- is_palindrome("") == True
- is_palindrome("No 'x' in Nixon") == True
""", ['is_palindrome("A man, a plan, a canal: Panama") == True',
          'is_palindrome("AgentLab") == False', 'is_palindrome("") == True',
          'is_palindrome("No \'x\' in Nixon") == True']),
    _code("T-C2", "test", """
Write a Python function `def count_words(text):` that returns a dictionary mapping each lowercase word to its count. A word is a maximal run of letters and digits; ignore punctuation and case.
Checks:
- count_words("Agents plan, agents verify!") == {"agents": 2, "plan": 1, "verify": 1}
- count_words("One two three") == {"one": 1, "two": 1, "three": 1}
- count_words("") == {}
- count_words("A a A") == {"a": 3}
""", ['count_words("Agents plan, agents verify!") == {"agents": 2, "plan": 1, "verify": 1}',
          'count_words("One two three") == {"one": 1, "two": 1, "three": 1}',
          'count_words("") == {}', 'count_words("A a A") == {"a": 3}']),
    _code("T-C3", "test", """
Write a Python function `def slugify(text):` that converts text to a lowercase ASCII slug: keep letters and digits, replace each run of other characters with one hyphen, and remove leading or trailing hyphens.
Checks:
- slugify("Agent Lab") == "agent-lab"
- slugify("Hello, World!") == "hello-world"
- slugify("---") == ""
- slugify("Version 2.0") == "version-2-0"
""", ['slugify("Agent Lab") == "agent-lab"', 'slugify("Hello, World!") == "hello-world"',
          'slugify("---") == ""', 'slugify("Version 2.0") == "version-2-0"']),
    _code("T-C4", "test", """
Write a Python function `def fibonacci(n):` that returns the n-th Fibonacci number with fibonacci(0) == 0 and fibonacci(1) == 1.
Checks:
- fibonacci(2) == 1
- fibonacci(3) == 2
- fibonacci(15) == 610
- fibonacci(20) == 6765
""", ["fibonacci(2) == 1", "fibonacci(3) == 2", "fibonacci(15) == 610",
          "fibonacci(20) == 6765"]),
]


from .corpus_extra import EXTRA_CORPUS  # noqa: E402  (defined after helpers)

CORPUS.extend(EXTRA_CORPUS)


def tasks_for_split(split: str = "test") -> list[BenchmarkTask]:
    if split == "all":
        return list(CORPUS)
    return [task for task in CORPUS if task.split == split]


def select_tasks(split: str = "test", only: list[str] | None = None) -> list[BenchmarkTask]:
    """Return the split tasks, or exactly the tasks named in `only` (any split)."""
    if only:
        wanted = list(dict.fromkeys(
            str(item).strip() for item in only if str(item).strip()))
        by_id = {task.id: task for task in CORPUS}
        unknown = [task_id for task_id in wanted if task_id not in by_id]
        if unknown:
            raise ValueError(f"unknown task id(s): {', '.join(unknown)}")
        return [by_id[task_id] for task_id in wanted]
    return tasks_for_split(split)
