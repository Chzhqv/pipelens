"""Moved to `pipelens.importer.languages.python.detect`. Kept so old imports work."""

from pipelens.importer.languages.base import ClientPattern, Match
from pipelens.importer.languages.python.detect import (
    CLIENT_PATTERNS,
    FUNCTION_PATTERNS,
    HTTP_METHODS,
    MAX_PROMPT_CHARS,
    MAX_VALUE_CHARS,
    PROMPT_KEYS,
    SECRET_WORDS,
    literal_kwargs,
    match_call,
)

__all__ = [
    "CLIENT_PATTERNS",
    "FUNCTION_PATTERNS",
    "HTTP_METHODS",
    "MAX_PROMPT_CHARS",
    "MAX_VALUE_CHARS",
    "PROMPT_KEYS",
    "SECRET_WORDS",
    "ClientPattern",
    "Match",
    "literal_kwargs",
    "match_call",
]
