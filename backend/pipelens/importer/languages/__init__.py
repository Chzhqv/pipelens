"""The language adapters, and lookup by file extension.

To add a language: one new folder (see `base.py` for what to implement) and one
line in `ADAPTERS`. Everything else (file listing, the parse loop, the call graph,
source reading) asks this module, so it needs no change.
"""

from __future__ import annotations

from pipelens.importer.languages.base import LanguageAdapter
from pipelens.importer.languages.python.adapter import PythonAdapter
from pipelens.importer.languages.rust.adapter import RustAdapter
from pipelens.importer.languages.typescript.adapter import TypeScriptAdapter

ADAPTERS: list[LanguageAdapter] = [
    PythonAdapter(),
    TypeScriptAdapter(),
    RustAdapter(),
]


def adapters() -> list[LanguageAdapter]:
    """All adapters, in registry order (the order their facts are linked and their entry points merged)."""
    return list(ADAPTERS)


def adapter_for(file: str) -> LanguageAdapter | None:
    """The adapter that reads this file, by its extension; None if no adapter does."""
    return next((a for a in ADAPTERS if any(file.endswith(ext) for ext in a.extensions)), None)


def language_of(file: str) -> str:
    """'python', 'typescript', 'javascript', ... by extension; '' for a file no adapter reads."""
    adapter = adapter_for(file)
    return adapter.language_of(file) if adapter else ""


def extensions() -> list[str]:
    """Every extension some adapter reads, sorted."""
    return sorted({ext for adapter in ADAPTERS for ext in adapter.extensions})


def files_word() -> str:
    """'Python' while Python is the only language, else 'source'.

    Only for messages whose Python wording existing tests pin; new messages say "source".
    """
    names = [adapter.name for adapter in ADAPTERS]
    return "Python" if names == ["python"] else "source"


__all__ = ["ADAPTERS", "LanguageAdapter", "adapter_for", "adapters", "extensions", "files_word", "language_of"]
