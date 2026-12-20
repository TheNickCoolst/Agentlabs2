"""Bounded deterministic tools used by agents, verifiers and code checks."""
from __future__ import annotations

import ast
import errno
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


# ------------------------------------------------------- units, dates, percent
_UNIT_TABLE: dict[str, tuple[str, float]] = {
    "mm": ("length", 0.001), "cm": ("length", 0.01), "m": ("length", 1.0),
    "km": ("length", 1000.0),
    "mg": ("mass", 1e-6), "g": ("mass", 1e-3), "kg": ("mass", 1.0),
    "s": ("time", 1.0), "min": ("time", 60.0), "h": ("time", 3600.0),
    "ml": ("volume", 0.001), "l": ("volume", 1.0),
}


def convert_units(value: Any, from_unit: str, to_unit: str) -> str:
    """Convert a value between linear units of the same physical dimension."""
    source = str(from_unit).strip().lower()
    target = str(to_unit).strip().lower()
    if source not in _UNIT_TABLE:
        raise ToolError(f"unknown source unit: {from_unit}")
    if target not in _UNIT_TABLE:
        raise ToolError(f"unknown target unit: {to_unit}")
    src_dim, src_factor = _UNIT_TABLE[source]
    dst_dim, dst_factor = _UNIT_TABLE[target]
    if src_dim != dst_dim:
        raise ToolError(
            f"dimension mismatch: cannot convert {source} ({src_dim}) to {target} ({dst_dim})")
    try:
        number = float(str(value).strip())
    except ValueError as exc:
        raise ToolError("unit conversion value must be a number") from exc
    if not math.isfinite(number) or abs(number) > 1e12:
        raise ToolError("unit conversion value is out of range")
    result = number * src_factor / dst_factor
    return f"{format_number(result)} {target}"


def percent_solve(mode: str, values: dict[str, Any]) -> str:
    """Structured percent, discount and simple-interest arithmetic."""
    def num(key: str) -> float:
        try:
            value = float(str(values[key]).strip())
        except (KeyError, ValueError) as exc:
            raise ToolError(f"missing or invalid percent input: {key}") from exc
        if not math.isfinite(value) or abs(value) > 1e12:
            raise ToolError(f"percent input out of range: {key}")
        return value

    if mode == "of":
        result = num("percent") * num("value") / 100.0
    elif mode == "discount":
        percent = num("percent")
        if not 0.0 <= percent <= 100.0:
            raise ToolError("discount percent must be between 0 and 100")
        result = num("price") * (1.0 - percent / 100.0)
    elif mode == "simple_interest":
        years = num("years")
        if years < 0:
            raise ToolError("years must not be negative")
        result = num("principal") * num("rate") * years / 100.0
    else:
        raise ToolError(f"unsupported percent mode: {mode}")
    return format_number(result)


def date_solve(mode: str, values: dict[str, Any]) -> str:
    """ISO date difference, day shift and weekday calculation (1900..2100)."""
    from datetime import date, timedelta

    def parse(key: str) -> date:
        raw = str(values.get(key, "")).strip()
        try:
            parsed = date.fromisoformat(raw)
        except ValueError as exc:
            raise ToolError(f"invalid ISO date for {key}: {raw!r}") from exc
        if not 1900 <= parsed.year <= 2100:
            raise ToolError("date year must be between 1900 and 2100")
        return parsed

    if mode == "difference":
        return format_number((parse("end") - parse("start")).days)
    if mode == "add_days":
        try:
            days = int(str(values.get("days", "")).strip())
        except ValueError as exc:
            raise ToolError("add_days needs an integer day count") from exc
        if abs(days) > 100000:
            raise ToolError("day offset is out of range")
        result = parse("start") + timedelta(days=days)
        if not 1900 <= result.year <= 2100:
            raise ToolError("resulting date is out of range")
        return result.isoformat()
    if mode == "weekday":
        return parse("date").strftime("%A")
    raise ToolError(f"unsupported date mode: {mode}")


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


