import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pipelens.config import Settings
from pipelens.main import create_app
from pipelens.security import TOKEN_HEADER

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_FLOWS = REPO_ROOT / "samples" / "flows"


def load_sample(name: str) -> dict:
    return json.loads((SAMPLE_FLOWS / name).read_text())


@pytest.fixture(autouse=True)
def openrouter_provider(monkeypatch):
    """Tests run with the OpenRouter (LiteLLM) provider unless they switch to Claude Code
    themselves (see tests/test_llm_claude_code.py). No test may start the real `claude`."""
    monkeypatch.setenv("PIPELENS_LLM_PROVIDER", "openrouter")
    monkeypatch.setenv("PIPELENS_CLAUDE_BIN", "/nonexistent/pipelens-test/claude")


@pytest.fixture(autouse=True)
def no_type_checker(monkeypatch):
    """Imports in tests do not start the TypeScript checker, so the result is the same on a machine with and
    without Node and its one-time install. The tests of the checker turn it on themselves."""
    monkeypatch.setenv("PIPELENS_TYPE_CHECK", "0")


@pytest.fixture
def settings(tmp_path) -> Settings:
    """Each test gets its own empty data dir (DB, token, imports)."""
    return Settings(data_dir=tmp_path / "data")


@pytest.fixture
def client(settings):
    """Use this fixture for every API test. It is the single place that knows how
    to talk to the app: base URL and token header. The `with` block runs the app's
    startup/shutdown and keeps one event loop, so runs go on between requests."""
    app = create_app(settings)
    token = settings.token_path.read_text()
    with TestClient(app, base_url="http://127.0.0.1:8000", headers={TOKEN_HEADER: token}) as test_client:
        yield test_client
