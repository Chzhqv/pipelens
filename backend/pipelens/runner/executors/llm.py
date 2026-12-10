"""LLM node: stream one completion through `pipelens.llm`."""

from typing import Any

from pipelens import llm
from pipelens.flow.schema import LlmNode, LlmSettings
from pipelens.runner.context import RunContext
from pipelens.runner.errors import NodeError


def to_messages(prompt: Any) -> list[dict[str, Any]]:
    """Accept either a string or a list of {role, content} messages."""
    if isinstance(prompt, str):
        return [{"role": "user", "content": prompt}]
    if isinstance(prompt, list) and prompt and all(isinstance(m, dict) and "role" in m for m in prompt):
        return prompt
    raise NodeError("validation", "The prompt must be text or a list of {role, content} messages.")


def _log_claude_code_notes(s: LlmSettings, ctx: RunContext) -> None:
    """Claude Code has no temperature or max_tokens setting: say so once, if they were changed."""
    defaults = LlmSettings.model_fields
    if s.temperature != defaults["temperature"].default:
        ctx.log(f"temperature {s.temperature:g} is ignored: Claude Code has no temperature setting.")
    if s.max_tokens != defaults["max_tokens"].default:
        ctx.log(f"max_tokens {s.max_tokens} is ignored: Claude Code has no output token limit setting.")
    ctx.log("The cost shown is Claude Code's estimate; the call is covered by your Claude plan.")


async def run(node: LlmNode, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    s = node.settings
    try:
        if llm.provider() == "claude_code":
            _log_claude_code_notes(s, ctx)
        result = await llm.complete(
            model=s.model,
            messages=to_messages(inputs["prompt"]),
            on_token=ctx.token,
            on_retry=ctx.log,
            temperature=s.temperature,
            max_tokens=s.max_tokens,
            json_mode=s.json_mode,
            retries=s.retries,
            timeout_s=s.timeout_s,
        )
    except llm.LlmError as exc:
        raise NodeError("timeout" if exc.timed_out else "llm", str(exc)) from exc
    if result.cost_usd is None:
        ctx.log(f"The price of {s.model} is unknown, so this call does not count toward the cost cap.")
    ctx.add_usage(result.total_tokens, result.cost_usd)  # may raise "cost_cap"
    raw = {
        "model": result.model,
        "finish_reason": result.finish_reason,
        "usage": {
            "prompt_tokens": result.prompt_tokens,
            "completion_tokens": result.completion_tokens,
            "total_tokens": result.total_tokens,
        },
        "cost_usd": result.cost_usd,
    }
    return {"text": result.text, "raw": raw}
