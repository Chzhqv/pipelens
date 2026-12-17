"""Write the JSON Schemas the frontend generates its types from.

    .venv/bin/python -m pipelens.flow.export            # write schema/*.json
    .venv/bin/python -m pipelens.flow.export --check    # exit 1 if out of date
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from pipelens.flow.schema import SCHEMA_VERSION, Flow
from pipelens.flow.validate import FlowError
from pipelens.api.imports import ImportListItem
from pipelens.architecture.graph import ProjectGraph
from pipelens.architecture.models import Architecture
from pipelens.importer.tour import Tour, TourStart
from pipelens.recording.format import LiveEvents, MissedCall, Overlay, RecordedEvent, RecordedStop, RecordedTour, Recording
from pipelens.runner.events import RunEventMessage

REPO_ROOT = Path(__file__).resolve().parents[3]
SCHEMA_DIR = REPO_ROOT / "schema"


def _dump(schema: dict) -> str:
    return json.dumps(_plain_tuples(schema), indent=2, ensure_ascii=False) + "\n"


def _plain_tuples(node: Any) -> Any:
    """Tuples as draft-07 "items: [...]": json-schema-to-typescript does not read "prefixItems".

    Only in the files. The models keep "prefixItems", because OpenAPI does not allow a list in "items".
    """
    if isinstance(node, list):
        return [_plain_tuples(item) for item in node]
    if not isinstance(node, dict):
        return node
    plain = {key: _plain_tuples(value) for key, value in node.items() if key != "prefixItems"}
    if "prefixItems" in node:
        plain = {"items": _plain_tuples(node["prefixItems"]), **plain}
    return plain


def build_schemas() -> dict[str, str]:
    """File name -> file content."""
    flow = Flow.model_json_schema()
    flow["$id"] = f"https://pipelens.local/schema/flow.v{SCHEMA_VERSION}.json"
    flow["title"] = "Flow"

    events = RunEventMessage.model_json_schema()
    events["$id"] = "https://pipelens.local/schema/run-events.json"
    events["title"] = "RunEvent"

    errors = FlowError.model_json_schema()
    errors["$id"] = "https://pipelens.local/schema/flow-error.json"

    # One file for the walkthrough: Tour is the root, TourStart and its tasks ride along in $defs.
    tour = Tour.model_json_schema()
    start = TourStart.model_json_schema()
    tour["$defs"].update(start.pop("$defs", {}))
    tour["$defs"]["TourStart"] = start
    tour["$id"] = "https://pipelens.local/schema/tour.json"
    tour["title"] = "Tour"

    # One file for recorded runs: Recording is the root; the tour and overlay models ride along in $defs.
    recording = Recording.model_json_schema()
    defs = recording.setdefault("$defs", {})
    for model in (RecordedEvent, RecordedTour, RecordedStop, Overlay, MissedCall, LiveEvents):
        schema = model.model_json_schema()
        defs.update(schema.pop("$defs", {}))
        defs[model.__name__] = schema
    recording["$defs"] = dict(sorted(defs.items()))
    recording["$id"] = "https://pipelens.local/schema/recording.json"
    recording["title"] = "Recording"

    architecture = Architecture.model_json_schema()
    architecture["$defs"] = dict(sorted(architecture.get("$defs", {}).items()))
    architecture["$id"] = "https://pipelens.local/schema/architecture.json"
    architecture["title"] = "Architecture"

    graph = ProjectGraph.model_json_schema()
    graph["$defs"] = dict(sorted(graph["$defs"].items()))
    graph["$id"] = "https://pipelens.local/schema/project-graph.json"
    graph["title"] = "ProjectGraph"

    item = ImportListItem.model_json_schema()
    item["$id"] = "https://pipelens.local/schema/import-list-item.json"

    return {
        "architecture.schema.json": _dump(architecture),
        "import-list-item.schema.json": _dump(item),
        "project-graph.schema.json": _dump(graph),
        "flow.schema.json": _dump(flow),
        "run-events.schema.json": _dump(events),
        "flow-error.schema.json": _dump(errors),
        "tour.schema.json": _dump(tour),
        "recording.schema.json": _dump(recording),
    }


def stale_files(directory: Path = SCHEMA_DIR) -> list[str]:
    """Names of schema files that are missing or differ from the models."""
    return [
        name
        for name, content in build_schemas().items()
        if not (directory / name).exists() or (directory / name).read_text() != content
    ]


def write(directory: Path = SCHEMA_DIR) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, content in build_schemas().items():
        path = directory / name
        path.write_text(content)
        paths.append(path)
    return paths


def main(argv: list[str]) -> int:
    if "--check" in argv:
        stale = stale_files()
        if stale:
            print(f"schema out of date: {', '.join(stale)}. Run: .venv/bin/python -m pipelens.flow.export")
            return 1
        print("schema up to date")
        return 0
    for path in write():
        print(f"wrote {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
