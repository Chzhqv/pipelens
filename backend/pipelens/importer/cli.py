"""Command line access to the importer.

    .venv/bin/python -m pipelens.importer.cli <folder-or-git-url> --facts
    .venv/bin/python -m pipelens.importer.cli <folder-or-git-url> --flow [--no-llm] [--snippets]

Prints JSON on stdout and warnings on stderr. Git URLs are cloned into the
data dir (see PIPELENS_DATA_DIR in config.py). `--flow` also writes the import's
project.json there, like an import through the API.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from pipelens.config import Settings
from pipelens.importer.facts import ImportNote
from pipelens.importer.fetch import FetchError
from pipelens.importer.name import ModelUnavailable
from pipelens.importer.pipeline import collect_facts, import_project, new_import_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pipelens.importer.cli", description="Map a Python project.")
    parser.add_argument("source", help="folder path or git URL")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--facts", action="store_true", help="print the FactGraph JSON (default)")
    output.add_argument("--flow", action="store_true", help="print the map flow JSON")
    parser.add_argument("--no-llm", action="store_true", help="--flow: do not call a model")
    parser.add_argument("--snippets", action="store_true", help="--flow: send code snippets to the model")
    parser.add_argument("--include-tests", action="store_true", help="also read tests/ folders")
    args = parser.parse_args(argv)

    try:
        text, warnings = _flow_output(args) if args.flow else _facts_output(args)
    except FetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(text, end="")
    return 0


def _facts_output(args: argparse.Namespace) -> tuple[str, list[ImportNote]]:
    _, graph = collect_facts(args.source, Settings().imports_dir, new_import_id(), args.include_tests)
    return graph.to_json(), graph.warnings


def _flow_output(args: argparse.Namespace) -> tuple[str, list[ImportNote]]:
    result = asyncio.run(
        import_project(
            args.source,
            Settings().imports_dir,
            new_import_id(),
            include_snippets=args.snippets,
            include_tests=args.include_tests,
            llm=_no_llm if args.no_llm else None,
        )
    )
    return result.flow.model_dump_json(indent=2) + "\n", result.warnings


async def _no_llm(messages: list[dict[str, str]], model: str) -> str:
    raise ModelUnavailable("--no-llm was given")


if __name__ == "__main__":
    raise SystemExit(main())
