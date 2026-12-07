"""Run a child process with a time limit, and never leave it behind."""

from __future__ import annotations

import asyncio
import os
import signal
from contextlib import suppress
from dataclasses import dataclass

MAX_STDOUT = 10_000_000
MAX_STDERR = 20_000
CLEANUP_S = 2


@dataclass
class ProcessResult:
    stdout: bytes
    stderr: bytes
    exit_code: int | None
    timed_out: bool
    truncated: bool  # stdout was larger than MAX_STDOUT


async def run_process(command: list[str], stdin: bytes, timeout_s: float, env: dict[str, str]) -> ProcessResult:
    """Run `command` in its own process group, with `env` as its whole environment.

    The whole group is killed when it finishes, times out, or the caller is cancelled.
    """
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        start_new_session=True,  # a new process group
        env=env,
    )
    stdout, stderr = bytearray(), bytearray()
    stderr_reader = asyncio.create_task(_read(process.stderr, stderr, MAX_STDERR))
    timed_out = False
    try:
        async with asyncio.timeout(timeout_s):
            await _write(process.stdin, stdin)
            await _read(process.stdout, stdout, MAX_STDOUT + 1)
    except TimeoutError:
        timed_out = True
    finally:
        _kill_group(process.pid)
        with suppress(TimeoutError):  # something escaped the group and holds a pipe
            async with asyncio.timeout(CLEANUP_S):
                await _read(process.stdout, bytearray(), 0)
                await stderr_reader
                await process.wait()
    return ProcessResult(
        stdout=bytes(stdout[:MAX_STDOUT]),
        stderr=bytes(stderr),
        exit_code=process.returncode,
        timed_out=timed_out,
        truncated=len(stdout) > MAX_STDOUT,
    )


async def _write(pipe: asyncio.StreamWriter, data: bytes) -> None:
    with suppress(BrokenPipeError, ConnectionResetError):  # the process may exit early
        pipe.write(data)
        await pipe.drain()
    pipe.close()


async def _read(pipe: asyncio.StreamReader, into: bytearray, limit: int) -> None:
    """Read to the end, keeping at most `limit` bytes."""
    while chunk := await pipe.read(65536):
        into.extend(chunk[: max(0, limit - len(into))])


def _kill_group(pid: int) -> None:
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(pid, signal.SIGKILL)
