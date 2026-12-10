"""The Claude Code provider, with a fake `claude` (tests/fake_claude.py). No real model calls."""

import asyncio
import json
import os
import stat
import sys
import time
from pathlib import Path

import litellm
import pytest

from pipelens import llm, llm_claude_code
from pipelens.flow.schema import DEFAULT_MODEL
from pipelens.importer import name
from tests.conftest import load_sample
from tests.executors.helpers import node, run_node
from tests.runs_util import run_to_end

FAKE = Path(__file__).parent / "fake_claude.py"
OLD_DEFAULT = "openrouter/anthropic/claude-haiku-5.5"


class Fake:
    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        self.dir = tmp_path / "fake"
        self.dir.mkdir()
        self.bin = tmp_path / "claude"
        self.bin.write_text(f"#!{sys.executable}\nimport runpy; runpy.run_path({str(FAKE)!r}, run_name='__main__')\n")
        self.bin.chmod(self.bin.stat().st_mode | stat.S_IXUSR)
        self.monkeypatch = monkeypatch
        monkeypatch.setenv("PIPELENS_LLM_PROVIDER", "claude_code")
        monkeypatch.setenv("PIPELENS_CLAUDE_BIN", str(self.bin))
        monkeypatch.setenv("FAKE_CLAUDE_DIR", str(self.dir))
        monkeypatch.setattr(llm, "RETRY_DELAY_S", 0)
        self.mode = "ok"

    @property
    def mode(self) -> str:
        return os.environ["FAKE_CLAUDE_MODE"]

    @mode.setter
    def mode(self, value: str) -> None:
        self.monkeypatch.setenv("FAKE_CLAUDE_MODE", value)

    @property
    def calls(self) -> list[dict]:
        path = self.dir / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


@pytest.fixture
def fake(tmp_path, monkeypatch) -> Fake:
    return Fake(tmp_path, monkeypatch)


async def complete(model: str = DEFAULT_MODEL, messages=None, **kwargs):
    tokens: list[str] = []
    retries: list[str] = []
    result = await llm.complete(
        model=model,
        messages=messages or [{"role": "user", "content": "hi"}],
        on_token=tokens.append,
        on_retry=retries.append,
        **kwargs,
    )
    return result, tokens, retries


def arg(argv: list[str], flag: str) -> str:
    return argv[argv.index(flag) + 1]


# ---- streaming, usage, cost


async def test_streams_tokens_and_reports_usage_and_cost(fake):
    result, tokens, _ = await complete()
    assert tokens == ["hello", " world"] and result.text == "hello world"
    assert (result.prompt_tokens, result.completion_tokens, result.total_tokens) == (20, 5, 25)
    assert result.cost_usd == pytest.approx(0.0012)
    assert result.finish_reason == "end_turn" and result.model == "claude-haiku-5-5"


# ---- safety


async def test_every_safety_flag_never_bare_and_no_keys_in_the_child(fake, monkeypatch, tmp_path):
    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL", "CLAUDE_CODE_USE_BEDROCK",
                "CLAUDE_CODE_USE_VERTEX", "CLAUDE_CODE_USE_FOUNDRY", "CLAUDE_CODE_SIMPLE"):
        monkeypatch.setenv(key, "1")
    await complete()
    call = fake.calls[0]
    argv = call["argv"]
    assert "--bare" not in argv
    assert argv[:1] == ["-p"]
    for flag in ("--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence"):
        assert flag in argv
    assert arg(argv, "--tools") == ""
    assert arg(argv, "--disallowedTools") == "mcp__*"
    assert arg(argv, "--max-turns") == "1"
    assert arg(argv, "--setting-sources") == ""
    assert arg(argv, "--output-format") == "stream-json"
    assert "ANTHROPIC_API_KEY" not in call["env"] and "ANTHROPIC_AUTH_TOKEN" not in call["env"]
    assert not [k for k in call["env"] if k.startswith("CLAUDE_CODE_USE_") or k in ("CLAUDE_CODE_SIMPLE", "ANTHROPIC_BASE_URL")]
    # a fresh empty folder, not the repo, and gone afterwards
    assert "pipelens-claude-" in call["cwd"] and not Path(call["cwd"]).exists()


def test_the_command_list_has_every_safety_flag():
    argv = llm_claude_code.command("claude", "haiku", "sys")
    assert "--bare" not in argv
    for i, item in enumerate(llm_claude_code.SAFETY_FLAGS):
        assert item in argv
    assert argv[argv.index("--tools") + 1] == ""


async def test_neutral_system_prompt_when_none_is_given(fake):
    await complete()
    assert arg(fake.calls[0]["argv"], "--system-prompt") == llm_claude_code.NEUTRAL_SYSTEM_PROMPT
    assert fake.calls[0]["stdin"] == "hi"


async def test_system_message_and_one_user_message(fake):
    await complete(messages=[{"role": "system", "content": "Be brief."}, {"role": "user", "content": "Why?"}])
    call = fake.calls[0]
    assert arg(call["argv"], "--system-prompt") == "Be brief."
    assert call["stdin"] == "Why?"


