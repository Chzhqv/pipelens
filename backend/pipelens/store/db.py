"""SQLite access with the standard `sqlite3` module. No ORM.

One `Store` per app. It shares one connection, guarded by a lock, because
FastAPI runs plain `def` routes in worker threads.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS flows (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    mode        TEXT NOT NULL,
    data        TEXT NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS runs (
    id          TEXT PRIMARY KEY,
    flow_id     TEXT NOT NULL,
    status      TEXT NOT NULL,
    flow        TEXT NOT NULL,   -- snapshot: later edits do not change a past run
    inputs      TEXT NOT NULL,
    started_at  REAL NOT NULL,
    finished_at REAL
);
CREATE TABLE IF NOT EXISTS architecture_edits (
    project     TEXT PRIMARY KEY,   -- the project's source, normalised (see architecture/edits.py)
    edits       TEXT NOT NULL,
    updated_at  REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS run_events (
    run_id      TEXT NOT NULL,
    seq         INTEGER NOT NULL,
    data        TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
"""


def init_schema(conn: sqlite3.Connection) -> None:
    """Create missing tables. Safe to call every time."""
    conn.executescript(SCHEMA)


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self._conn: sqlite3.Connection | None = None

    def _connect(self) -> sqlite3.Connection:
        """Open the database on first use."""
        if self._conn is None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self._conn = sqlite3.connect(self.path, check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            init_schema(self._conn)
        return self._conn

    @contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        """Lock, run one transaction, commit (or roll back on error)."""
        with self._lock:
            conn = self._connect()
            with conn:
                yield conn

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    # ----------------------------------------------------------------- flows

    def list_flows(self) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute("SELECT id, name, mode, updated_at FROM flows ORDER BY updated_at DESC").fetchall()
        return [dict(row) for row in rows]

    def get_flow(self, flow_id: str) -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute("SELECT data FROM flows WHERE id = ?", (flow_id,)).fetchone()
        return json.loads(row["data"]) if row else None

    def create_flow(self, flow: dict[str, Any]) -> bool:
        """Save a new flow. False if the id is already taken."""
        with self._db() as db:
            cursor = db.execute(
                "INSERT OR IGNORE INTO flows (id, name, mode, data, updated_at) VALUES (?, ?, ?, ?, ?)",
                (flow["id"], flow["name"], flow["meta"]["mode"], json.dumps(flow), time.time()),
            )
        return cursor.rowcount == 1

    def update_flow(self, flow: dict[str, Any]) -> bool:
        """Replace a saved flow. False if there is no flow with that id."""
        with self._db() as db:
            cursor = db.execute(
                "UPDATE flows SET name = ?, mode = ?, data = ?, updated_at = ? WHERE id = ?",
                (flow["name"], flow["meta"]["mode"], json.dumps(flow), time.time(), flow["id"]),
            )
        return cursor.rowcount == 1

    def delete_flow(self, flow_id: str) -> bool:
        with self._db() as db:
            cursor = db.execute("DELETE FROM flows WHERE id = ?", (flow_id,))
        return cursor.rowcount == 1

    # ----------------------------------------------------------------- architecture edits

    def get_architecture_edits(self, project: str) -> list[dict[str, Any]]:
        """The stored edits of a project, in the order they are applied (empty if there are none)."""
        with self._db() as db:
            row = db.execute("SELECT edits FROM architecture_edits WHERE project = ?", (project,)).fetchone()
        return json.loads(row["edits"]) if row else []

    def set_architecture_edits(self, project: str, edits: list[dict[str, Any]]) -> None:
        """Replace the edits of a project. An empty list removes them."""
        with self._db() as db:
            if not edits:
                db.execute("DELETE FROM architecture_edits WHERE project = ?", (project,))
                return
            db.execute(
                "INSERT INTO architecture_edits (project, edits, updated_at) VALUES (?, ?, ?)"
                " ON CONFLICT(project) DO UPDATE SET edits = excluded.edits, updated_at = excluded.updated_at",
                (project, json.dumps(edits), time.time()),
            )

    # ----------------------------------------------------------------- runs

    def create_run(self, run_id: str, flow: dict[str, Any], inputs: dict[str, Any]) -> None:
        with self._db() as db:
            db.execute(
                "INSERT INTO runs (id, flow_id, status, flow, inputs, started_at) VALUES (?, ?, 'running', ?, ?, ?)",
                (run_id, flow["id"], json.dumps(flow), json.dumps(inputs), time.time()),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        """The run without its events and snapshot."""
        with self._db() as db:
            row = db.execute(
                "SELECT id, flow_id, status, started_at, finished_at FROM runs WHERE id = ?", (run_id,)
            ).fetchone()
        return dict(row) if row else None

    def get_run_snapshot(self, run_id: str) -> dict[str, Any] | None:
        with self._db() as db:
            row = db.execute("SELECT flow FROM runs WHERE id = ?", (run_id,)).fetchone()
        return json.loads(row["flow"]) if row else None

    def add_event(self, event: dict[str, Any]) -> None:
        with self._db() as db:
            _insert_event(db, event)

    def finish_run(self, event: dict[str, Any]) -> None:
        """Save the `run_finished` event and the run's final status together."""
        with self._db() as db:
            _insert_event(db, event)
            db.execute(
                "UPDATE runs SET status = ?, finished_at = ? WHERE id = ?",
                (event["status"], event["ts"], event["run_id"]),
            )

    def get_events(self, run_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        with self._db() as db:
            rows = db.execute(
                "SELECT data FROM run_events WHERE run_id = ? AND seq > ? ORDER BY seq", (run_id, after_seq)
            ).fetchall()
        return [json.loads(row["data"]) for row in rows]

    def fail_stale_runs(self) -> int:
        """Runs still 'running' at startup died with the old server. Close them as failed."""
        with self._db() as db:
            rows = db.execute(
                "SELECT r.id, COALESCE(MAX(e.seq), 0) AS last_seq FROM runs r "
                "LEFT JOIN run_events e ON e.run_id = r.id WHERE r.status = 'running' GROUP BY r.id"
            ).fetchall()
        for row in rows:
            self.finish_run(
                {
                    "run_id": row["id"],
                    "seq": row["last_seq"] + 1,
                    "ts": time.time(),
                    "type": "run_finished",
                    "status": "failed",
                    "outputs": {},
                    "error": {"kind": "internal", "message": "server restarted", "detail": None},
                    "cost_usd": 0,
                }
            )
        return len(rows)


def _insert_event(db: sqlite3.Connection, event: dict[str, Any]) -> None:
    db.execute(
        "INSERT INTO run_events (run_id, seq, data) VALUES (?, ?, ?)",
        (event["run_id"], event["seq"], json.dumps(event)),
    )
