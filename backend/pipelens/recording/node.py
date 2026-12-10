"""The Node recorder, parent side (plan "stage 4", decisions 1, 3, 4, 5, 9).

The user's command is run as typed, without a shell. The first word must be `node` (replaced by the
PIPELENS_NODE_BIN setting when set) or the path of a node program; tsx, ts-node and package
managers are refused. Before the run, `<node> --version` must say 22.15 or newer. The recorder's
two preloads go in through NODE_OPTIONS in the child's environment: `node_hook/record.mjs` (the
load hook that instruments the project's functions at the offsets of a fresh parse) and
`node_hook/resolve.mjs` (what tsx would do: extensionless imports, tsconfig paths, require in ESM).
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
from pathlib import Path

from pipelens.config import node_bin
from pipelens.importer.facts import FactGraph
from pipelens.recording.offsets import NODE_EXTENSIONS, build_table
from pipelens.recording.runner import BadCommand, RecordJob

HOOK_DIR = Path(__file__).resolve().parent / "node_hook"
MIN_VERSION = (22, 15)
STRIP_FLAG_BELOW = (22, 18)  # 22.15 to 22.17 strip types only with --experimental-strip-types
VERSION_TIMEOUT_S = 10
REFUSED = ("tsx", "ts-node", "ts-node-esm", "npx", "npm", "yarn", "pnpm", "bun", "deno")
EXAMPLE = "node src/cli.ts"


class NodeMissing(BadCommand):
    pass


def _program_name(word: str) -> str:
    return Path(word).name.lower().removesuffix(".exe").removesuffix(".cmd")


def check_words(words: list[str]) -> None:
    """Refuse what the recorder cannot start (the message is shown to the user)."""
    name = _program_name(words[0])
    if name in REFUSED:
        raise BadCommand(f"pipelens cannot record through {name}. Start it with node directly, for example: {EXAMPLE}")
    if not re.fullmatch(r"node[0-9.]*", name):
        raise BadCommand(f"A Node recording starts with node, for example: {EXAMPLE}")
    for word in words[1:]:
        if _program_name(word.split("=", 1)[-1]) in ("tsx", "ts-node") or word.startswith(("tsx/", "ts-node/")):
            raise BadCommand(f"pipelens cannot record through {_program_name(word.split('=', 1)[-1]).split('/')[0]}. "
                             f"Start it with node directly, for example: {EXAMPLE}")


def resolve_node(words: list[str], env: dict[str, str]) -> list[str]:
    """`node` -> the PIPELENS_NODE_BIN setting or node on PATH. A path stays as it is."""
    first = words[0]
    if first == "node":
        program = node_bin() or "node"
        found = shutil.which(program, path=env.get("PATH")) if "/" not in program else program
        if not found or not Path(found).exists():
            raise NodeMissing(f"Node was not found ({program}). Install Node 22.15 or newer, or set PIPELENS_NODE_BIN.")
        return [found, *words[1:]]
    if "/" in first and not Path(first).exists():
        raise NodeMissing(f"Node was not found ({first}). Install Node 22.15 or newer, or set PIPELENS_NODE_BIN.")
    found = first if "/" in first else shutil.which(first, path=env.get("PATH"))
    if not found:
        raise NodeMissing(f"Node was not found ({first}). Install Node 22.15 or newer, or set PIPELENS_NODE_BIN.")
    return [found, *words[1:]]


def parse_version(text: str) -> tuple[int, int, int] | None:
    match = re.search(r"v?(\d+)\.(\d+)\.(\d+)", text)
    return tuple(int(x) for x in match.groups()) if match else None  # type: ignore[return-value]


async def node_version(program: str, env: dict[str, str]) -> tuple[int, int, int]:
    """`<node> --version`, with the child's small environment. Raises BadCommand when it is too old."""
    shown = program
    try:
        process = await asyncio.create_subprocess_exec(
            program, "--version", stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, env=env, start_new_session=True,
        )
        out, _ = await asyncio.wait_for(process.communicate(), VERSION_TIMEOUT_S)
    except (OSError, TimeoutError):
        raise NodeMissing(f"Node was not found ({shown}). Install Node 22.15 or newer, or set PIPELENS_NODE_BIN.") from None
    version = parse_version(out.decode(errors="replace"))
    if version is None:
        raise NodeMissing(f"{shown} did not say its version. Install Node 22.15 or newer, or set PIPELENS_NODE_BIN.")
    if version[:2] < MIN_VERSION:
        found = "v" + ".".join(map(str, version))
        raise BadCommand(
            f"Recording needs Node 22.15 or newer; {shown} is {found}. Install a newer Node or set PIPELENS_NODE_BIN."
        )
    return version


def node_options(version: tuple[int, int, int]) -> str:
    """Our preloads, first (so the hook sees each file as it is on disk), paths quoted."""
    parts = [f'--import "{(HOOK_DIR / "record.mjs").as_uri()}"', f'--import "{(HOOK_DIR / "resolve.mjs").as_uri()}"']
    if version[:2] < STRIP_FLAG_BELOW:
        parts.append("--experimental-strip-types")
    return " ".join(parts)


def make_prepare(version: tuple[int, int, int], graph: FactGraph | None):
    """The job's prepare step: a fresh offset table in the events folder, and the hook's variables."""

    async def prepare(job: RecordJob) -> None:
        table = await asyncio.to_thread(build_table, job.root, NODE_EXTENSIONS, graph)
        job.warnings.extend(table.warnings)
        if not table.files:
            job.warnings.append("No TypeScript or JavaScript function of this project could be prepared for recording.")
        path = job.events_dir / "table.json"
        path.write_text(json.dumps(table.as_json()), encoding="utf-8")
        job.extra_env.update(NODE_OPTIONS=node_options(version), PIPELENS_REC_TABLE=str(path))

    return prepare