async def test_history_is_flattened_into_a_labelled_transcript(fake):
    messages = [
        {"role": "system", "content": "Be brief."},
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello!"},
        {"role": "user", "content": [{"type": "text", "text": "Why is the sky blue?"}]},
    ]
    await complete(messages=messages)
    stdin = fake.calls[0]["stdin"]
    assert "[User]\nHi" in stdin and "[Assistant]\nHello!" in stdin and "[User]\nWhy is the sky blue?" in stdin
    assert stdin.index("Hi") < stdin.index("Hello!") < stdin.index("Why is the sky")
    assert stdin.endswith("[Assistant]")


# ---- plan-login guard


async def test_an_api_key_source_is_refused_and_nothing_is_streamed(fake):
    fake.mode = "init_key"
    with pytest.raises(llm.LlmError, match="not using your Claude plan login") as info:
        await complete(retries=2)
    assert "/login" in str(info.value) and "PIPELENS_LLM_PROVIDER=openrouter" in str(info.value)
    assert len(fake.calls) == 1  # not retried


async def test_text_without_an_init_event_is_refused(fake):
    fake.mode = "no_init"
    with pytest.raises(llm.LlmError, match="cannot confirm"):
        await complete()


async def test_not_logged_in_stops_before_the_model_call(fake):
    fake.mode = "logged_out"
    with pytest.raises(llm.LlmError, match="not logged in"):
        await complete()
    assert fake.calls == []


async def test_auth_status_with_an_api_key_stops_before_the_model_call(fake):
    fake.mode = "auth_api_key"
    with pytest.raises(llm.LlmError, match="not using your Claude plan login"):
        await complete()
    assert fake.calls == []


# ---- other errors


async def test_claude_not_found(fake, monkeypatch, tmp_path):
    monkeypatch.setenv("PIPELENS_CLAUDE_BIN", str(tmp_path / "no-such-claude"))
    with pytest.raises(llm.LlmError, match="Claude Code was not found"):
        await complete()


async def test_plan_limit_reached(fake):
    fake.mode = "limit"
    with pytest.raises(llm.LlmError, match="usage limit is reached"):
        await complete(retries=2)
    assert len(fake.calls) == 1


async def test_a_crash_is_a_clear_error(fake):
    fake.mode = "crash"
    with pytest.raises(llm.LlmError, match=r"exit code 3.*boom"):
        await complete(retries=0)


async def test_a_non_claude_model_is_refused(fake):
    with pytest.raises(llm.LlmError, match="only run Claude models"):
        await complete(model="openrouter/openai/gpt-4o-mini")
    assert fake.calls == []


def test_unknown_provider_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("PIPELENS_LLM_PROVIDER", "bedrock")
    with pytest.raises(llm.LlmError, match="PIPELENS_LLM_PROVIDER"):
        llm.provider()
    from pipelens.main import create_app

    with pytest.raises(ValueError, match="PIPELENS_LLM_PROVIDER"):
        create_app()


# ---- timeout and retries


async def test_timeout_kills_the_process_and_its_children(fake):
    fake.mode = "hang"
    with pytest.raises(llm.LlmError) as info:
        await complete(timeout_s=1.5, retries=0)
    assert info.value.timed_out
    pids = [int(p) for p in (fake.dir / "pids").read_text().split()]
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline and any(_alive(pid) for pid in pids):
        await asyncio.sleep(0.05)
    assert not any(_alive(pid) for pid in pids)


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    status = Path(f"/proc/{pid}/stat")
    return not (status.exists() and status.read_text().split()[2] == "Z")  # a zombie is dead


async def test_retry_before_the_first_token(fake):
    fake.mode = "fail_then_ok"
    result, tokens, retries = await complete(retries=1)
    assert result.text == "fine" and tokens == ["fine"]
    assert len(fake.calls) == 2
    assert any("Claude Code is retrying" in r for r in retries)
    assert any("Attempt 1 failed, retrying" in r for r in retries)


async def test_no_retry_after_the_first_token(fake):
    fake.mode = "fail_after_token"
    with pytest.raises(llm.LlmError, match="server error"):
        await complete(retries=3)
    assert len(fake.calls) == 1


# ---- json_mode


async def test_json_mode_instruction_and_check(fake):
    fake.mode = "json_ok"
    result, _, _ = await complete(json_mode=True)
    assert json.loads(result.text) == {"a": 1}
    assert llm_claude_code.JSON_INSTRUCTION in arg(fake.calls[0]["argv"], "--system-prompt")


async def test_json_mode_tolerates_one_code_fence(fake):
    fake.mode = "json_fenced"
    result, _, _ = await complete(json_mode=True)
    assert result.text == '{"a": 1}'


async def test_json_mode_fails_on_non_json(fake):
    fake.mode = "json_bad"
    with pytest.raises(llm.LlmError, match="not valid JSON"):
        await complete(json_mode=True)


# ---- models


