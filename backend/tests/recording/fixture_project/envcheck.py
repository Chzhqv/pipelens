"""Writes the names of the environment variables it got to the file named in REC_TEST_OUT."""

import os


def report():
    with open(os.environ["REC_TEST_OUT"], "w") as handle:
        handle.write("\n".join(sorted(os.environ)))


if __name__ == "__main__":
    report()
