"""The Rust recorder, parent side (plan "stage 4", decisions 1, 6, 7, 8, 10, 11).

1. Plan (in the request): the project needs a Cargo.toml with a package (workspaces beyond the root
   package are not recorded), cargo (PIPELENS_CARGO_BIN or on PATH), and one binary to run.
2. Copy (in the background, status "building"): the project goes to
   `<data>/recording-builds/<import id>/src/`, without `target/`, `.git` and `node_modules`, never
   following a symlink out of the project. The user's folder is never written to.
3. Instrument the copy: on the line of each recorded body's `{` a guard (sync fn) or a `Traced`
   future wrapper (async fn) is inserted, so no line moves. The offsets come from a fresh parse
   (recording/offsets.py). A generated std-only path crate `pipelens_trace` (rust_hook/lib.rs) is
   added to the copy's [dependencies].
4. Build: `cargo build [--offline] --target-dir <build>/target --bin <bin> <build_args...>`, no shell,
   own process group, the small child environment, its own time limit, Stop. Output is masked and its
   tail kept. If the instrumented copy does not compile, it is instrumented again with plain guards
   only and built once more; if that fails too, the recording ends as "build_failed".
5. Run the built binary with the user's arguments in the project folder, under the normal runner rules.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import signal
import time
import tomllib
from contextlib import suppress
from pathlib import Path

from pipelens.config import Settings, cargo_bin
from pipelens.importer.facts import FactGraph
from pipelens.recording.format import DEFAULT_BUILD_TIME_S, RustBuild
from pipelens.recording.mask import mask
from pipelens.recording.offsets import RUST_EXTENSIONS, OffsetTable, build_table
from pipelens.recording.runner import BadCommand, PrepareFailed, RecordJob, child_environment

TRACE_TEMPLATE = Path(__file__).resolve().parent / "rust_hook" / "lib.rs"
COPY_SKIP = {"target", ".git", "node_modules"}
GUARD = " let _pipelens_guard = ::pipelens_trace::enter({index});"
ASYNC_OPEN = " ::pipelens_trace::Traced::new({index}, async move {{"
ASYNC_CLOSE = "}).await"
LOG_KEEP = 64_000
LOG_LINES = 30
LOG_CHARS = 6_000
OWN_FLAGS = ("--target-dir", "--manifest-path")
CARGO_MISSING = "cargo was not found. Install Rust (https://rustup.rs) or set PIPELENS_CARGO_BIN."


def builds_dir(settings: Settings) -> Path:
    return settings.data_dir / "recording-builds"


def remove_builds(settings: Settings, import_id: str) -> None:
    """Remove the build copy of an import (call this when the import is removed)."""
    shutil.rmtree(builds_dir(settings) / import_id, ignore_errors=True)


def find_cargo(env: dict[str, str]) -> str:
    program = cargo_bin() or "cargo"
    found = program if "/" in program else shutil.which(program, path=env.get("PATH"))
    if not found or not Path(found).is_file():
        raise BadCommand(CARGO_MISSING)
    return found


def read_manifest(root: Path) -> dict:
    path = root / "Cargo.toml"
    if not path.is_file():
        raise BadCommand("The project folder has no Cargo.toml, so it cannot be built.")
    try:
        manifest = tomllib.loads(path.read_text(encoding="utf-8"))
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as exc:
        raise BadCommand(f"Cargo.toml cannot be read: {exc}.") from None
    if "package" not in manifest:
        raise BadCommand("Cargo.toml is a workspace without a root package. Rust workspaces are not recorded yet.")
    return manifest


def binaries(root: Path, manifest: dict) -> list[str]:
    """The names of the package's programs ([[bin]], src/main.rs, src/bin/*.rs)."""
    names: list[str] = []
    for entry in manifest.get("bin", []) or []:
        if isinstance(entry, dict) and entry.get("name"):
            names.append(str(entry["name"]))
    package = str(manifest["package"].get("name", ""))
    paths = {str(entry.get("path", "")) for entry in manifest.get("bin", []) or [] if isinstance(entry, dict)}
    if (root / "src" / "main.rs").is_file() and "src/main.rs" not in paths and package not in names:
        names.append(package)
    if manifest["package"].get("autobins", True) is not False and (root / "src" / "bin").is_dir():
        for file in sorted((root / "src" / "bin").glob("*.rs")):
            if file.stem not in names and f"src/bin/{file.name}" not in paths:
                names.append(file.stem)
    return names


