"""Started by sleeper.py: a child Python that sleeps."""

from work import nap, tick, write_pid


def napper_main():
    write_pid(".child")
    tick()
    nap(60)


if __name__ == "__main__":
    napper_main()
