"""Finding a Node that can record (22.15+), and a node fixture project copy. Node tests skip without one."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from tests.recording.helpers import REPO_ROOT

NODE_PROJECT = Path(__file__).with_name("node_project")
SUPPORT_BOT_TS = REPO_ROOT / "samples" / "support_bot_ts"
SUPPORT_BOT_TS_COMMAND = "node --import ../support_bot_ts_offline/offline.mjs src/cli.ts Where is my order 1234?"


def _version(program: str) -> tuple[int, ...] | None:
    try:
        out = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=10, env={}).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"v(\d+)\.(\d+)\.(\d+)", out)
    return tuple(int(x) for x in match.groups()) if match else None


def find_node() -> tuple[str | None, str]:
    """(path of a Node 22.15+, why not). Looks at PIPELENS_NODE_BIN, then node on PATH."""
    tried = []
    for program in (os.environ.get("PIPELENS_NODE_BIN", "").strip(), shutil.which("node") or ""):
        if not program:
            continue
        version = _version(program)
        tried.append(f"{program}: {'v' + '.'.join(map(str, version)) if version else 'no version'}")
        if version and version[:2] >= (22, 15):
            return program, ""
    return None, "no Node 22.15+ found (set PIPELENS_NODE_BIN); tried " + ("; ".join(tried) or "nothing")


NODE, WHY_NO_NODE = find_node()
needs_node = pytest.mark.skipif(NODE is None, reason=WHY_NO_NODE)


def copy_project(tmp_path: Path) -> Path:
    target = tmp_path / "node_project"
    shutil.copytree(NODE_PROJECT, target)
    return target