def choose_bin(names: list[str], asked: str | None) -> str:
    if not names:
        raise BadCommand("The package has no program to run (no src/main.rs and no [[bin]]).")
    if asked:
        if asked not in names:
            raise BadCommand(f"The package has no program called '{asked}'. It has: {', '.join(names)}.")
        return asked
    if len(names) > 1:
        raise BadCommand(f"The package has several programs ({', '.join(names)}). Choose one with 'bin'.")
    return names[0]


def resolve_build_args(args: list[str], root: Path) -> list[str]:
    """One argument per item, no shell. A relative path that exists in the project folder becomes absolute."""
    resolved = []
    for arg in args:
        if arg.split("=", 1)[0] in OWN_FLAGS:
            raise BadCommand(f"'{arg.split('=', 1)[0]}' is set by pipelens and cannot be given.")
        if arg.startswith("-") and "=" not in arg:
            resolved.append(arg)
            continue
        flag, eq, value = arg.partition("=") if arg.startswith("-") else ("", "", arg)
        if value and not Path(value).is_absolute() and (root / value).exists():
            value = str((root / value).resolve())
        resolved.append(f"{flag}{eq}{value}")
    return resolved


def plan(job: RecordJob, body, words: list[str], settings: Settings) -> None:
    """Check everything that can be checked before the build, and set up the job (raises BadCommand)."""
    root = job.root
    manifest = read_manifest(root)
    base = child_environment(["PATH"])
    cargo = find_cargo(base)
    chosen = choose_bin(binaries(root, manifest), body.bin)
    build = RustBuild(
        args=list(body.build_args or []),
        time_limit_s=body.build_time_limit_s or DEFAULT_BUILD_TIME_S,
        allow_network=bool(body.allow_network),
        bin=chosen,
    )
    build_args = resolve_build_args(build.args, root)
    warnings = []
    if job.recording.previews:
        warnings.append("Rust recordings have no value previews.")
    job.warnings.extend(warnings)
    job.recording = job.recording.model_copy(update={"status": "building", "previews": False, "build": build})
    builder = RustBuilder(
        root=root, build_dir=builds_dir(settings) / job.recording.import_id, cargo=cargo, bin=chosen,
        build_args=build_args, offline=not build.allow_network, time_limit_s=build.time_limit_s,
    )
    job.prepare = builder.make_prepare(job.graph, words)


# --------------------------------------------------------------------------- copy and instrument


def copy_project(root: Path, copy: Path) -> list[str]:
    """Copy the project's files (not target/, .git, node_modules). Symlinks are never followed out of the
    project: a link to a file inside it is copied as a file, anything else is left out (and named)."""
    root = root.resolve()
    if copy.exists():
        shutil.rmtree(copy)
    copy.mkdir(parents=True)
    left_out: list[str] = []
    for folder, dirs, files in os.walk(root, followlinks=False):
        here = Path(folder)
        relative = here.relative_to(root)
        keep_dirs = []
        for name in sorted(dirs):
            path = here / name
            if name in COPY_SKIP:
                continue
            if path.is_symlink():
                left_out.append((relative / name).as_posix())
                continue
            (copy / relative / name).mkdir()
            keep_dirs.append(name)
        dirs[:] = keep_dirs
        for name in sorted(files):
            path = here / name
            target = copy / relative / name
            if path.is_symlink():
                real = path.resolve()
                if real.is_file() and real.is_relative_to(root):
                    shutil.copyfile(real, target)
                else:
                    left_out.append((relative / name).as_posix())
                continue
            shutil.copyfile(path, target)
    return left_out


