"""LLM calls through the user's local Claude Code (`claude -p`), billed to their Claude plan.

Private helper of `pipelens.llm`: call `pipelens.llm.complete`, never this module.

Every call:
- checks `claude auth status` first: it must say the Claude plan login (claude.ai) is used;
- starts `claude -p` with no tools, no MCP servers, no skills, no user/project settings,
  no saved session, one turn, in a fresh empty temporary folder;
- gives the child an environment without API keys or cloud-provider switches, so a call
  can never be billed to a key;
- checks the `system/init` event: `apiKeySource` must be "none" (the plan login).
  Otherwise the process is killed before any text is used.

pipelens never reads, stores or passes on the login itself.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import signal
import tempfile
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pipelens.config import claude_bin

MAX_PROCESSES = 4
AUTH_TIMEOUT_S = 20
STREAM_LINE_LIMIT = 64 * 1024 * 1024  # one stream-json line can hold a whole long answer
NEUTRAL_SYSTEM_PROMPT = "You are a helpful assistant. Answer the user's message directly."
JSON_INSTRUCTION = (
    "Reply with one valid JSON value only: no code fences, no text before or after it."
)
ALIASES = ("haiku", "sonnet", "opus", "fable")

# Always passed. Never add --bare: it ignores the plan login.
SAFETY_FLAGS = [
    "--tools", "",
    "--strict-mcp-config",
    "--disallowedTools", "mcp__*",
    "--disable-slash-commands",
    "--max-turns", "1",
    "--no-session-persistence",
    "--setting-sources", "",  # skip user/project/local settings and their hooks; the login stays
]

# Removed from the child's environment: anything that would bill a key, route the call
# elsewhere, or switch on bare mode.
REMOVED_ENV = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_SIMPLE",
)
REMOVED_ENV_PREFIXES = ("CLAUDE_CODE_USE_",)

FIX_HINT = "Run `claude`, then `/login` with your Claude plan account, or set PIPELENS_LLM_PROVIDER=openrouter."


class ClaudeCodeError(Exception):
    def __init__(self, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.retryable = retryable


@dataclass
class ClaudeCodeResult:
    text: str
    model: str
    finish_reason: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    cost_usd: float | None


# ---- settings -> command line


def model_name(model: str) -> str:
    """The Claude Code name for a stored model name. Raises ClaudeCodeError for non-Claude models."""
    name = model.strip().lower()
    for prefix in ("openrouter/anthropic/", "anthropic/"):
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    if name in ALIASES:
        return name
    if re.fullmatch(r"claude-[a-z0-9][a-z0-9.\-]*", name):
        return name.replace(".", "-")  # openrouter/anthropic/claude-haiku-5.5 -> claude-haiku-5-5
    raise ClaudeCodeError(
        f"Claude Code can only run Claude models, and {model!r} is not one. "
        "Use haiku, sonnet, opus, fable or a claude-... name, "
        "or set PIPELENS_LLM_PROVIDER=openrouter to use other models."
    )


def _content_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):  # OpenAI-style parts
        return "\n".join(
            part.get("text", "") if isinstance(part, dict) else str(part) for part in content
        )
    return "" if content is None else str(content)


def split_messages(messages: list[dict[str, Any]], json_mode: bool) -> tuple[str, str]:
    """(system prompt, prompt). A longer chat history becomes one labelled transcript."""
    system = [_content_text(m.get("content")) for m in messages if m.get("role") == "system"]
    chat = [m for m in messages if m.get("role") != "system"]
    system_prompt = "\n\n".join(s for s in system if s.strip()) or NEUTRAL_SYSTEM_PROMPT
    if json_mode:
        system_prompt += "\n\n" + JSON_INSTRUCTION
    if len(chat) == 1 and chat[0].get("role") == "user":
        return system_prompt, _content_text(chat[0].get("content"))
    parts = [
        "Below is a conversation between a user and an assistant. "
        "Write only the assistant's next reply, without a label."
    ]
    for message in chat:
        role = str(message.get("role", "user")).capitalize()
        parts.append(f"[{role}]\n{_content_text(message.get('content'))}")
    parts.append("[Assistant]")
    return system_prompt, "\n\n".join(parts)


def command(binary: str, model: str, system_prompt: str) -> list[str]:
    return [
        binary,
        "-p",
        "--output-format", "stream-json",
        "--verbose",
        "--include-partial-messages",
        "--model", model,
        "--system-prompt", system_prompt,
        *SAFETY_FLAGS,
    ]


def child_env() -> dict[str, str]:
    return {
        key: value
        for key, value in os.environ.items()
        if key not in REMOVED_ENV and not key.startswith(REMOVED_ENV_PREFIXES)
    }


# ---- process handling

_semaphores: "weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore]" = (
    weakref.WeakKeyDictionary()
)


def _semaphore() -> asyncio.Semaphore:
    loop = asyncio.get_running_loop()
    if loop not in _semaphores:
        _semaphores[loop] = asyncio.Semaphore(MAX_PROCESSES)
    return _semaphores[loop]


def _resolve_binary() -> str:
    binary = claude_bin()
    found = shutil.which(binary)
    if not found:
        raise ClaudeCodeError(
            f"Claude Code was not found (looked for {binary!r}). Install Claude Code, "
            "or set PIPELENS_CLAUDE_BIN to its path, or set PIPELENS_LLM_PROVIDER=openrouter."
        )
    return found


def available() -> bool:
    """True if the Claude Code program can be found. Does not start it."""
    try:
        _resolve_binary()
    except ClaudeCodeError:
        return False
    return True


async def _start(args: list[str], cwd: str, env: dict[str, str]) -> asyncio.subprocess.Process:
    try:
        return await asyncio.create_subprocess_exec(
            *args,
            cwd=cwd,
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            start_new_session=True,  # its own process group, so a kill reaches every child
            limit=STREAM_LINE_LIMIT,
        )
    except FileNotFoundError as exc:
        raise ClaudeCodeError(
            f"Claude Code was not found ({args[0]!r}). Install it, or set PIPELENS_CLAUDE_BIN "
            "to its path, or set PIPELENS_LLM_PROVIDER=openrouter."
        ) from exc


async def _kill(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    try:
        await asyncio.shield(process.wait())
    except Exception:
        pass


def _scrub(text: str) -> str:
    """Hide anything that looks like a key or token."""
    text = re.sub(r"sk-[\w\-*.]+", "sk-***", text)
    return re.sub(r"\b[A-Za-z0-9_\-]{40,}\b", "***", text)


async def check_plan_login(binary: str, cwd: str, env: dict[str, str]) -> None:
    """Fail unless `claude auth status` says the Claude plan login is in use."""
    process = await _start([binary, "auth", "status"], cwd, env)
    try:
        async with asyncio.timeout(AUTH_TIMEOUT_S):
            out, _ = await process.communicate()
    except TimeoutError as exc:
        raise ClaudeCodeError("`claude auth status` did not answer in time.") from exc
    finally:
        await _kill(process)
    try:
        status = json.loads(out.decode(errors="replace"))
    except ValueError:
        status = None
    if not isinstance(status, dict):
        raise ClaudeCodeError(
            "Could not read `claude auth status`, so pipelens cannot confirm that Claude Code uses "
            "your Claude plan login. Update Claude Code, or set PIPELENS_LLM_PROVIDER=openrouter."
        )
    if process.returncode != 0 or status.get("loggedIn") is not True:
        raise ClaudeCodeError(f"Claude Code is not logged in. {FIX_HINT}")
    method, provider = status.get("authMethod"), status.get("apiProvider")
    if method != "claude.ai" or provider != "firstParty":
        what = _scrub(f"{method}/{provider}")[:60]
        raise ClaudeCodeError(
            f"Claude Code is not using your Claude plan login (it uses {what}), "
            f"and pipelens only runs Claude Code on the plan. {FIX_HINT}"
        )


def _limit_reached(rate_limited: bool, result: dict[str, Any]) -> bool:
    if rate_limited:
        return True
    text = str(result.get("result", "")).lower()
    return "limit" in text and any(word in text for word in ("hit", "reached", "reset"))


def _usage(result: dict[str, Any]) -> tuple[int | None, int | None, int | None]:
    usage = result.get("usage")
    if not isinstance(usage, dict):
        return None, None, None
    prompt = sum(
        int(usage.get(key) or 0)
        for key in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    )
    completion = int(usage.get("output_tokens") or 0)
    return prompt, completion, prompt + completion


async def run_once(
    *, model: str, messages: list[dict[str, Any]], json_mode: bool, on_token: Callable[[str], None],
    on_retry: Callable[[str], None],
) -> ClaudeCodeResult:
    """One `claude -p` call. Raises ClaudeCodeError. Cancelling it kills the process."""
    cc_model = model_name(model)
    system_prompt, prompt = split_messages(messages, json_mode)
    binary = _resolve_binary()
    env = child_env()
    async with _semaphore():
        with tempfile.TemporaryDirectory(prefix="pipelens-claude-") as workdir:
            await check_plan_login(binary, workdir, env)
            process = await _start(command(binary, cc_model, system_prompt), workdir, env)
            try:
                return await _read_stream(process, prompt, cc_model, json_mode, on_token, on_retry)
            finally:
                await _kill(process)


async def _read_stream(
    process: asyncio.subprocess.Process, prompt: str, model: str, json_mode: bool,
    on_token: Callable[[str], None], on_retry: Callable[[str], None],
) -> ClaudeCodeResult:
    stderr_tail = bytearray()

    async def drain_stderr() -> None:
        while chunk := await process.stderr.read(4096):
            stderr_tail.extend(chunk)
            del stderr_tail[:-4096]

    async def feed() -> None:
        try:
            process.stdin.write(prompt.encode())
            await process.stdin.drain()
            process.stdin.close()
        except (BrokenPipeError, ConnectionResetError):
            pass

    drain = asyncio.create_task(drain_stderr())
    writer = asyncio.create_task(feed())
    try:
        text: list[str] = []
        plan_confirmed = False
        rate_limited = False
        result: dict[str, Any] | None = None
        while line := await process.stdout.readline():
            try:
                event = json.loads(line)
            except ValueError:
                continue  # not an event
            if not isinstance(event, dict):
                continue
            kind, subtype = event.get("type"), event.get("subtype")
            if kind == "system" and subtype == "init":
                source = event.get("apiKeySource")
                if source != "none":
                    raise ClaudeCodeError(
                        "Claude Code is not using your Claude plan login "
                        f"(its key source is {_scrub(str(source))[:40]!r}), so the call was stopped. "
                        + FIX_HINT
                    )
                plan_confirmed = True
                model = str(event.get("model") or model)
            elif kind == "system" and subtype == "api_retry":
                on_retry(
                    f"Claude Code is retrying ({event.get('error', 'error')}, "
                    f"attempt {event.get('attempt', '?')} of {event.get('max_retries', '?')})."
                )
            elif kind == "rate_limit_event":
                info = event.get("rate_limit_info") or {}
                rate_limited = rate_limited or info.get("status") == "rejected"
            elif kind == "stream_event" and event.get("parent_tool_use_id") is None:
                delta = (event.get("event") or {}).get("delta") or {}
                if delta.get("type") == "text_delta" and delta.get("text"):
                    if not plan_confirmed:
                        raise ClaudeCodeError(
                            "Claude Code did not report its login before answering, so pipelens "
                            "cannot confirm the Claude plan login is used. " + FIX_HINT
                        )
                    text.append(delta["text"])
                    on_token(delta["text"])
            elif kind == "result":
                result = event
                break
        if result is None:
            await asyncio.wait_for(process.wait(), 5)
            detail = _scrub(stderr_tail.decode(errors="replace").strip())[-300:]
            raise ClaudeCodeError(
                f"Claude Code stopped without an answer (exit code {process.returncode})"
                + (f": {detail}" if detail else "."),
                retryable=not text,
            )
        if not plan_confirmed:
            raise ClaudeCodeError(
                "Claude Code did not report its login, so pipelens cannot confirm the Claude plan "
                "login is used. " + FIX_HINT
            )
        if result.get("is_error") or result.get("subtype") != "success":
            if _limit_reached(rate_limited, result):
                raise ClaudeCodeError(
                    "Your Claude plan's usage limit is reached. Wait until it resets, "
                    "or set PIPELENS_LLM_PROVIDER=openrouter."
                )
            status = result.get("api_error_status")
            message = _scrub(str(result.get("result") or result.get("errors") or result.get("subtype")))
            raise ClaudeCodeError(
                f"Claude Code failed: {message[:300]}",
                retryable=isinstance(status, int) and (status in (408, 429) or status >= 500),
            )
        answer = "".join(text)
        if not answer and isinstance(result.get("result"), str):
            answer = result["result"]  # nothing was streamed: pass the whole answer on at once
            if answer:
                on_token(answer)
        if json_mode:
            answer = _check_json(answer)
        prompt_tokens, completion_tokens, total_tokens = _usage(result)
        cost = result.get("total_cost_usd")
        return ClaudeCodeResult(
            text=answer,
            model=model,
            finish_reason=result.get("stop_reason"),
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            total_tokens=total_tokens,
            cost_usd=float(cost) if isinstance(cost, (int, float)) else None,
        )
    finally:
        writer.cancel()
        drain.cancel()


def _check_json(answer: str) -> str:
    """The answer must parse as JSON. One surrounding code fence is tolerated and removed."""
    stripped = answer.strip()
    fenced = re.fullmatch(r"```(?:json)?\s*\n(.*?)\n?```", stripped, re.DOTALL)
    for candidate in (stripped, fenced.group(1) if fenced else None):
        if candidate is None:
            continue
        try:
            json.loads(candidate)
        except ValueError:
            continue
        return candidate
    raise ClaudeCodeError("json_mode is on, but the model's answer is not valid JSON.")
