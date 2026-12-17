"""The import step: ask the compiler about a project's TypeScript and JavaScript calls and apply the answers.

Runs after parsing, linking and unique ids, on the same `ParsedProject` (so a target is picked by its function id
and line, and the positions the parser noted are still there). Every file is in the compiler's program; the
options come from the nearest tsconfig of each file as the importer finds it, so a repo with several (a root one
and one in `app/`) gets one run per tsconfig, each answering for the files that tsconfig owns. Any failure is
one warning and the import goes on with what the parser knows.
"""

from __future__ import annotations

import posixpath
from typing import TYPE_CHECKING

from pipelens.importer.facts import ImportNote
from pipelens.importer.languages.base import ParsedProject
from pipelens.importer.languages.typescript.checker import runner
from pipelens.importer.languages.typescript.checker.apply import apply_answers
from pipelens.importer.languages.typescript.manifests import TsManifests

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject


def _config_files(manifests: TsManifests) -> list[str]:
    """Every tsconfig and jsconfig of the project: the compiler may read these as config, nothing else but sources."""
    found = {posixpath.join(folder, c.name) for folder, configs in manifests.build_configs.items() for c in configs}
    found |= {posixpath.join(folder, c.name) for folder, c in manifests.configs.items()}
    return sorted(found)


def _groups(manifests: TsManifests) -> dict[str | None, list[str]]:
    """The project's files by the tsconfig that owns them (None: no tsconfig above the file)."""
    groups: dict[str | None, list[str]] = {}
    for file in sorted(manifests.files):
        config = manifests.config_for(file)
        key = posixpath.join(config.folder, config.name) if config is not None else None
        groups.setdefault(key, []).append(file)
    return groups


def check_types(project: FetchedProject, manifests: TsManifests, out: ParsedProject) -> list[ImportNote]:
    """Add the compiler's answers to `out`. Returns at most one warning."""
    files = sorted(manifests.files)
    configs = _config_files(manifests)
    warnings: list[str] = []
    for tsconfig, owned in sorted(_groups(manifests).items(), key=lambda item: item[0] or ""):
        result = runner.run_checker(
            project.root, files, tsconfig=tsconfig, configs=configs, timeout_s=runner.DEFAULT_TIMEOUT_S,
            request_extra={"analyze": owned},
        )
        apply_answers(out, result)
        if result.warning and result.warning not in warnings:
            warnings.append(result.warning)
        if result.warning and not result.calls:
            break  # no Node, not installed, a crash or a time-out: the next run would say the same
    return [ImportNote(code="types", message=" ".join(warnings))] if warnings else []
