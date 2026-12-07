"""Where the code of an imported project lives (PLAN.md section 4.2, point 8).

The importer writes `imports_dir/<import_id>/project.json`:
    {"root": "<dir to put on sys.path>", "python_path": "<python executable>" or null}
If it is missing or wrong we do not guess: the node fails.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ValidationError

from pipelens.config import Settings
from pipelens.runner.errors import NodeError


class Project(BaseModel):
    root: Path
    python_path: str | None


def find_project(settings: Settings, import_id: str) -> Project:
    info_file = settings.imports_dir / import_id / "project.json"
    problem = NodeError("code", f"Import {import_id} not found or incomplete. Re-import the project.")
    try:
        project = Project.model_validate_json(info_file.read_bytes())
    except (OSError, ValidationError) as exc:
        raise problem from exc
    if not project.root.is_absolute() or not project.root.is_dir():
        raise problem
    return project
