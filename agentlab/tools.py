"""Bounded deterministic tools used by agents, verifiers and code checks."""
from __future__ import annotations

import ast
import functools
import json
import math
import os
import re
import resource
import shutil
import signal
import statistics
import subprocess
import sys
import tempfile
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .types import ToolError

# ---------------------------------------------------------------- numbers
_CALC_FUNCS = {
    "sqrt": math.sqrt, "abs": abs, "round": round, "min": min, "max": max,
}
_CALC_CONSTS = {"pi": math.pi, "e": math.e}
_MAX_CALC_NODES = 80
_MAX_CALC_VALUE = 1e15


def format_number(value: int | float) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ToolError("value is not a number")
    if isinstance(value, int):
        return str(value)
    if not math.isfinite(value):
        raise ToolError("result is not finite")
    if abs(value) > _MAX_CALC_VALUE:
        raise ToolError("result exceeds magnitude limit")
    if abs(value - round(value)) < 1e-9:
        return str(int(round(value)))
    text = f"{value:.10f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def safe_calc(expression: str) -> str:
    """Evaluate a bounded arithmetic expression without eval()."""
    if not isinstance(expression, str) or not expression.strip():
        raise ToolError("empty arithmetic expression")
    if len(expression) > 300:
        raise ToolError("arithmetic expression is too long")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise ToolError(f"invalid arithmetic syntax: {exc.msg}") from exc
    if sum(1 for _ in ast.walk(tree)) > _MAX_CALC_NODES:
        raise ToolError("arithmetic expression is too complex")

    def _eval(node: ast.AST, depth: int = 0) -> int | float:
        if depth > 25:
            raise ToolError("arithmetic expression is nested too deeply")
        if isinstance(node, ast.Expression):
            return _eval(node.body, depth + 1)
        if isinstance(node, ast.Constant):
            if type(node.value) not in (int, float):
                raise ToolError("only numeric constants are allowed")
            if not math.isfinite(float(node.value)) or abs(float(node.value)) > 1e12:
                raise ToolError("numeric constant is out of range")
            return node.value
        if isinstance(node, ast.Name):
            if node.id in _CALC_CONSTS:
                return _CALC_CONSTS[node.id]
            raise ToolError(f"unknown name: {node.id}")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = _eval(node.operand, depth + 1)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp):
            left = _eval(node.left, depth + 1)
            right = _eval(node.right, depth + 1)
            try:
                if isinstance(node.op, ast.Add):
                    result = left + right
                elif isinstance(node.op, ast.Sub):
                    result = left - right
                elif isinstance(node.op, ast.Mult):
                    result = left * right
                elif isinstance(node.op, ast.Div):
                    if right == 0:
                        raise ToolError("division by zero")
                    result = left / right
                elif isinstance(node.op, ast.FloorDiv):
                    if right == 0:
                        raise ToolError("division by zero")
                    result = left // right
                elif isinstance(node.op, ast.Mod):
                    if right == 0:
                        raise ToolError("division by zero")
                    result = left % right
                elif isinstance(node.op, ast.Pow):
                    if abs(right) > 12 or abs(left) > 1e6:
                        raise ToolError("exponent or base too large")
                    result = left ** right
                else:
                    raise ToolError("operator not allowed")
            except (OverflowError, ValueError, ZeroDivisionError) as exc:
                raise ToolError(f"arithmetic error: {exc}") from exc
            if isinstance(result, complex):
                raise ToolError("complex results are not allowed")
            if not math.isfinite(float(result)) or abs(float(result)) > _MAX_CALC_VALUE:
                raise ToolError("result exceeds magnitude limit")
            return result
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _CALC_FUNCS:
                raise ToolError("function not allowed")
            if node.keywords:
                raise ToolError("keyword arguments are not allowed")
            args = [_eval(arg, depth + 1) for arg in node.args]
            name = node.func.id
            if name in ("min", "max") and not args:
                raise ToolError(f"{name} needs at least one argument")
            if name == "sqrt" and (len(args) != 1 or args[0] < 0):
                raise ToolError("sqrt needs one non-negative argument")
            if name == "round":
                if len(args) not in (1, 2) or (len(args) == 2 and int(args[1]) != args[1]):
                    raise ToolError("round expects (value) or (value, digits)")
                if len(args) == 2 and abs(args[1]) > 10:
                    raise ToolError("round digits are out of range")
            if name in ("abs", "sqrt") and len(args) != 1:
                raise ToolError(f"{name} expects one argument")
            try:
                return _CALC_FUNCS[name](*args)
            except (ValueError, OverflowError, ZeroDivisionError) as exc:
                raise ToolError(f"arithmetic error: {exc}") from exc
        raise ToolError(f"unsupported expression element: {type(node).__name__}")

    try:
        return format_number(_eval(tree))
    except RecursionError as exc:
        raise ToolError("arithmetic expression is nested too deeply") from exc


