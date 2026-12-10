"""Starts a child Python and waits for it: both must be recorded."""

import subprocess
import sys

from work import step


def parent():
    step(1)
    subprocess.run([sys.executable, "child.py"], check=True)
    step(2)


if __name__ == "__main__":
    parent()
