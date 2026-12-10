"""Saved recordings: a row in SQLite for fast lists, and one JSON file per recording.

    data/recordings/<id>.json      the whole Recording, events included
    data/recordings/<id>.events/   the child's raw event files while it runs (removed afterwards)

A row whose file is gone is not listed. Recordings still 'running' at startup died with the old
server and become 'failed'.
"""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from pipelens.recording.format import Recording

SCHEMA = """
CREATE TABLE IF NOT EXISTS recordings (
    id          TEXT PRIMARY KEY,
    import_id   TEXT NOT NULL,
    status      TEXT NOT NULL,
    started_at  TEXT NOT NULL,
    meta        TEXT NOT NULL
)
"""


class RecordingStore:
    def __init__(self, db_path: Path, folder: Path):
        self.db_path = db_path
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        self._run(SCHEMA)
        self._run("CREATE INDEX IF NOT EXISTS recordings_import ON recordings (import_id, started_at)")

    def file_of(self, recording_id: str) -> Path:
        return self.folder / f"{recording_id}.json"

    def events_dir(self, recording_id: str) -> Path:
        return self.folder / f"{recording_id}.events"

    def save(self, recording: Recording) -> None:
        """Write the file, then the row (insert or replace)."""
        self._write_file(recording)
        meta = recording.model_copy(update={"events": []}).model_dump_json()
        self._run(
            "INSERT INTO recordings (id, import_id, status, started_at, meta) VALUES (?, ?, ?, ?, ?)"
            " ON CONFLICT(id) DO UPDATE SET status = excluded.status, meta = excluded.meta",
            recording.id,
            recording.import_id,
            recording.status,
            recording.started_at,
            meta,
        )

    def get(self, import_id: str, recording_id: str, events: bool = False) -> Recording | None:
        rows = self._run("SELECT meta FROM recordings WHERE id = ? AND import_id = ?", recording_id, import_id)
        path = self.file_of(recording_id)
        if not rows or not path.is_file():
            return None
        if events:
            return Recording.model_validate_json(path.read_text(encoding="utf-8"))
        return Recording.model_validate_json(rows[0]["meta"])

    def list(self, import_id: str) -> list[Recording]:
        """Newest first, without events."""
        rows = self._run(
            "SELECT id, meta FROM recordings WHERE import_id = ? ORDER BY started_at DESC, rowid DESC", import_id
        )
        return [Recording.model_validate_json(row["meta"]) for row in rows if self.file_of(row["id"]).is_file()]

    def delete(self, recording_id: str) -> None:
        self._run("DELETE FROM recordings WHERE id = ?", recording_id)
        self.file_of(recording_id).unlink(missing_ok=True)

    def fail_stale(self) -> None:
        """Recordings still running at startup died with the old server."""
        for row in self._run("SELECT id, import_id FROM recordings WHERE status IN ('running', 'building')"):
            recording = self.get(row["import_id"], row["id"], events=True)
            if recording is None:
                self._run("UPDATE recordings SET status = 'failed' WHERE id = ?", row["id"])
                continue
            self.save(recording.model_copy(update={"status": "failed", "note": "The server restarted during this recording."}))
            _remove_tree(self.events_dir(row["id"]))

    def _write_file(self, recording: Recording) -> None:
        """Atomic write. Empty optional fields of events are left out, so with previews off
        no event has a preview field at all."""
        data = recording.model_dump(mode="json")
        for event in data["events"]:
            for key in ("preview", "function", "error"):
                if event[key] is None:
                    del event[key]
        path = self.file_of(recording.id)
        temporary = path.with_suffix(".json.tmp")
        temporary.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temporary, path)

    def _run(self, sql: str, *values: object) -> list[sqlite3.Row]:
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.row_factory = sqlite3.Row
            with connection:
                return connection.execute(sql, values).fetchall()


def _remove_tree(folder: Path) -> None:
    import shutil

    shutil.rmtree(folder, ignore_errors=True)
