"""Stored prompt templates with safe {placeholder} substitution."""
from __future__ import annotations

import re
from typing import Any

MAX_TEMPLATE_CHARS = 10000
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_TOKEN_RE = re.compile(r"\{\{|\}\}|\{([A-Za-z_][A-Za-z0-9_]*)\}")
_VAR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def validate_template_name(name: Any) -> str:
    text = str(name).strip() if name is not None else ""
    if not _NAME_RE.fullmatch(text):
        raise ValueError(
            "template name must be 1-64 letters, digits, '_', '.' or '-' and start alphanumeric")
    return text


def render_template(template: str, variables: dict[str, Any] | None = None) -> str:
    """Replace {name} placeholders; escaped {{ and }} become literal braces."""
    values = {str(key): str(value) for key, value in (variables or {}).items()}

    def replace(match: re.Match[str]) -> str:
        token = match.group(0)
        if token == "{{":
            return "{"
        if token == "}}":
            return "}"
        key = match.group(1)
        if key not in values:
            raise ValueError(f"missing template variable: {key}")
        return values[key]

    return _TOKEN_RE.sub(replace, template or "")


def parse_variables(pairs: list[str] | None) -> dict[str, str]:
    """Parse repeatable KEY=VALUE CLI arguments."""
    values: dict[str, str] = {}
    for raw in pairs or []:
        if "=" not in raw:
            raise ValueError(f"template variable must be KEY=VALUE: {raw!r}")
        key, value = raw.split("=", 1)
        key = key.strip()
        if not _VAR_RE.fullmatch(key):
            raise ValueError(f"invalid template variable name: {key!r}")
        values[key] = value
    return values
