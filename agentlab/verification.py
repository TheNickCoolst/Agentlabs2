"""Independent, deterministic verifiers for every subtask kind.

Kinds are registered by name with ``@register_verifier``; ``verify_subtask``
only dispatches through ``VERIFIER_REGISTRY``. A new kind therefore needs a
registered function, not an edit to the dispatch logic.
"""
from __future__ import annotations

import ast
import re
from typing import Any, Callable

from .tools import (
    convert_units, csv_table, dataset_metrics, date_solve, extract_python_code, hash_text,
    logic_solve, percent_solve, regex_solve, run_code_tests, safe_calc, sort_median,
    statistics_metrics, text_stats, transform_text,
)
from .types import Plan, Subtask, ToolError, VerificationResult

VerifierFunction = Callable[
    [Subtask, str, Plan | None, dict[str, dict[str, Any]] | None],
    VerificationResult,
]
VERIFIER_REGISTRY: dict[str, VerifierFunction] = {}


def register_verifier(kind: str) -> Callable[[VerifierFunction], VerifierFunction]:
    """Decorator that registers one verifier function for a subtask kind."""
    clean = str(kind).strip()
    if not clean:
        raise ValueError("verifier kind must not be empty")

    def decorator(func: VerifierFunction) -> VerifierFunction:
        existing = VERIFIER_REGISTRY.get(clean)
        if existing is not None and existing is not func:
            raise ValueError(f"verifier already registered for kind: {clean}")
        VERIFIER_REGISTRY[clean] = func
        return func

    return decorator


def registered_verifiers() -> tuple[str, ...]:
    """Return all registered verifier kind names in deterministic order."""
    return tuple(sorted(VERIFIER_REGISTRY))


def parse_key_values(text: str) -> dict[str, str] | None:
    """Parse 'key=value; key2=value2' into a dict; return None if malformed."""
    parts = [p.strip() for p in re.split(r";", text.strip().rstrip(".")) if p.strip()]
    if not parts:
        return None
    out: dict[str, str] = {}
    for part in parts:
        match = re.match(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)$", part, flags=re.S)
        if not match:
            return None
        key, value = match.group(1).lower(), match.group(2).strip()
        if not value or key in out:
            return None
        out[key] = value
    return out


def values_equal(got: str, expected: str) -> bool:
    got_clean, exp_clean = got.strip(), expected.strip()
    try:
        return abs(float(got_clean) - float(exp_clean)) <= 1e-6
    except ValueError:
        return re.sub(r"\s+", " ", got_clean) == re.sub(r"\s+", " ", exp_clean)


def metrics_equal(got_text: str, expected_text: str) -> tuple[bool, str]:
    got = parse_key_values(got_text)
    expected = parse_key_values(expected_text)
    if got is None or expected is None:
        return got_text.strip() == expected_text.strip(), "malformed key=value result"
    if set(got) != set(expected):
        return False, f"expected keys {sorted(expected)}, got {sorted(got)}"
    for key, exp_value in expected.items():
        if not values_equal(got[key], exp_value):
            return False, f"metric {key}: expected {exp_value!r}, got {got[key]!r}"
    return True, "ok"


_PART_RE = re.compile(
    r"\bpart\s*(\d+)\s*=\s*(.*?)(?=\s*(?:\||\n)\s*part\s*\d+\s*=|$)", flags=re.I | re.S)


