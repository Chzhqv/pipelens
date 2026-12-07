"""LLM node. LiteLLM's mock_response stands in for the model: no key, no network."""

import asyncio
import re

import litellm
import pytest

from pipelens import llm
from tests.conftest import load_sample
from tests.executors.helpers import node, run_node
from tests.runs_util import of_type, run_to_end

PRICED_MODEL = "openai/gpt-4o-mini"  # in LiteLLM's price list


class FakeModel:
    """Wraps the real litellm.acompletion with a different mock_response per call."""

    def __init__(self, monkeypatch) -> None:
        self.real = litellm.acompletion
        self.answers: list[str] = ["hello world"]  # the last one repeats
        self.calls: list[dict] = []
        monkeypatch.setattr(litellm, "acompletion", self.acompletion)
        monkeypatch.setattr(llm, "RETRY_DELAY_S", 0)

    async def acompletion(self, **params):
        self.calls.append(params)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if answer == "hang":
            await asyncio.sleep(30)
        return await self.real(**params, mock_response=answer)


@pytest.fixture
def model(monkeypatch) -> FakeModel:
    return FakeModel(monkeypatch)


def llm_node(**settings) -> dict:
    return node("llm", settings, [("prompt", "text")], [("text", "text"), ("raw", "json")])


def test_streams_tokens_and_reports_usage(client, model):
    result = run_node(client, llm_node(model=PRICED_MODEL), {"prompt": "hi"})

    assert "".join(result.tokens) == "hello world" and len(result.tokens) > 1
    assert result.outputs["text"] == "hello world"
    assert result.outputs["raw"]["usage"]["total_tokens"] > 0
    assert result.finished["tokens"] > 0 and result.finished["cost_usd"] > 0
    assert result.events[-1]["cost_usd"] == pytest.approx(result.finished["cost_usd"])
    assert model.calls[0]["messages"] == [{"role": "user", "content": "hi"}]


def test_settings_reach_litellm(client, model):
    run_node(client, llm_node(temperature=0.7, max_tokens=5, json_mode=True), {"prompt": "hi"})
    call = model.calls[0]
    assert call["temperature"] == 0.7 and call["max_tokens"] == 5
    assert call["response_format"] == {"type": "json_object"}


def test_unknown_price_is_none_and_logged(client, model):
    result = run_node(client, llm_node(model="openrouter/nobody/unknown-model"), {"prompt": "hi"})
    assert result.status == "succeeded"
    assert result.finished["cost_usd"] is None
    assert "price" in result.logs[0]


@pytest.mark.parametrize("error", ["litellm.RateLimitError", "litellm.InternalServerError"])
def test_retries_then_succeeds(client, model, error):
    model.answers = [error, "fine"]
    result = run_node(client, llm_node(retries=1), {"prompt": "hi"})
    assert result.outputs["text"] == "fine"
    assert len(model.calls) == 2 and "retrying" in result.logs[0]


def test_gives_up_after_the_retries(client, model):
    model.answers = ["litellm.RateLimitError"]
    result = run_node(client, llm_node(retries=2), {"prompt": "hi"})
    assert result.error["kind"] == "llm" and result.status == "failed"
    assert len(model.calls) == 3


def test_a_bad_request_is_not_retried(client, model):
    model.answers = ["litellm.ContextWindowExceededError"]
    result = run_node(client, llm_node(retries=3), {"prompt": "hi"})
    assert result.error["kind"] == "llm"
    assert len(model.calls) == 1


def test_timeout(client, model):
    model.answers = ["hang"]
    result = run_node(client, llm_node(timeout_s=0.2, retries=0), {"prompt": "hi"})
    assert result.error["kind"] == "timeout"


def test_cost_cap_stops_the_run(client, model):
    result = run_node(client, llm_node(model=PRICED_MODEL), {"prompt": "hi"}, cost_cap_usd=0.000001)
    assert result.error["kind"] == "cost_cap" and result.status == "failed"
    assert re.fullmatch(r"Run cost is over the cap: \$0\.00000\d+ > cap \$0\.000001\.", result.error["message"])
    assert result.events[-1]["error"]["kind"] == "cost_cap"
    assert result.events[-1]["cost_usd"] > 0.000001
    assert of_type(result.events, "node_skipped")["out"]["reason"] == "upstream_failed"


def test_qa_simple_sample(client, model):
    model.answers = ["Because of Rayleigh scattering."]
    events = run_to_end(client, load_sample("qa_simple.json"))
    assert events[-1]["status"] == "succeeded"
    assert events[-1]["outputs"] == {"answer": "Because of Rayleigh scattering."}
    assert [m["role"] for m in model.calls[0]["messages"]] == ["system", "user"]
