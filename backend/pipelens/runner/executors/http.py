"""HTTP node: one request with templated url, headers and body.

Network errors, 429 and 5xx are retried, then fail the node. Other statuses
(also 404 and friends) are normal results: check `status` with a condition node.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

from pipelens.flow.schema import HttpNode, HttpSettings
from pipelens.runner.context import RunContext
from pipelens.runner.errors import NodeError
from pipelens.runner.executors.templates import render, template_values

RETRY_DELAY_S = 0.5  # doubled after each failed attempt


def make_client() -> httpx.AsyncClient:
    """A function of its own so tests can put in a fake transport."""
    return httpx.AsyncClient(follow_redirects=True)


def build_request(node: HttpNode, inputs: dict[str, Any]) -> dict[str, Any]:
    """Fill the templates. Returns the arguments for `client.request`."""
    s = node.settings
    values = template_values(node, inputs)
    headers = {name: render(value, values) for name, value in s.headers.items()}
    body = render(s.body, values)
    if body and _is_json(body) and "content-type" not in {name.lower() for name in headers}:
        headers["Content-Type"] = "application/json"
    return {"method": s.method, "url": render(s.url, values), "headers": headers, "content": body or None}


def _is_json(text: str) -> bool:
    try:
        json.loads(text)
    except ValueError:
        return False
    return True


async def run(node: HttpNode, inputs: dict[str, Any], ctx: RunContext) -> dict[str, Any]:
    request = build_request(node, inputs)
    async with make_client() as client:
        response = await _send(client, request, node.settings, ctx)
    try:
        body = json.loads(response.text, parse_constant=str)  # NaN etc. stay strings
    except ValueError:
        body = response.text
    return {"body": body, "status": response.status_code}


async def _send(client: httpx.AsyncClient, request: dict, s: HttpSettings, ctx: RunContext) -> httpx.Response:
    """Send, retrying what may work next time."""
    for attempt in range(s.retries + 1):
        try:
            response = await _send_once(client, request, s.timeout_s)
            if response.status_code != 429 and response.status_code < 500:
                return response
            error = NodeError("http", f"HTTP {response.status_code} from the server.", response.text[:2000])
        except (TimeoutError, httpx.TimeoutException):
            error = NodeError("timeout", f"No answer within {s.timeout_s:g} s.")
        except (httpx.NetworkError, httpx.RemoteProtocolError) as exc:
            error = NodeError("http", f"Network error: {type(exc).__name__}: {exc}")
        except (httpx.HTTPError, httpx.InvalidURL, ValueError) as exc:  # retrying cannot help
            raise NodeError("http", f"Bad request: {type(exc).__name__}: {exc}") from exc
        if attempt < s.retries:
            ctx.log(f"Attempt {attempt + 1} failed, retrying: {error.message}")
            await asyncio.sleep(RETRY_DELAY_S * 2**attempt)
    raise error


async def _send_once(client: httpx.AsyncClient, request: dict, timeout_s: float) -> httpx.Response:
    async with asyncio.timeout(timeout_s):  # a limit on the whole attempt
        return await client.request(**request, timeout=timeout_s)