def parse_part_answers(answer: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for match in _PART_RE.finditer(answer or ""):
        label = f"part{int(match.group(1))}"
        out[label] = match.group(2).strip().rstrip("|").strip()
    return out


@register_verifier("calculate")
def _verify_calculate(subtask: Subtask, text: str, plan: Plan | None = None,
                      dep_results: dict[str, dict[str, Any]] | None = None
                      ) -> VerificationResult:
    expected = safe_calc(str(subtask.inputs.get("expression", "")))
    try:
        float(text)
    except ValueError:
        return VerificationResult(False, 0.0, f"expected a single number {expected}, got prose")
    if values_equal(text, expected):
        return VerificationResult(True, 1.0, "calculator matched")
    return VerificationResult(False, 0.0, f"expected {expected}, got {text}")


@register_verifier("text_stats")
def _verify_text_stats(subtask: Subtask, text: str, plan: Plan | None = None,
                       dep_results: dict[str, dict[str, Any]] | None = None
                       ) -> VerificationResult:
    expected = text_stats(str(subtask.inputs.get("text", "")))
    ok, msg = metrics_equal(text, expected)
    return VerificationResult(ok, 1.0 if ok else 0.0,
                              "text statistics matched" if ok else msg)


@register_verifier("text_transform")
def _verify_text_transform(subtask: Subtask, text: str, plan: Plan | None = None,
                           dep_results: dict[str, dict[str, Any]] | None = None
                           ) -> VerificationResult:
    expected = transform_text(str(subtask.inputs.get("text", "")),
                              subtask.inputs.get("operations", ""))
    ok = text == expected.strip()
    return VerificationResult(ok, 1.0 if ok else 0.0,
                              "transformation matched" if ok else f"expected {expected!r}")


@register_verifier("dataset")
def _verify_dataset(subtask: Subtask, text: str, plan: Plan | None = None,
                    dep_results: dict[str, dict[str, Any]] | None = None
                    ) -> VerificationResult:
    expected = dataset_metrics(str(subtask.inputs.get("values", "")),
                               str(subtask.inputs.get("metrics", "")))
    ok, msg = metrics_equal(text, expected)
    return VerificationResult(ok, 1.0 if ok else 0.0,
                              "dataset metrics matched" if ok else msg)


@register_verifier("logic")
def _verify_logic(subtask: Subtask, text: str, plan: Plan | None = None,
                  dep_results: dict[str, dict[str, Any]] | None = None
                  ) -> VerificationResult:
    mode = str(subtask.inputs.get("mode", ""))
    expected = logic_solve(mode, str(subtask.inputs.get("spec", "")),
                           str(subtask.inputs.get("assignments", "")))
    got = text.lower() if mode == "boolean" else text
    ok = values_equal(got, expected.lower() if mode == "boolean" else expected)
    return VerificationResult(ok, 1.0 if ok else 0.0,
                              "logic check matched" if ok else f"expected {expected}, got {text}")


@register_verifier("units")
def _verify_units(subtask: Subtask, text: str, plan: Plan | None = None,
                  dep_results: dict[str, dict[str, Any]] | None = None
                  ) -> VerificationResult:
    expected = convert_units(subtask.inputs.get("value"),
                             str(subtask.inputs.get("from_unit", "")),
                             str(subtask.inputs.get("to_unit", "")))
    match = re.fullmatch(r"([-+]?\d+(?:\.\d+)?)\s+([A-Za-z]+)", text)
    if not match:
        return VerificationResult(False, 0.0,
                                  f"expected '<number> <unit>' like {expected!r}, got prose")
    exp_parts = expected.split()
    if match.group(2).lower() != exp_parts[1].lower():
        return VerificationResult(
            False, 0.0,
            f"incorrect unit: expected {exp_parts[1]}, got {match.group(2)}")
    if values_equal(match.group(1), exp_parts[0]):
        return VerificationResult(True, 1.0, "unit conversion matched")
    return VerificationResult(False, 0.0, f"expected {expected}, got {text}")


@register_verifier("percent")
def _verify_percent(subtask: Subtask, text: str, plan: Plan | None = None,
                    dep_results: dict[str, dict[str, Any]] | None = None
                    ) -> VerificationResult:
    expected = percent_solve(str(subtask.inputs.get("mode", "")), subtask.inputs)
    try:
        float(text)
    except ValueError:
        return VerificationResult(False, 0.0, f"expected a single number {expected}, got prose")
    if values_equal(text, expected):
        return VerificationResult(True, 1.0, "percent calculation matched")
    return VerificationResult(False, 0.0, f"expected {expected}, got {text}")


@register_verifier("datetime")
def _verify_datetime(subtask: Subtask, text: str, plan: Plan | None = None,
                     dep_results: dict[str, dict[str, Any]] | None = None
                     ) -> VerificationResult:
    expected = date_solve(str(subtask.inputs.get("mode", "")), subtask.inputs)
    mode = str(subtask.inputs.get("mode", ""))
    got = text.lower() if mode == "weekday" else text
    exp_cmp = expected.lower() if mode == "weekday" else expected
    numeric_mode = mode in ("difference", "tz_offset_difference")
    ok = values_equal(got, exp_cmp) if numeric_mode else got == exp_cmp
    return VerificationResult(ok, 1.0 if ok else 0.0,
                              "date check matched" if ok else f"expected {expected}, got {text}")


@register_verifier("statistics")
def _verify_statistics(subtask: Subtask, text: str, plan: Plan | None = None,
                       dep_results: dict[str, dict[str, Any]] | None = None
                       ) -> VerificationResult:
    expected = statistics_metrics(subtask.inputs.get("values", ""),
                                  str(subtask.inputs.get("metrics", "")))
    ok, msg = metrics_equal(text, expected)
    return VerificationResult(ok, 1.0 if ok else 0.0,
                              "statistics matched" if ok else msg)


@register_verifier("csv")
def _verify_csv(subtask: Subtask, text: str, plan: Plan | None = None,
                dep_results: dict[str, dict[str, Any]] | None = None
                ) -> VerificationResult:
    expected = csv_table(str(subtask.inputs.get("csv", "")),
                         str(subtask.inputs.get("metrics", "")))
    ok, msg = metrics_equal(text, expected)
    return VerificationResult(ok, 1.0 if ok else 0.0,
                              "CSV metrics matched" if ok else msg)


@register_verifier("regex")
def _verify_regex(subtask: Subtask, text: str, plan: Plan | None = None,
                  dep_results: dict[str, dict[str, Any]] | None = None
                  ) -> VerificationResult:
    mode = str(subtask.inputs.get("mode", "count"))
    expected = regex_solve(
        mode, str(subtask.inputs.get("pattern", "")),
        str(subtask.inputs.get("text", "")),
        str(subtask.inputs.get("replacement", "")),
    )
    ok = text == expected.strip()
    return VerificationResult(
        ok, 1.0 if ok else 0.0,
        "regex check matched" if ok else f"expected {expected!r}, got {text!r}",
    )


@register_verifier("hash")
def _verify_hash(subtask: Subtask, text: str, plan: Plan | None = None,
                 dep_results: dict[str, dict[str, Any]] | None = None
                 ) -> VerificationResult:
    expected = hash_text(str(subtask.inputs.get("mode", "")),
                         str(subtask.inputs.get("text", "")))
    got = text.strip().lower()
    ok = got == expected
    return VerificationResult(
        ok, 1.0 if ok else 0.0,
        "hash matched" if ok else f"expected {expected}, got {got}",
    )


@register_verifier("sort")
def _verify_sort(subtask: Subtask, text: str, plan: Plan | None = None,
                 dep_results: dict[str, dict[str, Any]] | None = None
                 ) -> VerificationResult:
    expected = sort_median(subtask.inputs.get("values", ""),
                           str(subtask.inputs.get("metrics", "")))
    ok, msg = metrics_equal(text, expected)
    return VerificationResult(ok, 1.0 if ok else 0.0,
                              "sorted list and median matched" if ok else msg)


@register_verifier("code")
def _verify_code(subtask: Subtask, text: str, plan: Plan | None = None,
                 dep_results: dict[str, dict[str, Any]] | None = None
                 ) -> VerificationResult:
    tests = subtask.inputs.get("tests", [])
    if not isinstance(tests, list):
        return VerificationResult(False, 0.0, "code checks must be a list")
    required_name = str(subtask.inputs.get("function_name", "") or "")
    code = extract_python_code(text)
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return VerificationResult(False, 0.0, f"Python syntax error: {exc.msg}")
    defined = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    if required_name and required_name not in defined:
        return VerificationResult(False, 0.0, f"required function {required_name} is missing")
    result = run_code_tests(code, tests)
    if not result.ok:
        return VerificationResult(False, 0.0, f"code sandbox rejected the solution: {result.error}")
    if result.total == 0:
        return VerificationResult(True, 1.0, "code compiled; no explicit checks were supplied")
    if result.all_passed:
        return VerificationResult(True, 1.0, f"passed {result.passed}/{result.total} code checks")
    failed = [str(i + 1) for i, ok in enumerate(result.results) if not ok]
    return VerificationResult(
        False, round(result.passed / result.total, 4),
        f"passed {result.passed}/{result.total} code checks; failed check numbers "
        f"{', '.join(failed)}",
    )


@register_verifier("synthesize")
def _verify_synthesize(subtask: Subtask, text: str, plan: Plan | None = None,
                       dep_results: dict[str, dict[str, Any]] | None = None
                       ) -> VerificationResult:
    if plan is None:
        return VerificationResult(True, 1.0, "non-empty integration result")
    synth = plan.subtask(subtask.id)
    labels = [plan.subtask(dep).part_label or dep for dep in synth.depends_on]
    if not labels:
        return VerificationResult(True, 1.0, "non-empty integration result")
    parsed = parse_part_answers(text)
    missing = [label for label in labels if not parsed.get(label)]
    result_ok = not missing
    return VerificationResult(result_ok, 1.0 if result_ok else 0.0,
                              "all parts present" if result_ok else f"missing parts: {missing}")


@register_verifier("general")
def _verify_general(subtask: Subtask, text: str, plan: Plan | None = None,
                    dep_results: dict[str, dict[str, Any]] | None = None
                    ) -> VerificationResult:
    return VerificationResult(True, 1.0, "non-empty general answer; no deterministic oracle")


def verify_subtask(subtask: Subtask, answer: str, plan: Plan | None = None,
                   dep_results: dict[str, dict[str, Any]] | None = None) -> VerificationResult:
    """Recompute the expected result independently; never trust the model's own claim."""
    text = (answer or "").strip()
    if not text:
        return VerificationResult(False, 0.0, "empty answer")
    kind = subtask.kind
    verifier = VERIFIER_REGISTRY.get(kind)
    if verifier is None:
        return VerificationResult(False, 0.0, f"no verifier for kind {kind}")
    try:
        return verifier(subtask, text, plan, dep_results)
    except ToolError as exc:
        return VerificationResult(False, 0.0, f"verifier tool rejected the task: {exc}")