@pytest.mark.parametrize(
    ("stored", "sent"),
    [
        (OLD_DEFAULT, "claude-haiku-5-5"),
        ("anthropic/claude-sonnet-5.5", "claude-sonnet-5-5"),
        ("claude-opus-5-5", "claude-opus-5-5"),
        ("haiku", "haiku"),
        ("Fable", "fable"),
    ],
)
async def test_model_names_are_translated_for_claude_code(fake, stored, sent):
    await complete(model=stored)
    assert arg(fake.calls[0]["argv"], "--model") == sent


@pytest.mark.parametrize(
    ("stored", "sent"),
    [
        ("claude-haiku-5-5", OLD_DEFAULT),
        (OLD_DEFAULT, OLD_DEFAULT),
        ("openai/gpt-4o-mini", "openai/gpt-4o-mini"),
    ],
)
async def test_model_names_are_translated_for_openrouter(monkeypatch, stored, sent):
    seen = {}

    async def acompletion(**params):
        seen.update(params)
        return await real(**params, mock_response="ok")

    real = litellm.acompletion
    monkeypatch.setattr(litellm, "acompletion", acompletion)
    result, _, _ = await complete(model=stored)
    assert seen["model"] == sent and result.text == "ok"


# ---- concurrency


async def test_at_most_four_processes_at_a_time(fake):
    fake.mode = "slow"
    results = await asyncio.gather(*(complete() for _ in range(7)))
    assert all(r.text == "done" for r, _, _ in results)
    counts = [int(n) for n in (fake.dir / "concurrent").read_text().split()]
    assert len(counts) == 7 and max(counts) <= 4


# ---- through the runner and the importer


def llm_node(**settings) -> dict:
    return node("llm", settings, [("prompt", "text")], [("text", "text"), ("raw", "json")])


def test_llm_node_logs_ignored_settings_and_the_estimate(client, fake):
    result = run_node(client, llm_node(temperature=0.9, max_tokens=50), {"prompt": "hi"})
    assert result.status == "succeeded" and result.outputs["text"] == "hello world"
    assert result.finished["cost_usd"] == pytest.approx(0.0012)
    logs = " | ".join(result.logs)
    assert "temperature 0.9 is ignored" in logs and "max_tokens 50 is ignored" in logs
    assert "estimate" in logs and "Claude plan" in logs


def test_llm_node_with_default_settings_logs_only_the_estimate(client, fake):
    result = run_node(client, llm_node(), {"prompt": "hi"})
    assert len(result.logs) == 1 and "estimate" in result.logs[0]


def test_llm_node_failure_is_an_llm_error(client, fake):
    fake.mode = "init_key"
    result = run_node(client, llm_node(), {"prompt": "hi"})
    assert result.status == "failed" and result.error["kind"] == "llm"
    assert "plan login" in result.error["message"]


def _with_model(flow: dict, model: str) -> dict:
    for item in flow["nodes"]:
        if item["type"] == "llm":
            item["settings"]["model"] = model
    return flow


@pytest.mark.parametrize("model", [DEFAULT_MODEL, OLD_DEFAULT])
def test_saved_flows_run_on_claude_code(client, fake, model):
    events = run_to_end(client, _with_model(load_sample("qa_simple.json"), model))
    assert events[-1]["status"] == "succeeded"
    assert arg(fake.calls[0]["argv"], "--model") == "claude-haiku-5-5"
    assert arg(fake.calls[0]["argv"], "--system-prompt") != llm_claude_code.NEUTRAL_SYSTEM_PROMPT


@pytest.mark.parametrize("model", [DEFAULT_MODEL, OLD_DEFAULT])
def test_saved_flows_run_on_openrouter(client, monkeypatch, model):
    seen = []
    real = litellm.acompletion

    async def acompletion(**params):
        seen.append(params["model"])
        return await real(**params, mock_response="blue")

    monkeypatch.setattr(litellm, "acompletion", acompletion)
    events = run_to_end(client, _with_model(load_sample("qa_simple.json"), model))
    assert events[-1]["status"] == "succeeded"
    assert seen == [OLD_DEFAULT]


async def test_import_naming_without_claude_does_not_try(monkeypatch):
    monkeypatch.setenv("PIPELENS_LLM_PROVIDER", "claude_code")

    async def must_not_be_called(**kwargs):
        raise AssertionError("tried to call a model without claude")

    monkeypatch.setattr(llm, "complete", must_not_be_called)
    with pytest.raises(name.ModelUnavailable, match="not found"):
        await name.default_complete([{"role": "user", "content": "hi"}], DEFAULT_MODEL)


@pytest.mark.parametrize(
    ("message", "hint"),
    [
        ("Claude Code is not logged in. Run `claude`, then `/login`", "not logged in"),
        ("Claude Code is not using your Claude plan login (it uses api_key/firstParty)", "plan login"),
        ("Your Claude plan's usage limit is reached.", "usage limit"),
        ("Claude Code was not found (looked for 'claude').", "was not found"),
    ],
)
def test_import_hints_for_claude_code(message, hint):
    assert hint in name.explain_model_error(llm.LlmError(message))
