"""One server per data dir may clean up after the previous one.

A second server started by mistake runs its startup code before it finds the
port taken. Without this lock it would mark the first server's runs as failed.
"""

from __future__ import annotations

import fcntl
from pathlib import Path
from typing import IO


class ServerLock:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._file: IO | None = None

    def acquire(self) -> bool:
        """True if no other running server holds the lock. The OS frees it if we crash."""
        file = open(self.path, "a")
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            file.close()
            return False
        self._file = file
        return True

    def release(self) -> None:
        if self._file is not None:
            self._file.close()
            self._file = None
