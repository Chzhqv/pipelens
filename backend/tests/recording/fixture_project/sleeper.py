"""Calls two functions, then sleeps far past any test's time limit. With 'spawn' it also starts a napping child."""

import subprocess
import sys

from work import nap, tick, write_pid


def wait_forever(spawn):
    write_pid()
    if spawn:
        subprocess.Popen([sys.executable, "napper.py"])
    tick()
    nap(60)


if __name__ == "__main__":
    wait_forever("spawn" in sys.argv[1:])
