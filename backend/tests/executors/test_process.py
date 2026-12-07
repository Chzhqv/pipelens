"""`run_process` under both event loops: uvicorn uses uvloop, TestClient plain asyncio."""

import asyncio
import sys
import time

import pytest
import uvloop

from pipelens.runner.process import MAX_STDERR, run_process

LOOPS = [asyncio.new_event_loop, uvloop.new_event_loop]


def python(source: str) -> list[str]:
    return [sys.executable, "-c", source]


def run(loop_factory, coroutine):
    with asyncio.Runner(loop_factory=loop_factory) as runner:
        return runner.run(coroutine)


@pytest.mark.parametrize("loop", LOOPS)
def test_input_and_output(loop):
    source = "import sys; data = sys.stdin.read(); print(len(data)); print('e' * 100000, file=sys.stderr)"
    result = run(loop, run_process(python(source), b"x" * 1_000_000, timeout_s=10))
    assert result.stdout.strip() == b"1000000"
    assert len(result.stderr) == MAX_STDERR
    assert result.exit_code is not None and not result.timed_out


@pytest.mark.parametrize("loop", LOOPS)
def test_timeout_even_while_printing(loop):
    source = "import sys\nwhile True: print('x' * 1000); print('y' * 1000, file=sys.stderr)"
    started = time.monotonic()
    result = run(loop, run_process(python(source), b"", timeout_s=0.5))
    assert result.timed_out and time.monotonic() - started < 3


@pytest.mark.parametrize("loop", LOOPS)
def test_cancel(loop):
    async def start_then_cancel():
        task = asyncio.create_task(run_process(python("import time; time.sleep(30)"), b"", timeout_s=60))
        await asyncio.sleep(0.2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    started = time.monotonic()
    run(loop, start_then_cancel())
    assert time.monotonic() - started < 2