# ------------------------------------------------------------------- text
def text_stats(text: str) -> str:
    if not isinstance(text, str):
        raise ToolError("text must be a string")
    words = re.findall(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*", text)
    sentences = [part for part in re.split(r"[.!?]+", text) if part.strip()]
    longest = max(words, key=len) if words else ""
    return f"word_count={len(words)}; sentence_count={len(sentences)}; longest_word={longest}"


_OP_ALIASES = {
    "lower": "lower", "lowercase": "lower", "upper": "upper", "uppercase": "upper",
    "reverse_words": "reverse_words", "reverse words": "reverse_words",
    "sort_words": "sort_words", "sort words": "sort_words",
    "slug": "slug", "slugify": "slug", "strip": "strip",
}


def parse_operations(spec: str | list[str]) -> list[str]:
    raw = spec if isinstance(spec, str) else " then ".join(str(x) for x in spec)
    cleaned = raw.strip().rstrip(".").lower()
    if not cleaned:
        raise ToolError("no text operation given")
    pieces = re.split(r"\s*(?:,|;|->|\bthen\b|\band\b)\s*", cleaned)
    ops: list[str] = []
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        key = piece if piece in _OP_ALIASES else piece.replace(" ", "_")
        if key not in _OP_ALIASES:
            raise ToolError(f"unsupported text operation: {piece}")
        ops.append(_OP_ALIASES[key])
    if not ops:
        raise ToolError("no text operation given")
    return ops


def transform_text(text: str, operations: str | list[str]) -> str:
    if not isinstance(text, str):
        raise ToolError("text must be a string")
    result = text
    for op in parse_operations(operations):
        if op == "lower":
            result = result.lower()
        elif op == "upper":
            result = result.upper()
        elif op == "strip":
            result = result.strip()
        elif op == "reverse_words":
            result = " ".join(result.split()[::-1])
        elif op == "sort_words":
            result = " ".join(sorted(result.split(), key=lambda w: (w.lower(), w)))
        elif op == "slug":
            # ASCII-strict slug: non-ASCII letters are separators, matching the slugify recipe.
            result = re.sub(r"[^a-z0-9]+", "-", result.lower()).strip("-")
    return result


# ---------------------------------------------------------------- dataset
_METRIC_ALIASES = {
    "total": "total", "sum": "total",
    "mean": "mean", "avg": "mean", "average": "mean",
    "median": "median",
    "range": "range",
    "max": "max", "maximum": "max",
    "min": "min", "minimum": "min",
    "count": "count",
}
_NUMBER_RE = re.compile(r"-?\d+(?:\.\d+)?")


def parse_metrics(spec: str) -> list[str]:
    cleaned = spec.strip().rstrip(".").lower()
    pieces = re.split(r"\s*(?:,|;|\band\b)\s*", cleaned)
    metrics: list[str] = []
    for piece in pieces:
        piece = piece.strip()
        if not piece:
            continue
        if piece not in _METRIC_ALIASES:
            raise ToolError(f"unsupported dataset metric: {piece}")
        metrics.append(_METRIC_ALIASES[piece])
    if not metrics:
        raise ToolError("no dataset metric given")
    return metrics


def dataset_metrics(values_spec: str, metrics_spec: str) -> str:
    values = [float(x) for x in _NUMBER_RE.findall(str(values_spec))]
    if not values:
        raise ToolError("dataset contains no numeric values")
    metrics = parse_metrics(str(metrics_spec))
    results: dict[str, float] = {}
    total = sum(values)
    for metric in metrics:
        if metric == "total":
            results[metric] = total
        elif metric == "mean":
            results[metric] = total / len(values)
        elif metric == "median":
            results[metric] = float(statistics.median(values))
        elif metric == "range":
            results[metric] = max(values) - min(values)
        elif metric == "max":
            results[metric] = max(values)
        elif metric == "min":
            results[metric] = min(values)
        elif metric == "count":
            results[metric] = len(values)
    return "; ".join(f"{metric}={format_number(results[metric])}" for metric in metrics)


# ------------------------------------------------------------------ logic
def _bool_eval(expression: str, assignments: str) -> bool:
    if not isinstance(expression, str) or not expression.strip():
        raise ToolError("empty boolean expression")
    if len(expression) > 300:
        raise ToolError("boolean expression is too long")
    env: dict[str, bool] = {}
    for name, value in re.findall(
            r"([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(true|false)", assignments or "", flags=re.I):
        env[name.upper()] = value.lower() == "true"
    cleaned_assign = re.sub(
        r"[A-Za-z_][A-Za-z0-9_]*\s*=\s*(?:true|false)|[,;\s]+", "", assignments or "", flags=re.I)
    if cleaned_assign:
        raise ToolError("invalid boolean assignment; use A=true, B=false")
    tokens = re.findall(r"\(|\)|[A-Za-z_][A-Za-z0-9_]*|[^\s]", expression)
    if any(tok not in ("(", ")", "AND", "OR", "NOT") and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", tok)
           for tok in tokens):
        raise ToolError("invalid token in boolean expression")
    pos = 0

    def peek() -> str | None:
        return tokens[pos].upper() if pos < len(tokens) else None

    def take() -> str:
        nonlocal pos
        if pos >= len(tokens):
            raise ToolError("unexpected end of boolean expression")
        tok = tokens[pos]
        pos += 1
        return tok

    def parse_or() -> bool:
        value = parse_and()
        while peek() == "OR":
            take()
            right = parse_and()
            value = value or right
        return value

    def parse_and() -> bool:
        value = parse_not()
        while peek() == "AND":
            take()
            right = parse_not()
            value = value and right
        return value

    def parse_not() -> bool:
        if peek() == "NOT":
            take()
            return not parse_not()
        return parse_atom()

    def parse_atom() -> bool:
        token = take()
        upper = token.upper()
        if token == "(":
            value = parse_or()
            if take() != ")":
                raise ToolError("missing closing parenthesis")
            return value
        if token == ")":
            raise ToolError("unexpected closing parenthesis")
        if upper == "TRUE":
            return True
        if upper == "FALSE":
            return False
        if upper in ("AND", "OR", "NOT"):
            raise ToolError(f"unexpected operator {token}")
        if upper not in env:
            raise ToolError(f"missing truth value for {token}")
        return env[upper]

    result = parse_or()
    if pos != len(tokens):
        raise ToolError(f"unexpected token: {tokens[pos]}")
    return result


def logic_solve(mode: str, spec: str, assignments: str = "") -> str:
    if mode == "boolean":
        return "true" if _bool_eval(spec, assignments) else "false"
    if mode != "sequence":
        raise ToolError(f"unsupported logic mode: {mode}")
    values = [float(x) for x in _NUMBER_RE.findall(spec)]
    if len(values) < 3:
        raise ToolError("sequence needs at least three numbers")
    close = lambda a, b: abs(a - b) < 1e-9
    diffs = [b - a for a, b in zip(values, values[1:])]
    if all(close(d, diffs[0]) for d in diffs):
        return format_number(values[-1] + diffs[-1])
    if all(abs(v) > 1e-12 for v in values):
        ratios = [b / a for a, b in zip(values, values[1:])]
        if all(close(r, ratios[0]) for r in ratios):
            return format_number(values[-1] * ratios[-1])
    second = [b - a for a, b in zip(diffs, diffs[1:])]
    if second and all(close(d, second[0]) for d in second):
        return format_number(values[-1] + diffs[-1] + second[-1])
    raise ToolError("sequence pattern not supported (arithmetic, geometric or quadratic only)")


# --------------------------------------------------------- sandboxed Python
_ALLOWED_IMPORTS = {
    "math", "re", "json", "collections", "string", "itertools", "functools",
    "unicodedata", "datetime", "typing", "statistics", "decimal", "fractions",
    "heapq", "bisect",
}
_BANNED_NAMES = {
    "eval", "exec", "compile", "open", "input", "__import__", "globals", "locals",
    "vars", "getattr", "setattr", "delattr", "breakpoint", "exit", "quit", "help",
    "memoryview", "type", "object", "super", "classmethod", "staticmethod", "property",
    "os", "sys", "subprocess", "socket", "pathlib", "shutil", "tempfile",
}
_PRINT_CAPTURE_LIMIT = 4096
_SAFE_TEST_BUILTINS = (
    "len", "range", "sum", "min", "max", "abs", "sorted", "enumerate", "zip",
    "list", "dict", "set", "tuple", "int", "float", "str", "bool", "any", "all",
    "reversed", "round", "chr", "ord",
)


def validate_python_code(code: str, *, test_expression: bool = False) -> None:
    """Static allowlist check. Process isolation is applied in addition, not instead."""
    if not isinstance(code, str) or not code.strip():
        raise ToolError("empty Python code")
    if len(code) > 20000:
        raise ToolError("Python code is too long")
    try:
        tree = ast.parse(code, mode="eval" if test_expression else "exec")
    except SyntaxError as exc:
        raise ToolError(f"Python syntax error: {exc.msg}") from exc
    if not test_expression:
        if not any(isinstance(node, ast.FunctionDef) for node in tree.body):
            raise ToolError("solution must define at least one function")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if test_expression or top not in _ALLOWED_IMPORTS:
                    raise ToolError(f"import not allowed: {alias.name}")
                if alias.asname and alias.asname.startswith("_"):
                    raise ToolError("private import alias not allowed")
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".")[0]
            if node.level or test_expression or top not in _ALLOWED_IMPORTS:
                raise ToolError(f"import not allowed: {node.module}")
            for alias in node.names:
                if alias.name == "*" or alias.name.startswith("_") or alias.name in _BANNED_NAMES:
                    raise ToolError(f"imported name not allowed: {alias.name}")
        elif isinstance(node, ast.ClassDef):
            raise ToolError("class definitions are not allowed in sandboxed solutions")
        elif isinstance(node, ast.Name):
            if (node.id.startswith("_") and node.id != "_") or node.id in _BANNED_NAMES:
                raise ToolError(f"name not allowed: {node.id}")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_") or node.attr in ("format", "format_map"):
                raise ToolError(f"attribute access not allowed: {node.attr}")


