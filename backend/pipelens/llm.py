"""The only place pipelens calls LiteLLM.

The API key comes from the environment or from `.env` at the repo root
(`OPENROUTER_API_KEY` for the default models).
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import litellm
from dotenv import load_dotenv

from pipelens.config import REPO_ROOT

load_dotenv(REPO_ROOT / ".env")
litellm.suppress_debug_info = True

RETRY_DELAY_S = 0.5  # doubled after each failed attempt


@dataclass
class LlmResult:
    text: str
    model: str
    finish_reason: str | None
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    cost_usd: float | None  # None if nobody knows the price


class LlmError(Exception):
    def __init__(self, message: str, *, timed_out: bool = False) -> None:
        super().__init__(message)
        self.timed_out = timed_out


async def complete(
    *,
    model: str,
    messages: list[dict[str, Any]],
    on_token: Callable[[str], None],
    temperature: float = 0.2,
    max_tokens: int | None = None,
    json_mode: bool = False,
    retries: int = 1,
    timeout_s: float = 60,
    on_retry: Callable[[str], None] = lambda reason: None,
) -> LlmResult:
    """Stream one chat completion. `on_token` gets each piece of text as it arrives.

    Network errors, 429 and 5xx are retried, but only before the first token:
    retrying later would show the same text twice. Raises LlmError.
    """
    params: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "timeout": timeout_s,
        "stream": True,
        "stream_options": {"include_usage": True},
        "drop_params": True,  # skip settings a provider does not support
        "max_retries": 0,  # we do the retrying
    }
    if json_mode:
        params["response_format"] = {"type": "json_object"}

    received: list[str] = []

    def keep(text: str) -> None:
        received.append(text)
        on_token(text)

    for attempt in range(retries + 1):
        try:
            async with asyncio.timeout(timeout_s):
                return await _stream_once(params, keep)
        except Exception as exc:
            error = _to_llm_error(exc, model, timeout_s)
            if attempt == retries or received or not _is_retryable(exc):
                raise error from exc
            on_retry(f"Attempt {attempt + 1} failed, retrying: {error}")
            await asyncio.sleep(RETRY_DELAY_S * 2**attempt)
    raise AssertionError("unreachable")


async def _stream_once(params: dict[str, Any], on_token: Callable[[str], None]) -> LlmResult:
    chunks = []
    text = []
    stream = await litellm.acompletion(**params)
    async for chunk in stream:
        chunks.append(chunk)
        piece = chunk.choices[0].delta.content if chunk.choices else None
        if piece:
            text.append(piece)
            on_token(piece)
    full = litellm.stream_chunk_builder(chunks, messages=params["messages"])
    usage = getattr(full, "usage", None)
    return LlmResult(
        text="".join(text),
        model=params["model"],
        finish_reason=full.choices[0].finish_reason if full and full.choices else None,
        prompt_tokens=getattr(usage, "prompt_tokens", None),
        completion_tokens=getattr(usage, "completion_tokens", None),
        total_tokens=getattr(usage, "total_tokens", None),
        cost_usd=_cost(params["model"], chunks, full),
    )


def _cost(model: str, chunks: list, full: Any) -> float | None:
    """Prefer the cost the provider reports (OpenRouter does), else LiteLLM's price list."""
    for item in [*reversed(chunks), full]:
        reported = getattr(getattr(item, "usage", None), "cost", None)
        if reported is not None:
            return float(reported)
    try:
        cost = litellm.completion_cost(completion_response=full, model=model)
    except Exception:  # LiteLLM raises plain Exception for unknown models
        return None
    if cost == 0 and model not in litellm.model_cost:
        return None  # "unknown", not "free"
    return float(cost)


def _is_retryable(exc: Exception) -> bool:
    if isinstance(exc, (TimeoutError, litellm.APIConnectionError, litellm.Timeout)):
        return True
    status = getattr(exc, "status_code", None)
    return isinstance(status, int) and (status in (408, 429) or status >= 500)


def _to_llm_error(exc: Exception, model: str, timeout_s: float) -> LlmError:
    if isinstance(exc, (TimeoutError, litellm.Timeout)):
        return LlmError(f"The model did not answer within {timeout_s:g} s.", timed_out=True)
    if model.startswith("openrouter/") and not os.environ.get("OPENROUTER_API_KEY"):
        return LlmError("OPENROUTER_API_KEY is not set. Put it in the .env file at the repo root.")
    return LlmError(f"{type(exc).__name__}: {exc}")
