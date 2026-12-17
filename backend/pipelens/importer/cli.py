"""Command line access to the importer.

    .venv/bin/python -m pipelens.importer.cli <folder-or-git-url> --facts
    .venv/bin/python -m pipelens.importer.cli <folder-or-git-url> --flow [--no-llm] [--snippets]
    .venv/bin/python -m pipelens.importer.cli <folder-or-git-url> --architecture
    .venv/bin/python -m pipelens.importer.cli <folder-or-git-url> --stats
    (add --no-types to leave out the TypeScript compiler's answers)

Prints JSON on stdout and warnings on stderr. Git URLs are cloned into the
data dir (see PIPELENS_DATA_DIR in config.py). `--flow` also writes the import's
project.json there, like an import through the API.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys

from pipelens.architecture.build import build_architecture, coverage
from pipelens.config import Settings, type_check_enabled
from pipelens.importer.facts import ImportNote, ProjectFacts
from pipelens.importer.fetch import FetchError
from pipelens.importer.name import ModelUnavailable
from pipelens.importer.pipeline import collect_all, collect_facts, import_project, new_import_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="pipelens.importer.cli", description="Map a project.")
    parser.add_argument("source", help="folder path or git URL")
    output = parser.add_mutually_exclusive_group()
    output.add_argument("--facts", action="store_true", help="print the FactGraph JSON (default)")
    output.add_argument("--flow", action="store_true", help="print the map flow JSON")
    output.add_argument("--architecture", action="store_true", help="print the architecture (parts and links) JSON")
    output.add_argument("--stats", action="store_true", help="print how many functions and calls were parsed, mapped, linked")
    parser.add_argument("--no-llm", action="store_true", help="--flow: do not call a model")
    parser.add_argument("--snippets", action="store_true", help="--flow: send code snippets to the model")
    parser.add_argument("--include-tests", action="store_true", help="also read tests/ folders")
    parser.add_argument("--no-types", action="store_true", help="do not ask the TypeScript compiler about calls (the checker)")
    args = parser.parse_args(argv)

    try:
        text, warnings = _output(args)
    except FetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for warning in warnings:
        print(f"warning: {warning}", file=sys.stderr)
    print(text, end="")
    return 0


def _types(args: argparse.Namespace) -> bool:
    """The checker is on unless --no-types is given or PIPELENS_TYPE_CHECK turns it off."""
    return not args.no_types and type_check_enabled()


def _output(args: argparse.Namespace) -> tuple[str, list[ImportNote]]:
    if args.flow:
        return _flow_output(args)
    if args.architecture or args.stats:
        return _architecture_output(args)
    return _facts_output(args)


def _architecture_output(args: argparse.Namespace) -> tuple[str, list[ImportNote]]:
    _, _, facts = collect_all(
        args.source, Settings().imports_dir, new_import_id(), args.include_tests, types=_types(args)
    )
    if args.architecture:
        return build_architecture(facts).to_json(), facts.warnings
    return json.dumps(project_stats(facts), indent=2) + "\n", facts.warnings


def project_stats(facts: ProjectFacts) -> dict[str, int]:
    """The numbers of `--stats`: functions parsed and on the map, and what became of every call site."""
    covered = coverage(facts)
    return {
        "functions_parsed": covered.functions,
        "functions_on_map": covered.functions_on_map,
        "calls": covered.calls,
        "calls_linked": covered.calls_linked,
        "calls_outside": covered.calls_outside,
        "calls_untraced": covered.calls_untraced,
    }


def _facts_output(args: argparse.Namespace) -> tuple[str, list[ImportNote]]:
    _, graph = collect_facts(
        args.source, Settings().imports_dir, new_import_id(), args.include_tests, types=_types(args)
    )
    return graph.to_json(), graph.warnings


def _flow_output(args: argparse.Namespace) -> tuple[str, list[ImportNote]]:
    result = asyncio.run(
        import_project(
            args.source,
            Settings().imports_dir,
            new_import_id(),
            include_snippets=args.snippets,
            include_tests=args.include_tests,
            types=_types(args),
            llm=_no_llm if args.no_llm else None,
        )
    )
    return result.flow.model_dump_json(indent=2) + "\n", result.warnings


async def _no_llm(messages: list[dict[str, str]], model: str) -> str:
    raise ModelUnavailable("--no-llm was given")


if __name__ == "__main__":
    raise SystemExit(main())