def instrument_copy(copy: Path, table: OffsetTable, wrap_async: bool) -> tuple[list[tuple], list[str]]:
    """Insert the guards into the copy. Returns the function table and warnings."""
    functions: list[tuple] = []
    warnings: list[str] = []
    const = 0
    for file, rows in table.files.items():
        path = copy / file
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != table.sha256[file]:
            warnings.append(f"{file} changed while the recording started; its functions are not recorded.")
            continue
        inserts = []
        for row in rows:
            if row.get("const"):
                const += 1
                continue
            index = len(functions)
            functions.append((row["name"], file, row["line"], row["end_line"], row["id"]))
            if row.get("is_async") and wrap_async:
                inserts.append((row["open"] + 1, ASYNC_OPEN.format(index=index).encode()))
                inserts.append((row["close"], ASYNC_CLOSE.encode()))
            else:
                inserts.append((row["open"] + 1, GUARD.format(index=index).encode()))
        for offset, text in sorted(inserts, key=lambda item: item[0], reverse=True):
            data = data[:offset] + text + data[offset:]
        path.write_bytes(data)
    if const:
        warnings.append(f"{const} const fn {'is' if const == 1 else 'are'} not recorded.")
    return functions, warnings


def write_trace_crate(crate: Path, functions: list[tuple]) -> None:
    entries = "".join(
        f"    ({json.dumps(name)}, {json.dumps(file)}, {line}, {end}, {json.dumps(fid)}),\n"
        for name, file, line, end, fid in functions
    )
    (crate / "src").mkdir(parents=True, exist_ok=True)
    (crate / "Cargo.toml").write_text(
        '[package]\nname = "pipelens_trace"\nversion = "0.0.0"\nedition = "2021"\npublish = false\n'
    )
    (crate / "src" / "lib.rs").write_text(TRACE_TEMPLATE.read_text().replace("__TABLE__", entries))


def add_dependency(manifest: Path, crate: Path) -> None:
    """pipelens_trace in the copy's [dependencies] (the table may be written in several ways)."""
    text = manifest.read_text(encoding="utf-8")
    line = f"pipelens_trace = {{ path = {json.dumps(crate.as_posix())} }}\n"
    match = re.search(r"^\[dependencies\][ \t]*(#.*)?\n", text, re.M)
    if match:
        text = text[: match.end()] + line + text[match.end():]
    else:
        text = text.rstrip("\n") + "\n\n[dependencies]\n" + line
    manifest.write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------- build


