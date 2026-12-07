"""Shorten output values before they go into events."""

from __future__ import annotations

from typing import Any

MAX_CHARS = 2000
MAX_ITEMS = 100


def preview(value: Any) -> Any:
    """A copy of a JSON value with long strings and long lists cut."""
    if isinstance(value, str):
        return value if len(value) <= MAX_CHARS else value[:MAX_CHARS] + "…"
    if isinstance(value, list):
        items = [preview(v) for v in value[:MAX_ITEMS]]
        return items if len(value) <= MAX_ITEMS else [*items, f"… {len(value) - MAX_ITEMS} more"]
    if isinstance(value, dict):
        return {key: preview(v) for key, v in value.items()}
    return value
