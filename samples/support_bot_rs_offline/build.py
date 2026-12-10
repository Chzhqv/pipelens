"""Build (and run) samples/support_bot_rs against the std-only stand-in crates of this folder.

No crate comes from crates.io or the cargo cache, nothing is sent anywhere, and the sample folder is
not written to: the project is copied to a build folder first (Cargo.lock and target/ live there).

    cd samples/support_bot_rs
    python3 ../support_bot_rs_offline/build.py --run -- Where is my order 1234?

Options:
    --project DIR     the Cargo project (default: the current folder)
    --build-dir DIR   where the copy and target/ go (default: <temp>/pipelens_rs_offline/<project name>)
    --no-copy         build --project where it is (for a copy someone else already made)
    --run -- ARGS     run the built binary with ARGS after the build

The sample reads ANTHROPIC_API_KEY with `?`, so the run gets that variable set to "none"; the
stand-ins never look at it.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
CRATES = HERE / "crates"
STANDINS = ["tokio", "async-openai", "reqwest", "serde_json"]
SKIP = {"target", ".git", "node_modules"}


def copy_project(project: Path, build_dir: Path) -> Path:
    copy = build_dir / "src_copy"
    if copy.exists():
        shutil.rmtree(copy)
    shutil.copytree(project, copy, ignore=lambda folder, names: [n for n in names if n in SKIP or n == "Cargo.lock"])
    return copy


def cargo_config_args() -> list[str]:
    args = []
    for name in STANDINS:
        args += ["--config", f'patch.crates-io.{name}.path="{(CRATES / name).as_posix()}"']
    return args


def build(project: Path, target_dir: Path) -> float:
    command = ["cargo", "build", "--offline", "--quiet", *cargo_config_args(), "--target-dir", str(target_dir)]
    started = time.perf_counter()
    subprocess.run(command, cwd=project, check=True)
    return time.perf_counter() - started


def binary_of(project: Path, target_dir: Path) -> Path:
    text = (project / "Cargo.toml").read_text()
    name = None
    in_bin = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            in_bin = stripped == "[[bin]]"
        elif in_bin and stripped.startswith("name") and name is None:
            name = stripped.split("=", 1)[1].strip().strip('"')
    if name is None:
        for line in text.splitlines():
            if line.strip().startswith("name"):
                name = line.split("=", 1)[1].strip().strip('"')
                break
    return target_dir / "debug" / name


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--project", default=".")
    parser.add_argument("--build-dir")
    parser.add_argument("--no-copy", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("args", nargs="*")
    options = parser.parse_args()
    project = Path(options.project).resolve()
    build_dir = Path(options.build_dir or Path(tempfile.gettempdir()) / "pipelens_rs_offline" / project.name).resolve()
    build_dir.mkdir(parents=True, exist_ok=True)
    source = project if options.no_copy else copy_project(project, build_dir)
    target_dir = build_dir / "target"
    seconds = build(source, target_dir)
    print(f"built in {seconds:.1f} s: {binary_of(source, target_dir)}", file=sys.stderr)
    if options.run:
        env = {k: os.environ[k] for k in ("PATH", "HOME", "LANG", "PIPELENS_TRACE_OUT") if k in os.environ}
        env["ANTHROPIC_API_KEY"] = "none"
        return subprocess.run([str(binary_of(source, target_dir)), *options.args], cwd=project, env=env).returncode
    return 0


if __name__ == "__main__":
    sys.exit(main())
