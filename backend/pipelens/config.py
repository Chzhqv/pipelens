"""App settings. One place for paths, so every module (store, importer, token) agrees.

Env vars (from the environment or the `.env` file at the repo root):
    PIPELENS_DATA_DIR      where the SQLite DB, token and cloned repos live (default: <repo>/data)
    PIPELENS_UI_ORIGINS    comma-separated allowed Origin values (default: the Vite dev server)
    PIPELENS_LLM_PROVIDER  who runs LLM calls: `claude_code` (default, the local `claude -p`
                           with the user's Claude plan login) or `openrouter` (LiteLLM)
    PIPELENS_CLAUDE_BIN    the Claude Code program (default: `claude` on PATH)
    PIPELENS_NODE_BIN      the Node program recorded runs use for a command that starts with `node`
                           (default: `node` on PATH; needs 22.15 or newer)
    PIPELENS_TYPE_CHECK    0 / off turns the TypeScript compiler off for imports (default: on; it needs Node 20+ and a
                           one-time 'npm ci --ignore-scripts' in importer/languages/typescript/checker)
    PIPELENS_CARGO_BIN     the cargo program Rust recordings build with (default: `cargo` on PATH)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]

load_dotenv(REPO_ROOT / ".env")  # never overrides variables that are already set

LLM_PROVIDERS = ("claude_code", "openrouter")


def llm_provider() -> str:
    """The LLM provider for the whole server. Read on every call, so tests can switch it."""
    value = os.environ.get("PIPELENS_LLM_PROVIDER", "").strip().lower() or "claude_code"
    if value not in LLM_PROVIDERS:
        raise ValueError(
            f"PIPELENS_LLM_PROVIDER is {value!r}; it must be one of: {', '.join(LLM_PROVIDERS)}."
        )
    return value


def claude_bin() -> str:
    """The Claude Code program to start (a name on PATH or a path)."""
    return os.environ.get("PIPELENS_CLAUDE_BIN", "").strip() or "claude"


def node_bin() -> str | None:
    """The Node program for recorded runs, when set (a name on PATH or a path)."""
    return os.environ.get("PIPELENS_NODE_BIN", "").strip() or None


def type_check_enabled() -> bool:
    """Does an import ask the TypeScript compiler about calls? On unless PIPELENS_TYPE_CHECK is 0, off, false or no."""
    return os.environ.get("PIPELENS_TYPE_CHECK", "").strip().lower() not in ("0", "off", "false", "no")


def cargo_bin() -> str | None:
    """The cargo program for Rust recordings, when set (a name on PATH or a path)."""
    return os.environ.get("PIPELENS_CARGO_BIN", "").strip() or None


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
    def recordings_dir(self) -> Path:
        return self.data_dir / "recordings"

    @property
    def collections_dir(self) -> Path:
        return self.data_dir / "collections"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.imports_dir.mkdir(exist_ok=True)
        self.collections_dir.mkdir(exist_ok=True)
        self.recordings_dir.mkdir(exist_ok=True)