class RustBuilder:
    def __init__(self, *, root: Path, build_dir: Path, cargo: str, bin: str, build_args: list[str], offline: bool,
                 time_limit_s: int):
        self.root = root.resolve()
        self.build_dir = build_dir
        self.copy = build_dir / "src"
        self.crate = build_dir / "pipelens_trace"
        self.target = build_dir / "target"
        self.cargo = cargo
        self.bin = bin
        self.build_args = build_args
        self.offline = offline
        self.time_limit_s = time_limit_s

    def command(self) -> list[str]:
        command = [self.cargo, "build", "--color", "never", "--target-dir", str(self.target),
                   "--manifest-path", str(self.copy / "Cargo.toml"), "--bin", self.bin]
        if self.offline:
            command.insert(2, "--offline")
        return [*command, *self.build_args]

    def binary(self) -> Path:
        return self.target / "debug" / self.bin

    def prepare_copy(self, graph: FactGraph | None, wrap_async: bool) -> list[str]:
        """Copy and instrument (runs in a thread)."""
        table = build_table(self.root, RUST_EXTENSIONS, graph)
        warnings = list(table.warnings)
        left_out = copy_project(self.root, self.copy)
        if left_out:
            warnings.append(f"Not copied for the build (links out of the project): {', '.join(left_out[:5])}.")
        functions, more = instrument_copy(self.copy, table, wrap_async)
        warnings += more
        write_trace_crate(self.crate, functions)
        add_dependency(self.copy / "Cargo.toml", self.crate)
        return warnings

    def make_prepare(self, graph: FactGraph | None, words: list[str]):
        async def prepare(job: RecordJob) -> None:
            secrets_ = [value for name, value in child_environment(job.recording.env_names).items()
                        if name in job.recording.env_names]
            started = time.monotonic()
            log = ""
            for wrap_async in (True, False):
                try:
                    warnings = await asyncio.to_thread(self.prepare_copy, graph, wrap_async)
                except OSError as exc:
                    raise PrepareFailed(self._failed(job, started, f"The project could not be copied for the build "
                                                                   f"({exc.strerror or exc}).", "", secrets_))
                ended, code, output = await self.run_cargo(job)
                log = self.clean_log(output, secrets_)
                if ended == "stopped":
                    who = "because the server shut down" if job.stop_reason == "shutdown" else "by you"
                    raise PrepareFailed(self._failed(job, started, f"Stopped {who} during the build.", log, secrets_,
                                                     status="stopped"))
                if ended == "timeout":
                    raise PrepareFailed(self._failed(
                        job, started, f"The build took longer than the limit of {self.time_limit_s} s.", log, secrets_))
                if ended == "missing":
                    raise PrepareFailed(self._failed(job, started, CARGO_MISSING, log, secrets_, status="failed"))
                if code == 0 and self.binary().is_file():
                    job.warnings.extend(warnings)
                    if not wrap_async:
                        job.warnings.append("The instrumented build did not compile; recorded again with simple "
                                            "guards (async calls that interleave may nest wrongly).")
                    break
                if not wrap_async:
                    seconds = (time.monotonic() - started)
                    raise PrepareFailed(self._failed(
                        job, started, f"The build failed after {seconds:.1f} s; see the build log.", log, secrets_))
            job.argv = [str(self.binary()), *words]
            build = job.recording.build.model_copy(update={"duration_ms": int((time.monotonic() - started) * 1000)})
            job.recording = job.recording.model_copy(update={"build": build, "build_log_tail": log or None})

        return prepare

    def _failed(self, job: RecordJob, started: float, note: str, log: str, secrets_: list[str],
                status: str = "build_failed") -> dict:
        build = job.recording.build.model_copy(update={"duration_ms": int((time.monotonic() - started) * 1000)})
        return {"status": status, "note": mask(note, secrets_), "build_log_tail": log or None, "build": build,
                "duration_ms": 0, "exit_code": None}

    async def run_cargo(self, job: RecordJob) -> tuple[str, int | None, bytes]:
        """cargo build in its own process group, the child's small environment, the build time limit, Stop."""
        env = child_environment(job.recording.env_names)
        cargo_dir = str(Path(self.cargo).parent)
        env["PATH"] = os.pathsep.join(p for p in (cargo_dir, env.get("PATH", "")) if p)
        env["CARGO_TERM_COLOR"] = "never"
        try:
            process = await asyncio.create_subprocess_exec(
                *self.command(), cwd=self.copy, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT, start_new_session=True, env=env,
            )
        except OSError:
            return "missing", None, b""
        output = bytearray()

        async def read() -> None:
            while chunk := await process.stdout.read(65536):
                output.extend(chunk)
                if len(output) > LOG_KEEP:
                    del output[: len(output) - LOG_KEEP]

        reader = asyncio.create_task(read())
        waiter = asyncio.create_task(process.wait())
        stopper = asyncio.create_task(job.stop.wait())
        ended = "finished"
        try:
            done, _ = await asyncio.wait({waiter, stopper}, timeout=self.time_limit_s,
                                         return_when=asyncio.FIRST_COMPLETED)
            if waiter not in done:
                ended = "stopped" if stopper in done else "timeout"
        finally:
            with suppress(ProcessLookupError, PermissionError):
                os.killpg(process.pid, signal.SIGKILL)
            stopper.cancel()
            with suppress(TimeoutError, asyncio.CancelledError):
                async with asyncio.timeout(2):
                    await waiter
                    await reader
            reader.cancel()
        return ended, process.returncode, bytes(output)

    def clean_log(self, output: bytes, secrets_: list[str]) -> str:
        """The tail of cargo's output: masked, and with no path of this machine in it."""
        text = output.decode(errors="replace")
        for path, name in ((self.copy, "<build copy>"), (self.build_dir, "<build>"), (self.root, "<project>"),
                           (Path.home(), "~")):
            text = re.sub(re.escape(str(path)) + r"(?=[/\\\s)'\":]|$)", name, text, flags=re.M)
        lines = text.rstrip().splitlines()[-LOG_LINES:]
        return mask("\n".join(lines)[-LOG_CHARS:], secrets_)
