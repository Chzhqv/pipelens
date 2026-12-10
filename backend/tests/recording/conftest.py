"""Recorder tests: no model is called (no key), and project code runs only from this repo's samples
and the scripts in fixture_project/."""

import pytest

import pipelens.llm  # noqa: F401  (loads .env now, so the line below removes the key for good)


@pytest.fixture(autouse=True)
def no_api_key(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
