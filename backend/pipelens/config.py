"""App settings. One place for paths, so every module (store, importer, token) agrees.

Env vars:
    PIPELENS_DATA_DIR   where the SQLite DB, token and cloned repos live (default: <repo>/data)
    PIPELENS_UI_ORIGINS comma-separated allowed Origin values (default: the Vite dev server)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _origins() -> tuple[str, ...]:
    raw = os.environ.get("PIPELENS_UI_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    return tuple(o.strip() for o in raw.split(",") if o.strip())


@dataclass(frozen=True)
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("PIPELENS_DATA_DIR", REPO_ROOT / "data")))
    ui_origins: tuple[str, ...] = field(default_factory=_origins)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "pipelens.db"

    @property
    def token_path(self) -> Path:
        return self.data_dir / "token"

    @property
    def imports_dir(self) -> Path:
        return self.data_dir / "imports"

    @property
    def collections_dir(self) -> Path:
        return self.data_dir / "collections"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.imports_dir.mkdir(exist_ok=True)
        self.collections_dir.mkdir(exist_ok=True)
