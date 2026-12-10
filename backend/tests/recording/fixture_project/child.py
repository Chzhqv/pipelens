"""Run by spawner.py."""

from work import step


def child_work():
    return step(10)


if __name__ == "__main__":
    child_work()