# ------------------------------------------------------------ seccomp filter
_SECCOMP_RET_KILL_PROCESS = 0x80000000
_SECCOMP_RET_ERRNO = 0x00050000
_SECCOMP_RET_ALLOW = 0x7FFF0000
_SECCOMP_PR_SET_NO_NEW_PRIVS = 38
_SECCOMP_PR_GET_SECCOMP = 21
_SECCOMP_PR_SET_SECCOMP = 22
_SECCOMP_MODE_FILTER = 2
_SECCOMP_ARCH = {"x86_64": 0xC000003E, "aarch64": 0xC00000B7}
_SECCOMP_SYSCALLS: dict[str, dict[str, int]] = {
    "x86_64": {
        "socket": 41, "connect": 42, "accept": 43, "accept4": 288, "bind": 49, "listen": 50,
        "socketpair": 53, "sendto": 44, "recvfrom": 45, "sendmsg": 46, "recvmsg": 47,
        "sendmmsg": 307, "recvmmsg": 299, "shutdown": 48, "getsockname": 51, "getpeername": 52,
        "setsockopt": 54, "getsockopt": 55, "execve": 59, "execveat": 322, "fork": 57, "vfork": 58,
        "clone": 56, "clone3": 435, "ptrace": 101, "process_vm_readv": 310,
        "process_vm_writev": 311, "kcmp": 312, "unshare": 272, "setns": 308, "mount": 165,
        "umount2": 166, "pivot_root": 155, "chroot": 161, "mknod": 133, "mknodat": 259,
        "open_tree": 428, "move_mount": 429, "fsopen": 430, "fsconfig": 431, "fsmount": 432,
        "fspick": 433, "mount_setattr": 442, "reboot": 169, "kexec_load": 246,
        "kexec_file_load": 320, "init_module": 175, "finit_module": 313, "delete_module": 176,
        "acct": 163, "swapon": 167, "swapoff": 168, "settimeofday": 164, "clock_settime": 227,
        "sethostname": 170, "setdomainname": 171, "syslog": 103, "bpf": 321,
        "perf_event_open": 298, "userfaultfd": 323, "keyctl": 250, "add_key": 248,
        "request_key": 249, "io_uring_setup": 425, "io_uring_enter": 426, "io_uring_register": 427,
        "open_by_handle_at": 304, "name_to_handle_at": 303, "lookup_dcookie": 212, "quotactl": 179,
        "seccomp": 317, "unlink": 87, "unlinkat": 263, "rename": 82, "renameat": 264,
        "renameat2": 316, "mkdir": 83, "mkdirat": 258, "rmdir": 84, "link": 86, "linkat": 265,
        "symlink": 88, "symlinkat": 266, "truncate": 76, "ftruncate": 77, "chmod": 90,
        "fchmod": 91, "fchmodat": 268, "chown": 92, "fchown": 93, "lchown": 94, "fchownat": 260,
        "utimensat": 280, "utime": 132, "utimes": 235, "futimesat": 261, "setxattr": 188,
        "lsetxattr": 189, "fsetxattr": 190, "removexattr": 197, "lremovexattr": 198,
        "fremovexattr": 199, "fchmodat2": 452, "memfd_create": 319, "creat": 85, "kill": 62,
        "tkill": 200,
        "tgkill": 234, "pidfd_open": 434, "pidfd_getfd": 438, "pidfd_send_signal": 424,
        "shmget": 29, "shmat": 30, "shmctl": 31, "shmdt": 67, "msgget": 68, "msgsnd": 69,
        "msgrcv": 70, "msgctl": 71, "semget": 64, "semop": 65, "semctl": 66, "semtimedop": 220,
        "fanotify_init": 300, "inotify_init": 253, "inotify_init1": 294, "openat2": 437, "open": 2,
        "openat": 257,
    },
    "aarch64": {
        "socket": 198, "connect": 203, "accept": 202, "accept4": 242, "bind": 200, "listen": 201,
        "socketpair": 199, "sendto": 206, "recvfrom": 207, "sendmsg": 211, "recvmsg": 212,
        "sendmmsg": 269, "recvmmsg": 243, "shutdown": 210, "getsockname": 204, "getpeername": 205,
        "setsockopt": 208, "getsockopt": 209, "execve": 221, "execveat": 281, "clone": 220,
        "clone3": 435, "ptrace": 117, "process_vm_readv": 270, "process_vm_writev": 271,
        "kcmp": 272, "unshare": 97, "setns": 268, "mount": 40, "umount2": 39, "pivot_root": 41,
        "chroot": 51, "mknodat": 33, "open_tree": 428, "move_mount": 429, "fsopen": 430,
        "fsconfig": 431, "fsmount": 432, "fspick": 433, "mount_setattr": 442, "reboot": 142,
        "kexec_load": 104, "kexec_file_load": 294, "init_module": 105, "finit_module": 273,
        "delete_module": 106, "acct": 89, "swapon": 224, "swapoff": 225, "settimeofday": 170,
        "clock_settime": 112, "sethostname": 161, "setdomainname": 162, "syslog": 116, "bpf": 280,
        "perf_event_open": 241, "userfaultfd": 282, "keyctl": 219, "add_key": 217,
        "request_key": 218, "io_uring_setup": 425, "io_uring_enter": 426, "io_uring_register": 427,
        "open_by_handle_at": 265, "name_to_handle_at": 264, "lookup_dcookie": 18, "quotactl": 60,
        "seccomp": 277, "unlinkat": 35, "renameat": 38, "renameat2": 276, "mkdirat": 34,
        "linkat": 37, "symlinkat": 36, "fchmod": 52, "fchmodat": 53, "fchown": 55, "fchownat": 54,
        "utimensat": 88, "setxattr": 5, "lsetxattr": 6, "fsetxattr": 7, "removexattr": 14,
        "lremovexattr": 15, "fremovexattr": 16, "fchmodat2": 452, "memfd_create": 279,
        "kill": 129, "tkill": 130, "tgkill": 131,
        "pidfd_open": 434, "pidfd_getfd": 438, "pidfd_send_signal": 424, "shmget": 194,
        "shmat": 196, "shmctl": 195, "shmdt": 197, "msgget": 186, "msgsnd": 189, "msgrcv": 188,
        "msgctl": 187, "semget": 190, "semop": 193, "semctl": 191, "semtimedop": 192,
        "fanotify_init": 262, "inotify_init1": 26, "openat2": 437, "openat": 56,
    },
}
_SECCOMP_DENY = (
    "socket", "connect", "accept", "accept4", "bind", "listen", "socketpair", "sendto",
    "recvfrom", "sendmsg", "recvmsg", "sendmmsg", "recvmmsg", "shutdown", "getsockname",
    "getpeername", "setsockopt", "getsockopt", "execve", "execveat", "fork", "vfork",
    "clone", "clone3", "ptrace", "process_vm_readv", "process_vm_writev", "kcmp", "unshare",
    "setns", "mount", "umount2", "pivot_root", "chroot", "mknod", "mknodat", "open_tree",
    "move_mount", "fsopen", "fsconfig", "fsmount", "fspick", "mount_setattr", "reboot",
    "kexec_load", "kexec_file_load", "init_module", "finit_module", "delete_module", "acct",
    "swapon", "swapoff", "settimeofday", "clock_settime", "sethostname", "setdomainname",
    "syslog", "bpf", "perf_event_open", "userfaultfd", "keyctl", "add_key", "request_key",
    "io_uring_setup", "io_uring_enter", "io_uring_register", "open_by_handle_at",
    "name_to_handle_at", "lookup_dcookie", "quotactl", "seccomp", "unlink", "unlinkat",
    "rename", "renameat", "renameat2", "mkdir", "mkdirat", "rmdir", "link", "linkat",
    "symlink", "symlinkat", "truncate", "ftruncate", "chmod", "fchmod", "fchmodat", "chown",
    "fchown", "lchown", "fchownat", "utimensat", "utime", "utimes", "futimesat", "setxattr",
    "lsetxattr", "fsetxattr", "removexattr", "lremovexattr", "fremovexattr", "fchmodat2",
    "memfd_create", "creat", "kill", "tkill",
    "tgkill", "pidfd_open", "pidfd_getfd", "pidfd_send_signal", "shmget", "shmat", "shmctl",
    "shmdt", "msgget", "msgsnd", "msgrcv", "msgctl", "semget", "semop", "semctl",
    "semtimedop", "fanotify_init", "inotify_init", "inotify_init1", "openat2",
)
_SECCOMP_READONLY_OPEN = (("open", 1), ("openat", 2))
_SECCOMP_WRITE_FLAGS = 0x643  # O_WRONLY | O_RDWR | O_CREAT | O_TRUNC | O_APPEND