def validate_code_tests(tests: list[str]) -> None:
    if not isinstance(tests, list) or any(not isinstance(t, str) for t in tests):
        raise ToolError("code checks must be a list of expressions")
    for test in tests:
        validate_python_code(test, test_expression=True)


@dataclass
class SandboxResult:
    ok: bool
    passed: int
    total: int
    results: list[bool]
    error: str = ""
    duration_ms: float = 0.0

    @property
    def all_passed(self) -> bool:
        return self.ok and self.passed == self.total

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _limit_resources(cpu_seconds: int) -> None:
    try:
        os.setsid()
    except (AttributeError, OSError):
        pass
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds + 1))
        resource.setrlimit(resource.RLIMIT_AS, (256 * 1024 * 1024,) * 2)
        resource.setrlimit(resource.RLIMIT_FSIZE, (1024 * 1024,) * 2)
        resource.setrlimit(resource.RLIMIT_NOFILE, (16, 16))
    except (ValueError, OSError):
        pass


def extract_python_code(text: str) -> str:
    """Return the first fenced Python block, or the stripped text when no fence is present."""
    raw = (text or "").strip()
    if not raw:
        return ""
    match = re.search(r"```(?:python|py)?[ \t]*\r?\n?(.*?)```", raw, flags=re.I | re.S)
    if match:
        return match.group(1).strip()
    return raw


