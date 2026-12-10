"""Hide key-like text before it is stored (stderr tails). The child hook has its own copy of these rules."""

from __future__ import annotations

import re

MASKS = [
    (re.compile(r"(?i)\b(?:sk|pk|rk|ghp|gho|ghs|xox[abprs]|AKIA|AIza)[-_A-Za-z0-9]{8,}"), "***"),
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._~+/=-]{6,}"), r"\1***"),
    (
        re.compile(
            r"(?i)((?:api[_-]?key|token|secret|password|passwd|pwd|authorization|auth)['\"]?\s*[:=]\s*['\"]?)"
            r"[^\s'\",}]+"
        ),
        r"\1***",
    ),
    # long opaque runs of letters and digits (hashes, tokens); paths and plain names are left alone
    (re.compile(r"(?<![A-Za-z0-9_+=-])(?=[A-Za-z0-9_+=-]*\d)(?=[A-Za-z0-9_+=-]*[A-Za-z])[A-Za-z0-9_+=-]{32,}"), "***"),
]


def mask(text: str, values: list[str] = ()) -> str:
    """`text` with the given secret values and key-like strings replaced by ***."""
    for value in values:
        if len(value) >= 4:
            text = text.replace(value, "***")
    for pattern, replacement in MASKS:
        text = pattern.sub(replacement, text)
    return text