def _seccomp_program(machine: str) -> list[tuple[int, int, int, int]] | None:
    """Build a seccomp-BPF program for the given Linux architecture.

    Every denied syscall returns EPERM. File opens with write flags (open/openat) and
    metadata changes return EPERM; read-only opens stay allowed so Python can import
    allowlisted modules. Unknown architectures and the x32 ABI are killed.
    """
    table = _SECCOMP_SYSCALLS.get(machine)
    arch = _SECCOMP_ARCH.get(machine)
    if table is None or arch is None:
        return None
    deny = _SECCOMP_RET_ERRNO | errno.EPERM
    insns: list[tuple[int, int, int, int]] = [
        (0x20, 0, 0, 4),  # LD W ABS offsetof(seccomp_data, arch)
        (0x15, 1, 0, arch),  # JEQ expected arch -> skip kill
        (0x06, 0, 0, _SECCOMP_RET_KILL_PROCESS),
        (0x20, 0, 0, 0),  # LD W ABS offsetof(seccomp_data, nr)
    ]
    if machine == "x86_64":
        insns.extend([
            (0x35, 0, 1, 0x40000000),  # JGE x32 ABI bit -> kill
            (0x06, 0, 0, _SECCOMP_RET_KILL_PROCESS),
        ])
    for name in _SECCOMP_DENY:
        number = table.get(name)
        if number is not None:
            insns.extend([(0x15, 0, 1, number), (0x06, 0, 0, deny)])
    for name, arg_index in _SECCOMP_READONLY_OPEN:
        number = table.get(name)
        if number is None:
            continue
        insns.extend([
            (0x15, 0, 3, number),  # JEQ open -> inspect flags, else skip block
            (0x20, 0, 0, 16 + 8 * arg_index),  # LD low 32 bits of flags argument
            (0x45, 0, 1, _SECCOMP_WRITE_FLAGS),  # JSET write flags -> deny, else allow
            (0x06, 0, 0, deny),
        ])
    insns.append((0x06, 0, 0, _SECCOMP_RET_ALLOW))
    return insns


