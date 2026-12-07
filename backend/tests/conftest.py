import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pipelens.config import Settings
from pipelens.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_FLOWS = REPO_ROOT / "samples" / "flows"


def load_sample(name: str) -> dict:
    return json.loads((SAMPLE_FLOWS / name).read_text())


@pytest.fixture
def settings(tmp_path) -> Settings:
    """Each test gets its own empty data dir (DB, token, imports)."""
    return Settings(data_dir=tmp_path / "data")


@pytest.fixture
def client(settings) -> TestClient:
    """Use this fixture for every API test. It is the single place that knows how
    to talk to the app (base URL, and from M2 on: the token header)."""
    return TestClient(create_app(settings), base_url="http://127.0.0.1:8000")
