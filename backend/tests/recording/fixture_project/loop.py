"""Repeats, deep recursion and many calls, for the limit tests."""

import sys

from work import step, tick


def loop(times):
    for _ in range(times):
        tick()
    step(0)


def deep(n):
    if n:
        deep(n - 1)


def many(times):
    for number in range(times):
        step(number)  # every call has the same subtree, but tick() in between keeps them apart
        tick()


if __name__ == "__main__":
    what, count = sys.argv[1], int(sys.argv[2])
    {"loop": loop, "deep": deep, "many": many}[what](count)
