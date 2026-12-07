"""No importer test may call a real model, even on a machine that has a key."""

import pytest

import pipelens.llm  # noqa: F401  (loads .env now, so the line below removes the key for good)


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