SANDBOX_ISOLATION_ENV = "AGENTLAB_SANDBOX_ISOLATION"
_SANDBOX_ISOLATION_MODES = ("auto", "strict", "off")
_NAMESPACE_SETUP = (
    "mount --make-rprivate / && mount -o remount,bind,ro / && "
    "mount -t tmpfs -o size=8m,mode=700 tmpfs /tmp && cd /tmp && exec \"$0\" -I -S -"
)


def _requested_isolation() -> str:
    raw = os.environ.get(SANDBOX_ISOLATION_ENV, "auto").strip().lower() or "auto"
    return raw if raw in _SANDBOX_ISOLATION_MODES else "auto"


@functools.lru_cache(maxsize=1)
def _namespace_isolation_available() -> bool:
    """Probe unprivileged user/mount/net/pid namespaces without touching the host."""
    if not sys.platform.startswith("linux"):
        return False
    unshare = shutil.which("unshare")
    shell = shutil.which("sh")
    if not unshare or not shell or not shutil.which("mount"):
        return False
    probe = (
        "mount --make-rprivate / && mount -o remount,bind,ro / && "
        "mount -t tmpfs -o size=1m,mode=700 tmpfs /tmp && test -w /tmp && test ! -w /"
    )
    try:
        proc = subprocess.run(
            [unshare, "--user", "--mount", "--net", "--pid", "--fork", "--map-root-user",
             "--", shell, "-c", probe],
            capture_output=True, text=True, timeout=5.0, env={"PATH": "/usr/bin:/bin"},
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


def sandbox_isolation() -> str:
    """Return 'namespace' when the hardened sandbox is active, otherwise 'process'."""
    if _requested_isolation() == "off":
        return "process"
    return "namespace" if _namespace_isolation_available() else "process"


def _namespace_command() -> list[str]:
    unshare = shutil.which("unshare") or "unshare"
    shell = shutil.which("sh") or "/bin/sh"
    return [unshare, "--user", "--mount", "--net", "--pid", "--fork", "--map-root-user",
            "--", shell, "-c", _NAMESPACE_SETUP, sys.executable]


def _run_harness(harness: str, timeout_s: float, *, isolate: bool) -> subprocess.CompletedProcess[str]:
    """Start the harness with process isolation, optionally inside OS namespaces.

    The harness is passed on stdin in namespace mode because /tmp is replaced by a fresh
    tmpfs inside the mount namespace. A timeout kills the whole process group so that no
    sandbox process survives.
    """
    env = {"PATH": "/usr/bin:/bin", "PYTHONIOENCODING": "utf-8", "PYTHONHASHSEED": "0"}
    preexec = lambda: _limit_resources(max(1, int(math.ceil(timeout_s))))  # noqa: E731

    def communicate(command: list[str], cwd: str | None) -> subprocess.CompletedProcess[str]:
        proc = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=cwd, env=env, text=True, errors="replace", preexec_fn=preexec,
        )
        try:
            stdout, stderr = proc.communicate(input=harness, timeout=timeout_s)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except OSError:
                proc.kill()
            proc.communicate()
            raise
        return subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)

    if isolate:
        return communicate(_namespace_command(), None)
    with tempfile.TemporaryDirectory(prefix="agentlab-sandbox-") as tmp:
        script = Path(tmp) / "harness.py"
        script.write_text(harness, encoding="utf-8")
        return communicate([sys.executable, "-I", "-S", str(script)], tmp)


