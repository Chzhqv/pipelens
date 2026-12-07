"""Command line access to the importer.

    .venv/bin/python -m pipelens.importer.cli <folder-or-git-url> --facts

Prints JSON on stdout and warnings on stderr. Git URLs are cloned into the
data dir (see PIPELENS_DATA_DIR in config.py).
"""

from __future__ import annotations

import argparse
import sys
import uuid

from pipelens.config import Settings
from pipelens.importer.fetch import FetchError
from pipelens.importer.pipeline import collect_facts


def new_import_id() -> str:
    return f"imp_{uuid.uuid4().hex[:12]}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pipelens.importer.cli", description="Map a Python project.")
    parser.add_argument("source", help="folder path or git URL")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--facts", action="store_true", help="print the FactGraph JSON (default)")
    parser.add_argument("--include-tests", action="store_true", help="also read tests/ folders")
    args = parser.parse_args(argv)

    try:
        _, graph = collect_facts(args.source, Settings().imports_dir, new_import_id(), args.include_tests)
    except FetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for warning in graph.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(graph.to_json(), end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
