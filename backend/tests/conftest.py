import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pipelens.main import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_FLOWS = REPO_ROOT / "samples" / "flows"


def load_sample(name: str) -> dict:
    return json.loads((SAMPLE_FLOWS / name).read_text())


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app())
