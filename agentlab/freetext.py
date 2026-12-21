"""New free-text evaluation tasks with deterministic rubric grading (R-01)."""
from __future__ import annotations

import re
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
        "FT-11",
        "What is the capital of Japan? Answer with exactly one word.",
        _exact(r"tokyo[.!]?"),
    ),
    _rubric_task(
        "FT-12",
        "What is 7 multiplied by 8? Answer with only the number.",
        _exact(r"56[.!]?"),
    ),
    _rubric_task(
        "FT-13",
        "Write the sentence 'Small steps win.' in uppercase letters. "
        "Return only the uppercase sentence.",
        _exact(r"SMALL STEPS WIN\.?", ignore_case=False),
    ),
    _rubric_task(
        "FT-14",
        "How many times does the letter 's' appear in the word 'mississippi'? "
        "Answer with only the number.",
        _exact(r"4[.!]?"),
    ),
    _rubric_task(
        "FT-15",
        "Which number is the largest: 4, 9 or 7? Answer with only the number.",
        _exact(r"9[.!]?"),
    ),
    _rubric_task(
        "FT-16",
        "What is the opposite of 'hot'? Answer with exactly one word.",
        _exact(r"cold[.!]?"),
    ),
    _rubric_task(
        "FT-17",
        "A car travels at 45 kilometers per hour for 3 hours. How far does it travel? "
        "Answer with only the number.",
        _exact(r"135[.!]?"),
    ),
    _rubric_task(
        "FT-18",
        "Translate 'Thank you' into German. Answer with only the translation.",
        _exact(r"danke(?:\s+(?:sch(?:ö|oe)n))?[.!]?"),
    ),
    _rubric_task(
        "FT-19",
        "How many words are in the sentence 'One two three four five.'? "
        "Answer with only the number.",
        _exact(r"5[.!]?"),
    ),
    _rubric_task(
        "FT-20",
        "Summarize this text in at most 10 words: 'Agents verify answers and turn errors "
        "into reusable lessons.' Return only the summary without quotation marks.",
        [
            {"name": "length_1_to_10_words", "type": "word_count", "min": 1, "max": 10},
            {"name": "mentions_agents", "type": "contains", "pattern": r"\bagents?\b"},
            {"name": "mentions_verification", "type": "contains",
             "pattern": r"\bverify\b|\bchecks?\b"},
            {"name": "mentions_lessons", "type": "contains",
             "pattern": r"\blessons?\b|\berrors?\b"},
        ],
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


def check_freetext_leakage(task: BenchmarkTask) -> dict[str, Any]:
    """Flag rubric checks whose expected answer already appears in the task goal."""
    matches: list[dict[str, str]] = []
    goal = task.goal or ""
    for index, check in enumerate(task.rubric):
        name = str(check.get("name", f"check{index + 1}"))
        kind = str(check.get("type", ""))
        if kind == "fullmatch":
            pattern = str(check.get("pattern", ""))
            if not pattern:
                continue
            try:
                if re.search(pattern, goal, flags=re.I) is not None:
                    matches.append({"check": name, "pattern": pattern})
            except re.error:
                continue
        elif kind == "equals":
            value = str(check.get("value", "")).strip().lower()
            if value and value in goal.lower():
                matches.append({"check": name, "value": value})
    return {"task_id": task.id, "leaked": bool(matches), "matches": matches}


def validate_no_leakage(tasks: list[BenchmarkTask]) -> list[str]:
    """Raise when a rubric task leaks its expected answer into the goal."""
    leaks = []
    for task in tasks:
        report = check_freetext_leakage(task)
        if report["leaked"]:
            checks = ", ".join(str(item["check"]) for item in report["matches"])
            leaks.append(f"{task.id} ({checks})")
    if leaks:
        raise ValueError("freetext leakage in task statement: " + "; ".join(leaks))
    return [task.id for task in tasks]


def leakage_report(tasks: list[BenchmarkTask]) -> dict[str, Any]:
    """Summarize rubric leakage for a task list."""
    flagged = []
    checked = 0
    for task in tasks:
        if task.grading != "rubric":
            continue
        checked += 1
        report = check_freetext_leakage(task)
        if report["leaked"]:
            flagged.append(report)
    return {"checked": checked, "leaked": len(flagged), "tasks": flagged}
