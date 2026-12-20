"""New free-text evaluation tasks with deterministic rubric grading (R-01)."""
from __future__ import annotations

from typing import Any

from .corpus import BenchmarkTask, tasks_for_split


def _rubric_task(task_id: str, goal: str, checks: list[dict[str, Any]]) -> BenchmarkTask:
    return BenchmarkTask(
        id=task_id, category="freetext", split="online", goal=goal, grading="rubric",
        rubric=tuple(checks),
    )


def _exact(pattern: str, *, ignore_case: bool = True) -> list[dict[str, Any]]:
    return [{"name": "exact_answer", "type": "fullmatch", "pattern": pattern,
             "ignore_case": ignore_case}]


FREETEXT_TASKS: list[BenchmarkTask] = [
    _rubric_task(
        "FT-1",
        "What is the capital of France? Answer with exactly one word.",
        _exact(r"paris[.!]?"),
    ),
    _rubric_task(
        "FT-2",
        "A box has 12 red balls and 8 blue balls. How many balls are in the box in total? "
        "Answer with only the number.",
        _exact(r"20[.!]?"),
    ),
    _rubric_task(
        "FT-3",
        "Which planet is closest to the Sun? Answer with exactly one word.",
        _exact(r"mercury[.!]?"),
    ),
    _rubric_task(
        "FT-4",
        "Write the sentence 'Agents work together.' in uppercase letters. "
        "Return only the uppercase sentence.",
        _exact(r"AGENTS WORK TOGETHER\.?", ignore_case=False),
    ),
    _rubric_task(
        "FT-5",
        "How many times does the letter 'a' appear in the word 'banana'? "
        "Answer with only the number.",
        _exact(r"3[.!]?"),
    ),
    _rubric_task(
        "FT-6",
        "Classify the sentiment of this sentence as positive or negative: "
        "'The service was fast and friendly.' Answer with exactly one word.",
        _exact(r"positive[.!]?"),
    ),
    _rubric_task(
        "FT-7",
        "All cats are animals. Some animals are black. Does it follow that some cats are black? "
        "Answer only yes or no.",
        _exact(r"no[.!]?"),
    ),
    _rubric_task(
        "FT-8",
        "A train travels at 60 kilometers per hour for 2 hours. How far does it travel? "
        "Answer with only the number.",
        _exact(r"120[.!]?"),
    ),
    _rubric_task(
        "FT-9",
        "Translate 'Good morning' into German. Answer with only the translation.",
        _exact(r"guten\s+morgen[.!]?"),
    ),
    _rubric_task(
        "FT-10",
        "Summarize this text in at most 8 words: 'A small team of agents plans each task, "
        "checks every answer, and learns from mistakes.' Return only the summary without "
        "quotation marks.",
        [
            {"name": "length_1_to_8_words", "type": "word_count", "min": 1, "max": 8},
            {"name": "mentions_agents", "type": "contains", "pattern": r"\b(agents?|team)\b"},
            {"name": "mentions_planning", "type": "contains",
             "pattern": r"\bplans?\b|\bplanning\b"},
            {"name": "mentions_checking", "type": "contains",
             "pattern": r"\bchecks?\b|\bverif(?:y|ies|ication)\b"},
            {"name": "mentions_learning", "type": "contains",
             "pattern": r"\blearns?\b|\blearning\b|\bmistakes?\b"},
        ],
    ),
]


def online_tasks(include_freetext: bool = True) -> list[BenchmarkTask]:
    """Return the held-out corpus test split plus the new free-text tasks."""
    tasks = tasks_for_split("test")
    if include_freetext:
        tasks = tasks + list(FREETEXT_TASKS)
    return tasks
