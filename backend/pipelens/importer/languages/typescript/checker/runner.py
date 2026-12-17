"""Start the checker (Node, TypeScript 6.0.3) on the project's files and read its answer.

The checker never runs project code: it reads only the files listed here. It is started without a shell, in
its own folder, with a small environment, a time limit, a memory limit and (where Node has them) the Node
permission flags: it may read its own folder and the project and nothing else, never write, never start a
process. Any failure gives a result with one `warning` and no calls: the import goes on without the compiler.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from pipelens.config import node_bin

CHECKER_DIR = Path(__file__).resolve().parent
SCRIPT = CHECKER_DIR / "check.cjs"
TYPESCRIPT_VERSION = "6.0.3"
MIN_NODE = (20, 0)
DEFAULT_TIMEOUT_S = 120.0
DEFAULT_MEMORY_MB = 2048
MAX_ANSWER_BYTES = 200_000_000
VERSION_TIMEOUT_S = 10
INSTALL_HINT = "run 'npm ci --ignore-scripts' once in backend/pipelens/importer/languages/typescript/checker"


@dataclass
class CheckerTarget:
    file: str
    qualname: str
    line: int


@dataclass
class CheckedCall:
    """One answer: a call, `new`, getter, setter or handed function at a position, and what it means."""

    file: str
    line: int
    col: int
    kind: str  # "call", "new", "getter", "setter", "value"
    text: str
    caller: str  # qualname of the function around it, "<module>" at the top level
    certain: bool
    targets: list[CheckerTarget]
    outside: bool = False  # declared only in TypeScript's own lib files (Map.get, push): not a project function
    why: str = ""  # only with the measuring option: why there is no project target


@dataclass
class CheckerResult:
    calls: list[CheckedCall] = field(default_factory=list)
    stats: dict[str, object] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    warning: str | None = None  # why there is no answer (no Node, not installed, crash, time-out)


def find_node() -> str | None:
    program = node_bin() or "node"
    return program if "/" in program and Path(program).exists() else shutil.which(program)


def small_env() -> dict[str, str]:
    """What the checker sees: a path for the system, nothing of ours (no keys, no NODE_OPTIONS)."""
    return {"PATH": os.defpath, "LANG": "C.UTF-8"}


def node_version(program: str) -> tuple[int, int, int] | None:
    try:
        done = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=VERSION_TIMEOUT_S, env=small_env())
    except (OSError, subprocess.TimeoutExpired):
        return None
    match = re.search(r"v?(\d+)\.(\d+)\.(\d+)", done.stdout)
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


def permission_flag(version: tuple[int, int, int]) -> str | None:
    """Node's own file and process guard: --permission from 22.13 (and 23.5), --experimental-permission before."""
    major, minor = version[:2]
    if major >= 24 or (major == 23 and minor >= 5) or (major == 22 and minor >= 13):
        return "--permission"
    return "--experimental-permission" if major >= 20 else None


def node_command(program: str, version: tuple[int, int, int], root: Path, memory_mb: int) -> list[str]:
    command = [program, f"--max-old-space-size={memory_mb}", "--disable-proto=delete"]
    flag = permission_flag(version)
    if flag:
        command += [flag, f"--allow-fs-read={CHECKER_DIR}", f"--allow-fs-read={root}"]
    return [*command, str(SCRIPT)]


def installed() -> bool:
    package = CHECKER_DIR / "node_modules" / "typescript" / "package.json"
    try:
        return json.loads(package.read_text(encoding="utf-8")).get("version") == TYPESCRIPT_VERSION
    except (OSError, ValueError):
        return False


def _kill(process: subprocess.Popen[bytes]) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except OSError:
        pass


def _execute(command: list[str], request: dict[str, object], timeout_s: float, extra_env: dict[str, str] | None = None) -> tuple[bytes, bytes, int | None]:
    """Run the command with the request on stdin. Returns (stdout, stderr, exit code); the code is None on a time-out."""
    process = subprocess.Popen(
        command, cwd=CHECKER_DIR, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**small_env(), **(extra_env or {})}, start_new_session=True,
    )
    try:
        out, err = process.communicate(json.dumps(request).encode(), timeout=timeout_s)
    except subprocess.TimeoutExpired:
        _kill(process)
        process.communicate()
        return b"", b"", None
    _kill(process)  # nothing of it may outlive the run
    return out, err, process.returncode


def run_checker(
    root: Path,
    files: list[str],
    *,
    tsconfig: str | None = None,
    groups: list[tuple[str | None, list[str] | None]] | None = None,
    configs: list[str] | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    memory_mb: int = DEFAULT_MEMORY_MB,
    request_extra: dict[str, object] | None = None,
    extra_env: dict[str, str] | None = None,
) -> CheckerResult:
    """Ask the compiler about every call in `files` (paths relative to `root`, as the parser knows them).

    `groups`: (tsconfig, the files it owns) pairs, all answered by one Node process; groups with the same compiler
    options share one program. `timeout_s` is for the whole run."""
    program = find_node()
    if program is None:
        return CheckerResult(warning="The TypeScript checker was skipped: Node was not found.")
    version = node_version(program)
    if version is None or version[:2] < MIN_NODE:
        return CheckerResult(warning="The TypeScript checker was skipped: it needs Node 20 or newer.")
    if not installed():
        return CheckerResult(warning=f"The TypeScript checker was skipped: it is not installed ({INSTALL_HINT}).")
    root = root.resolve()
    request = {
        "root": str(root), "files": sorted(files), "configs": sorted(configs or []),
        "groups": [{"tsconfig": name, "analyze": owned} for name, owned in groups or [(tsconfig, None)]],
        "deadline_ms": int(timeout_s * 800), **(request_extra or {}),
    }
    command = node_command(program, version, root, memory_mb)
    try:
        out, err, code = _execute(command, request, timeout_s, extra_env)
    except OSError:
        return CheckerResult(warning="The TypeScript checker was skipped: Node could not be started.")
    if code is None:
        return CheckerResult(warning=f"The TypeScript checker was skipped: it took longer than {int(timeout_s)} seconds.")
    if code != 0 or len(out) > MAX_ANSWER_BYTES:
        memory = b"out of memory" in err or b"heap" in err.lower()
        why = "it ran out of memory" if memory else f"it stopped with an error (exit {code})"
        return CheckerResult(warning=f"The TypeScript checker was skipped: {why}.")
    return parse_answer(out)


def parse_answer(out: bytes) -> CheckerResult:
    try:
        data = json.loads(out)
        calls = [
            CheckedCall(
                file=c["file"], line=c["line"], col=c["col"], kind=c["kind"], text=c["text"], caller=c["caller"],
                certain=c["certain"], targets=[CheckerTarget(t["file"], t["qualname"], t["line"]) for t in c["targets"]],
                outside=c.get("outside", False), why=c.get("why", ""),
            )
            for c in data["calls"]
        ]
        result = CheckerResult(calls=calls, stats=data["stats"], notes=list(data.get("notes", [])))
    except (ValueError, KeyError, TypeError):
        return CheckerResult(warning="The TypeScript checker was skipped: its answer could not be read.")
    if result.stats.get("partial"):
        done, total = result.stats.get("files_done"), result.stats.get("files_total")
        result.warning = f"The TypeScript checker ran out of time: it answered for {done} of {total} files."
    return result