def run_code_tests(code: str, tests: list[str], timeout_s: float = 3.0) -> SandboxResult:
    """Run validated Python in a fresh, resource-limited subprocess and evaluate checks."""
    started = time.perf_counter()
    try:
        validate_python_code(code)
        validate_code_tests(tests)
    except ToolError as exc:
        return SandboxResult(False, 0, len(tests) if isinstance(tests, list) else 0, [],
                             error=str(exc), duration_ms=(time.perf_counter() - started) * 1000)
    mode = sandbox_isolation()
    if _requested_isolation() == "strict" and mode != "namespace":
        return SandboxResult(False, 0, len(tests), [False] * len(tests),
                             error="namespace sandbox is required but unavailable",
                             duration_ms=(time.perf_counter() - started) * 1000)
    harness = (
        "import builtins, json\n"
        f"_code = json.loads({json.dumps(json.dumps(code))})\n"
        f"_tests = json.loads({json.dumps(json.dumps(tests))})\n"
        f"_print_limit = {_PRINT_CAPTURE_LIMIT}\n"
        "_printed = []\n"
        "_printed_chars = 0\n"
        "def _safe_print(*args, sep=' ', end='\\n', file=None, flush=False):\n"
        "    global _printed_chars\n"
        "    if file is not None:\n"
        "        raise ValueError('print file argument is not allowed')\n"
        "    if sep is None:\n"
        "        sep = ' '\n"
        "    if end is None:\n"
        "        end = '\\n'\n"
        "    if not isinstance(sep, str) or not isinstance(end, str):\n"
        "        raise TypeError('sep and end must be strings')\n"
        "    remaining = _print_limit - _printed_chars\n"
        "    if remaining <= 0:\n"
        "        return None\n"
        "    parts = []\n"
        "    for index, arg in enumerate(args):\n"
        "        if index:\n"
        "            parts.append(sep[:remaining])\n"
        "            remaining -= len(parts[-1])\n"
        "            if remaining <= 0:\n"
        "                break\n"
        "        text = str(arg)\n"
        "        parts.append(text[:remaining])\n"
        "        remaining -= len(parts[-1])\n"
        "        if remaining <= 0:\n"
        "            break\n"
        "    if remaining > 0:\n"
        "        parts.append(end[:remaining])\n"
        "    captured = ''.join(parts)\n"
        "    _printed_chars += len(captured)\n"
        "    _printed.append(captured)\n"
        "    return None\n"
        "_solution_builtins = dict(vars(builtins))\n"
        "_solution_builtins['print'] = _safe_print\n"
        "_ns = {'__builtins__': _solution_builtins}\n"
        "try:\n"
        "    exec(compile(_code, 'solution.py', 'exec'), _ns)\n"
        "except Exception as _exc:\n"
        "    print('__AGENTLAB_ERROR__' + type(_exc).__name__ + ': ' + str(_exc)[:300])\n"
        "    raise SystemExit(0)\n"
        f"_safe = {{n: getattr(builtins, n) for n in {_SAFE_TEST_BUILTINS!r}}}\n"
        "_safe['print'] = _safe_print\n"
        "_globals = {'__builtins__': _safe}\n"
        "_globals.update({k: v for k, v in _ns.items() if k != '__builtins__'})\n"
        "_results = []\n"
        "for _test in _tests:\n"
        "    try:\n"
        "        _results.append(bool(eval(compile(_test, '<check>', 'eval'), _globals)))\n"
        "    except Exception:\n"
        "        _results.append(False)\n"
        "print('__AGENTLAB_RESULT__' + json.dumps(_results))\n"
    )
    try:
        proc = _run_harness(harness, timeout_s, isolate=(mode == "namespace"))
    except subprocess.TimeoutExpired:
        return SandboxResult(False, 0, len(tests), [False] * len(tests),
                             error=f"sandbox timeout after {timeout_s:g}s",
                             duration_ms=(time.perf_counter() - started) * 1000)
    except OSError as exc:
        return SandboxResult(False, 0, len(tests), [False] * len(tests),
                             error=f"sandbox start failed: {exc}",
                             duration_ms=(time.perf_counter() - started) * 1000)
    duration_ms = (time.perf_counter() - started) * 1000
    stdout = proc.stdout or ""
    for line in stdout.splitlines():
        if line.startswith("__AGENTLAB_ERROR__"):
            return SandboxResult(False, 0, len(tests), [False] * len(tests),
                                 error=line[len("__AGENTLAB_ERROR__"):][:400], duration_ms=duration_ms)
    marker = [line for line in stdout.splitlines() if line.startswith("__AGENTLAB_RESULT__")]
    if not marker:
        err = (proc.stderr or "").strip()[:400] or f"no result marker (exit {proc.returncode})"
        return SandboxResult(False, 0, len(tests), [False] * len(tests), error=err,
                             duration_ms=duration_ms)
    try:
        results = json.loads(marker[-1][len("__AGENTLAB_RESULT__"):])
        results = [bool(x) for x in results]
    except (json.JSONDecodeError, TypeError):
        return SandboxResult(False, 0, len(tests), [False] * len(tests),
                             error="invalid sandbox result", duration_ms=duration_ms)
    if len(results) != len(tests):
        return SandboxResult(False, 0, len(tests), [False] * len(tests),
                             error="sandbox result count mismatch", duration_ms=duration_ms)
    passed = sum(1 for item in results if item)
    return SandboxResult(True, passed, len(tests), results, duration_ms=duration_ms)


# ------------------------------------------------------- verified code recipes
_CODE_RECIPES: dict[str, str] = {
    "slugify": '''import re

def slugify(text):
    text = text.lower()
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")
''',
    "is_palindrome": '''def is_palindrome(text):
    chars = [ch.lower() for ch in text if ch.isalnum()]
    return chars == chars[::-1]
''',
    "fibonacci": '''def fibonacci(n):
    if n < 0:
        raise ValueError("n must be non-negative")
    a, b = 0, 1
    for _ in range(n):
        a, b = b, a + b
    return a
''',
    "count_words": '''import re

def count_words(text):
    words = re.findall(r"[a-z0-9]+", text.lower())
    counts = {}
    for word in words:
        counts[word] = counts.get(word, 0) + 1
    return counts
''',
}


def offline_synthesize_code(goal: str) -> str:
    """Return a known, sandbox-verified recipe for a matching requested function."""
    match = re.search(r"\bdef\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(", goal or "")
    if not match:
        raise ToolError("offline code backend needs a named Python function")
    name = match.group(1)
    recipe = _CODE_RECIPES.get(name)
    if recipe is None:
        raise ToolError(f"offline code backend has no verified recipe for function {name}")
    validate_python_code(recipe)
    return recipe
