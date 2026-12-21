"""Mask API keys and other credentials before error messages or logs are written."""
from __future__ import annotations

import re

REDACTION_PATTERNS = (
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=\-]{4,}"), r"\1***"),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{4,}\b"), "sk-***"),
    (re.compile(
        r"(?i)((?:api[_\- ]?key|access[_\- ]?token|secret|password)\s*[=:]\s*)"
        r"[^\s,;\"']+"), r"\1***"),
)


SENSITIVE_ENV_NAME_PARTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASSWD", "CREDENTIAL", "AUTH")
URL_USERINFO_PATTERN = re.compile(r"(?i)(https?://)[^/@\s]+@")


def redact_text(text: str | None) -> str | None:
    """Replace common key/token shapes in text with a fixed mask."""
    if text is None:
        return None
    masked = str(text)
    for pattern, replacement in REDACTION_PATTERNS:
        masked = pattern.sub(replacement, masked)
    return masked


def redact_env_value(name: str, value: str | None) -> str:
    """Mask environment values whose variable names look sensitive."""
    text = "" if value is None else str(value)
    upper = str(name).upper()
    if any(part in upper for part in SENSITIVE_ENV_NAME_PARTS):
        return "***" if text else ""
    masked = redact_text(text) or ""
    return URL_USERINFO_PATTERN.sub(r"\1***@", masked)
