"""Functions the fixture scripts call."""

import os
import sys
import time


def step(n):
    return n + 1


def tick():
    return step(1)


def nap(seconds):
    time.sleep(seconds)


def write_pid(suffix=""):
    path = os.environ.get("REC_TEST_PIDFILE")
    if path:
        with open(path + suffix, "w") as handle:
            handle.write(str(os.getpid()))


def mark(what):
    """Leave a file behind, so a test can see that this ran."""
    path = os.environ.get("REC_TEST_MARK")
    if path:
        with open(path + "." + what, "w") as handle:
            handle.write(what)


class Loud:
    """repr() and str() of this leave a mark: with previews off they must never run."""

    def __repr__(self):
        mark("repr")
        return "Loud()"

    def __str__(self):
        mark("str")
        return "Loud"


def flush_stdout():
    sys.stdout.flush()
