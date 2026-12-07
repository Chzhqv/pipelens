"""Where the code of an imported project lives.

The importer may write `imports_dir/<import_id>/project.json`:
    {"root": "<dir to put on sys.path>", "python_path": "<python executable or null>"}
Without that file, the folder `imports_dir/<import_id>` itself is the root.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from pipelens.config import Settings
from pipelens.runner.errors import NodeError


@dataclass
class Project:
    root: Path
    python_path: str | None = None


def find_project(settings: Settings, import_id: str) -> Project:
    folder = settings.imports_dir / import_id
    if import_id in (".", "..") or not folder.is_dir():
        raise NodeError("code", f"Imported project '{import_id}' was not found.")
    info_file = folder / "project.json"
    if not info_file.is_file():
        return Project(root=folder)
    info = json.loads(info_file.read_text())
    project = Project(root=Path(info["root"]), python_path=info.get("python_path"))
    if not project.root.is_dir():
        raise NodeError("code", f"The project folder {project.root} no longer exists.")
    return project
