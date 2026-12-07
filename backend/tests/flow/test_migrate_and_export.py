import json

import pytest

from pipelens.flow import export, migrate
from pipelens.flow.migrate import MigrationError, load_flow
from pipelens.runner.events import RunEventMessage
from tests.conftest import load_sample


def test_current_version_passes_through():
    data = load_sample("qa_simple.json")
    assert migrate.migrate(data) == data


def test_newer_version_is_refused():
    data = load_sample("qa_simple.json") | {"schema_version": 2}
    with pytest.raises(MigrationError, match="only knows up to 1"):
        load_flow(data)


def test_missing_version_is_refused():
    data = load_sample("qa_simple.json")
    del data["schema_version"]
    with pytest.raises(MigrationError):
        load_flow(data)


def test_migration_hook_runs_in_order(monkeypatch):
    """Pretend we are at version 1 and a version-0 file arrives."""
    seen = []

    def v0_to_v1(d):
        seen.append(d["schema_version"])
        d["name"] = d.pop("title")
        return d

    monkeypatch.setitem(migrate.MIGRATIONS, 0, v0_to_v1)
    old = load_sample("qa_simple.json")
    old["schema_version"] = 0
    old["title"] = old.pop("name")
    flow = load_flow(old)
    assert seen == [0]
    assert flow.name == "Simple Q&A" and flow.schema_version == 1


def test_schema_files_are_up_to_date():
    stale = export.stale_files()
    assert stale == [], (
        f"schema out of date: {stale}. Run: .venv/bin/python -m pipelens.flow.export "
        "and then (cd frontend && npm run gen:types)"
    )


def test_stale_check_catches_changes(tmp_path):
    export.write(tmp_path)
    assert export.stale_files(tmp_path) == []
    (tmp_path / "flow.schema.json").write_text("{}")
    assert export.stale_files(tmp_path) == ["flow.schema.json"]


def test_flow_schema_has_edge_kind_and_mode():
    schema = json.loads((export.SCHEMA_DIR / "flow.schema.json").read_text())
    defs = schema["$defs"]
    assert defs["Edge"]["properties"]["kind"]["enum"] == ["data", "calls"]
    assert defs["FlowMeta"]["properties"]["mode"]["enum"] == ["pipeline", "map"]
    assert "StepNode" in defs


def test_run_events_parse():
    ev = RunEventMessage.model_validate(
        {"type": "node_failed", "run_id": "r1", "seq": 3, "ts": 1.0, "node_id": "llm1",
         "error": {"kind": "timeout", "message": "took too long"}}
    )
    assert ev.root.type == "node_failed"
    assert ev.root.error.kind == "timeout"