@functools.lru_cache(maxsize=1)
def _seccomp_prelude() -> str | None:
    """Return Python bootstrap code that installs the seccomp-BPF filter via prctl."""
    try:
        machine = os.uname().machine
    except AttributeError:
        return None
    insns = _seccomp_program(machine)
    if insns is None:
        return None
    return (
        "import ctypes\n"
        "class _SeccompFilter(ctypes.Structure):\n"
        "    _fields_ = [('code', ctypes.c_uint16), ('jt', ctypes.c_uint8), "
        "('jf', ctypes.c_uint8), ('k', ctypes.c_uint32)]\n"
        "class _SeccompProg(ctypes.Structure):\n"
        "    _fields_ = [('len', ctypes.c_uint16), "
        "('filter', ctypes.POINTER(_SeccompFilter))]\n"
        f"_seccomp_filters = {insns!r}\n"
        "_seccomp_arr = (_SeccompFilter * len(_seccomp_filters))"
        "(*(_SeccompFilter(*f) for f in _seccomp_filters))\n"
        "_seccomp_prog = _SeccompProg(len(_seccomp_filters), _seccomp_arr)\n"
        "_seccomp_libc = ctypes.CDLL(None, use_errno=True)\n"
        "_seccomp_libc.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, "
        "ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong]\n"
        "_seccomp_libc.prctl.restype = ctypes.c_int\n"
        f"if _seccomp_libc.prctl({_SECCOMP_PR_SET_NO_NEW_PRIVS}, 1, 0, 0, 0) != 0:\n"
        "    raise RuntimeError('seccomp: no_new_privs failed')\n"
        f"if _seccomp_libc.prctl({_SECCOMP_PR_SET_SECCOMP}, {_SECCOMP_MODE_FILTER}, "
        "ctypes.addressof(_seccomp_prog), 0, 0) != 0:\n"
        "    raise RuntimeError('seccomp: filter install failed')\n"
        f"if _seccomp_libc.prctl({_SECCOMP_PR_GET_SECCOMP}, 0, 0, 0, 0) != 2:\n"
        "    raise RuntimeError('seccomp: filter not active')\n"
    )


@functools.lru_cache(maxsize=1)
def _seccomp_available() -> bool:
    """Probe seccomp-BPF installation in a short-lived child without touching the parent."""
    if not sys.platform.startswith("linux"):
        return False
    prelude = _seccomp_prelude()
    if prelude is None:
        return False
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-S", "-c", prelude],
            capture_output=True, text=True, timeout=5.0, env={"PATH": "/usr/bin:/bin"},
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return proc.returncode == 0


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
    """Return 'namespace' when namespaces and seccomp are active, otherwise 'process'."""
    if _requested_isolation() == "off":
        return "process"
    if _namespace_isolation_available() and _seccomp_available():
        return "namespace"
    return "process"


def _namespace_command() -> list[str]:
    unshare = shutil.which("unshare") or "unshare"
    shell = shutil.which("sh") or "/bin/sh"
    return [unshare, "--user", "--mount", "--net", "--pid", "--fork", "--map-root-user",
            "--", shell, "-c", _NAMESPACE_SETUP, sys.executable]


def _run_harness(harness: str, timeout_s: float, *, isolate: bool,
                 seccomp: bool = True) -> subprocess.CompletedProcess[str]:
    """Start the harness with process isolation, optionally inside OS namespaces.

    The harness is passed on stdin in namespace mode because /tmp is replaced by a fresh
    tmpfs inside the mount namespace. In namespace mode a seccomp-BPF filter is installed
    before the harness runs (set seccomp=False only for layered tests). A timeout kills the
    whole process group so that no sandbox process survives.
    """
    env = {"PATH": "/usr/bin:/bin", "PYTHONIOENCODING": "utf-8", "PYTHONHASHSEED": "0"}
    preexec = lambda: _limit_resources(max(1, int(math.ceil(timeout_s))))  # noqa: E731
    payload = harness
    if isolate and seccomp:
        prelude = _seccomp_prelude()
        if prelude is None:
            raise OSError("seccomp filter is not supported on this architecture")
        payload = prelude + "\n" + harness

    def communicate(command: list[str], cwd: str | None) -> subprocess.CompletedProcess[str]:
        proc = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=cwd, env=env, text=True, errors="replace", preexec_fn=preexec,
        )
        try:
            stdout, stderr = proc.communicate(input=payload, timeout=timeout_s)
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
