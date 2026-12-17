"""Import records in SQLite (the same database file the rest of the app uses)."""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from pipelens.flow.schema import Flow
from pipelens.importer.facts import FactGraph, ProjectFacts

ImportStatus = Literal["pending", "parsing", "naming", "done", "failed"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS imports (
    id               TEXT PRIMARY KEY,
    status           TEXT NOT NULL,
    source           TEXT NOT NULL,
    project_root     TEXT NOT NULL,
    include_snippets INTEGER NOT NULL DEFAULT 0,
    python_path      TEXT,
    warnings         TEXT NOT NULL DEFAULT '[]',
    no_entry_points  INTEGER NOT NULL DEFAULT 0,
    flow             TEXT,
    facts            TEXT,
    error            TEXT,
    created_at       TEXT NOT NULL
)
"""


class ImportRecord(BaseModel):
    id: str
    status: ImportStatus
    source: str
    project_root: str
    include_snippets: bool = False
    python_path: str | None = None
    warnings: list[str] = []
    no_entry_points: bool = False
    flow: Flow | None = None
    error: str | None = None


class ImportRepo:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._run(SCHEMA)
        self._add_missing_columns()

    def _add_missing_columns(self) -> None:
        """Databases from before the whole-project facts lack their column; it stays empty for those imports."""
        columns = {row["name"] for row in self._run("PRAGMA table_info(imports)")}
        if "project_facts" not in columns:
            self._run("ALTER TABLE imports ADD COLUMN project_facts TEXT")

    def create(self, record: ImportRecord) -> None:
        self._run(
            "INSERT INTO imports (id, status, source, project_root, include_snippets, python_path, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            record.id,
            record.status,
            record.source,
            record.project_root,
            int(record.include_snippets),
            record.python_path,
            datetime.now(timezone.utc).isoformat(),
        )

    def set_status(self, import_id: str, status: ImportStatus) -> None:
        self._run("UPDATE imports SET status = ? WHERE id = ?", status, import_id)

    def finish(
        self,
        import_id: str,
        flow: Flow,
        graph: FactGraph,
        warnings: list[str],
        project_facts: ProjectFacts | None = None,
    ) -> None:
        """Store the result. The facts are kept for 'Make runnable'; the whole-project facts for the architecture."""
        self._run(
            "UPDATE imports SET status = 'done', flow = ?, facts = ?, warnings = ?, no_entry_points = ?,"
            " project_facts = ? WHERE id = ?",
            flow.model_dump_json(),
            graph.model_dump_json(),
            json.dumps(warnings),
            int(graph.no_entry_points),
            project_facts.model_dump_json() if project_facts is not None else None,
            import_id,
        )

    def fail(self, import_id: str, error: str) -> None:
        self._run("UPDATE imports SET status = 'failed', error = ? WHERE id = ?", error, import_id)

    def fail_stale(self) -> None:
        """Imports still unfinished at startup died with the old server. Close them as failed."""
        self._run(
            "UPDATE imports SET status = 'failed', error = 'server restarted'"
            " WHERE status IN ('pending', 'parsing', 'naming')"
        )

    def get(self, import_id: str) -> ImportRecord | None:
        rows = self._run("SELECT * FROM imports WHERE id = ?", import_id)
        if not rows:
            return None
        row = dict(rows[0])
        row["warnings"] = json.loads(row["warnings"])
        row["flow"] = json.loads(row["flow"]) if row["flow"] else None
        return ImportRecord.model_validate({k: v for k, v in row.items() if k in ImportRecord.model_fields})

    def get_facts(self, import_id: str) -> FactGraph | None:
        rows = self._run("SELECT facts FROM imports WHERE id = ?", import_id)
        if not rows or rows[0]["facts"] is None:
            return None
        return FactGraph.model_validate_json(rows[0]["facts"])

    def get_project_facts(self, import_id: str) -> ProjectFacts | None:
        """The facts of the whole project, or None for an import made before they were stored."""
        rows = self._run("SELECT project_facts FROM imports WHERE id = ?", import_id)
        if not rows or rows[0]["project_facts"] is None:
            return None
        return ProjectFacts.model_validate_json(rows[0]["project_facts"])

    def _run(self, sql: str, *values: object) -> list[sqlite3.Row]:
        """One statement on its own short-lived connection (safe across threads)."""
        with closing(sqlite3.connect(self.db_path)) as connection:
            connection.row_factory = sqlite3.Row
            with connection:  # commits
                return connection.execute(sql, values).fetchall()
