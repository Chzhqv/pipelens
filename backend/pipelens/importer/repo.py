"""Import records in SQLite (the same database file the rest of the app uses)."""

from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from pipelens.flow.schema import Flow
from pipelens.importer import languages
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

# Holds every column `list` reads. Without it SQLite walks through each stored flow and all facts to reach them.
LIST_INDEX = """
CREATE INDEX IF NOT EXISTS imports_list ON imports (created_at, id, status, source, error, summary)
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


class ImportSummary(BaseModel):
    """What the list of imports says about one finished import, stored small so the list never reads the facts."""

    has_graph: bool = False
    functions: int = 0
    files: int = 0
    languages: list[str] = []


class ImportListRow(BaseModel):
    id: str
    status: ImportStatus
    source: str
    error: str | None
    created_at: str | None
    summary: ImportSummary


def summarise(files: list[str], functions: int) -> ImportSummary:
    """The summary of a project with whole-project facts."""
    found = sorted({languages.language_of(file) for file in files} - {""})
    return ImportSummary(has_graph=True, functions=functions, files=len(files), languages=found)


class ImportRepo:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._run(SCHEMA)
        self._add_missing_columns()
        self._run(LIST_INDEX)

    def _add_missing_columns(self) -> None:
        """Older databases lack these columns. `project_facts` stays empty for old imports; `list` fills `summary`."""
        columns = {row["name"] for row in self._run("PRAGMA table_info(imports)")}
        for name in ("project_facts", "summary"):
            if name not in columns:
                self._run(f"ALTER TABLE imports ADD COLUMN {name} TEXT")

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
        facts = project_facts
        summary = summarise(facts.files, len(facts.functions)) if facts is not None else ImportSummary()
        self._run(
            "UPDATE imports SET status = 'done', flow = ?, facts = ?, warnings = ?, no_entry_points = ?,"
            " project_facts = ?, summary = ? WHERE id = ?",
            flow.model_dump_json(),
            graph.model_dump_json(),
            json.dumps(warnings),
            int(graph.no_entry_points),
            project_facts.model_dump_json() if project_facts is not None else None,
            summary.model_dump_json(),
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

    def list(self) -> list[ImportListRow]:
        """Every import, newest first. Reads only the small columns."""
        self._fill_summaries()
        rows = self._run(
            "SELECT id, status, source, error, created_at, summary FROM imports ORDER BY created_at DESC, rowid DESC"
        )
        return [
            ImportListRow.model_validate({**dict(row), "summary": json.loads(row["summary"] or "{}")}) for row in rows
        ]

    def _fill_summaries(self) -> None:
        """Work out, once, the summary of each import that finished before summaries were stored."""
        for row in self._run("SELECT id FROM imports WHERE status = 'done' AND summary IS NULL"):
            found = self._run(
                "SELECT json_extract(project_facts, '$.files') AS files,"
                " json_array_length(project_facts, '$.functions') AS functions FROM imports WHERE id = ?",
                row["id"],
            )[0]
            known = found["files"] is not None
            summary = summarise(json.loads(found["files"]), found["functions"]) if known else ImportSummary()
            self._run("UPDATE imports SET summary = ? WHERE id = ?", summary.model_dump_json(), row["id"])

    def recording_ids(self) -> dict[str, list[str]]:
        """Import id -> ids of its recordings, for the counts in the list (the table is `recording/store.py`'s)."""
        found: dict[str, list[str]] = defaultdict(list)
        for row in self._run("SELECT import_id, id FROM recordings"):
            found[row["import_id"]].append(row["id"])
        return found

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
