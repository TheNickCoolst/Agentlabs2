"""Validation and helpers for named project profiles stored in one home."""
from __future__ import annotations

import re

PROFILE_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,49}$")


def validate_profile_name(name: str) -> str:
    """Return a clean profile name or raise ValueError for invalid names."""
    clean = str(name).strip()
    if not PROFILE_NAME_PATTERN.fullmatch(clean):
        raise ValueError(
            "profile name must start with a letter or digit and use only "
            "letters, digits, '_', '-' or '.' (max 50 characters)")
    return clean
