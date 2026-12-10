"""LLM and HTTP calls in TypeScript and JavaScript: tables, and the literal arguments of a call.

The parser turns a callee into a dotted name that starts with the package it was
imported from. For example

    import OpenAI from "openai";
    const client = new OpenAI();
    client.chat.completions.create({...})

becomes `openai.default.chat.completions.create` (`default` is the default import).
A `require("openai")` gives `openai` without `default`; a global like `fetch` is
`globalThis.fetch`. This file matches such names against plain tables.
"""

from __future__ import annotations

from collections.abc import Callable

from tree_sitter import Node

from pipelens.importer.facts import CallKind
from pipelens.importer.languages.base import CallTable, ClientPattern, Match, match_dotted

HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete", "head", "options", "request"})
AI_SDK_FUNCTIONS = ("generateText", "streamText", "generateObject", "streamObject", "embed", "embedMany")
SECRET_WORDS = ("key", "token", "secret", "password", "authorization", "credential")
MAX_VALUE_CHARS = 200
MAX_PROMPT_CHARS = 4_000
PROMPT_KEYS = frozenset({"system", "prompt", "input", "instructions"})  # kept longer: they prefill prompts
ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "b": "\b", "f": "\f", "v": "\v"}


def _one_of(*names: str) -> Callable[[str], bool]:
    return lambda cls: cls in names


def _is_langchain_chat(cls: str) -> bool:
    package, _, name = cls.rpartition(".")
    is_langchain = package.startswith(("@langchain/", "langchain"))
    return is_langchain and name.startswith("Chat") and not name.endswith(("Template", "History"))


CLIENT_PATTERNS = (
    ClientPattern(
        "openai",
        "llm_call",
        _one_of("openai.default", "openai.OpenAI", "openai.AzureOpenAI", "openai"),
        frozenset({"chat.completions.create", "responses.create", "embeddings.create"}),
    ),
    ClientPattern(
        "anthropic",
        "llm_call",
        _one_of("@anthropic-ai/sdk.default", "@anthropic-ai/sdk.Anthropic", "@anthropic-ai/sdk"),
        frozenset({"messages.create", "messages.stream"}),
    ),
    ClientPattern("langchain", "llm_call", _is_langchain_chat, frozenset({"invoke", "stream", "batch"})),
    ClientPattern("axios", "http_call", _one_of("axios.default.create", "axios.create"), HTTP_METHODS),
)

# Functions called directly: dotted name -> (library, kind)
FUNCTION_PATTERNS: dict[str, tuple[str, CallKind]] = {
    **{f"ai.{name}": ("ai", "llm_call") for name in AI_SDK_FUNCTIONS},
    "globalThis.fetch": ("fetch", "http_call"),
    "axios.default": ("axios", "http_call"),
    "axios": ("axios", "http_call"),
    **{f"axios.default.{method}": ("axios", "http_call") for method in HTTP_METHODS},
    **{f"axios.{method}": ("axios", "http_call") for method in HTTP_METHODS},
}

TABLE = CallTable(clients=CLIENT_PATTERNS, functions=FUNCTION_PATTERNS)

# An HTTP or WebSocket call to one of these hosts is an LLM call (as in the Rust adapter).
MODEL_HOSTS = ("api.openai.com", "api.anthropic.com", "openrouter.ai", "generativelanguage.googleapis.com")
WEBSOCKET_CLASSES = {"ws.default": "ws", "ws.WebSocket": "ws", "ws": "ws", "globalThis.WebSocket": "WebSocket"}


def match_call(dotted: str) -> Match | None:
    """Is this dotted callee name an LLM or HTTP call? `api` drops the "default." of a default import."""
    if dotted in ("axios", "axios.default"):  # axios(config)
        return Match("axios", "http_call", "request")
    if "." not in dotted:
        return None
    found = match_dotted(TABLE, dotted)
    if found is None:
        return None
    return Match(found.library, found.kind, found.api.removeprefix("default."))


def model_host(url: str) -> str | None:
    """The known model API host of a URL, or None."""
    rest = url.split("://", 1)[1] if "://" in url else ""
    host = rest.split("/", 1)[0].split("?", 1)[0].split(":", 1)[0].lower()
    for known in MODEL_HOSTS:
        if host == known or host.endswith("." + known):
            return known
    return None


def url_start(node: Node | None, constants: dict[str, str]) -> str | None:
    """The URL a call is made to, as far as it is written: a literal, or the text of a template
    string before its first ${...} (enough to read the host)."""
    if node is not None and node.type == "template_string":
        start = ""
        for child in node.named_children:
            if child.type == "template_substitution":
                break
            start += _text(child)
        return start
    return literal(node, constants, limit=MAX_PROMPT_CHARS)


def to_model_host(call: Node, match: Match, constants: dict[str, str]) -> Match:
    """An HTTP call whose URL is written with a known model API host is an LLM call to that host."""
    if match.kind != "http_call":
        return match
    args = arguments_of(call)
    first = args[0] if args else None
    if first is not None and first.type == "object":  # axios({ url: ... })
        first = dict(properties(first)).get("url")
    url = url_start(first, constants)
    host = model_host(url) if url else None
    return Match(match.library, "llm_call", host) if host else match


def match_websocket(call: Node, dotted: str, constants: dict[str, str]) -> Match | None:
    """`new WebSocket("wss://api.openai.com/...")` (global or from "ws"): an LLM call; other hosts are not counted."""
    library = WEBSOCKET_CLASSES.get(dotted)
    args = arguments_of(call)
    if library is None or not args:
        return None
    url = url_start(args[0], constants)
    host = model_host(url) if url else None
    return Match(library, "llm_call", host) if host else None


def websocket_kwargs(call: Node, constants: dict[str, str]) -> dict[str, str]:
    """The URL of a WebSocket, and the `model=` written in its query, when they are literals."""
    args = arguments_of(call)
    url = literal(args[0], constants) if args else None
    if url is None:
        return {}
    found = {"url": url}
    query = url.split("?", 1)[1] if "?" in url else ""
    for part in query.split("&"):
        key, _, value = part.partition("=")
        if key == "model" and value:
            found["model"] = value
    return dict(sorted(found.items()))


# --------------------------------------------------------------------------- literal arguments


def literal(node: Node | None, constants: dict[str, str], limit: int = MAX_VALUE_CHARS) -> str | None:
    """The value of a string, number, boolean or constant written in the code; None for anything else."""
    if node is None:
        return None
    kind = node.type
    if kind == "parenthesized_expression" and node.named_child_count == 1:
        return literal(node.named_children[0], constants, limit)
    if kind == "string":
        return string_value(node)[:limit]
    if kind == "template_string":
        if any(child.type == "template_substitution" for child in node.named_children):
            return None
        return _text(node)[1:-1][:limit]
    if kind in ("number", "true", "false"):
        return _text(node)[:limit]
    if kind == "identifier":
        return constants.get(_text(node))
    return None


def string_value(node: Node) -> str:
    """The text of a string literal, with simple escapes decoded."""
    parts: list[str] = []
    for child in node.named_children:
        if child.type == "string_fragment":
            parts.append(_text(child))
        elif child.type == "escape_sequence":
            escaped = _text(child)[1:]
            parts.append(ESCAPES.get(escaped, escaped if len(escaped) == 1 else "\\" + escaped))
    return "".join(parts)


def _text(node: Node) -> str:
    return (node.text or b"").decode("utf-8", errors="replace")


def arguments_of(call: Node) -> list[Node]:
    args = call.child_by_field_name("arguments")
    if args is None or args.type != "arguments":  # a tagged template has no argument list
        return []
    return [a for a in args.named_children if a.type != "comment"]


def properties(node: Node | None) -> list[tuple[str, Node]]:
    """(key, value) of an object literal; shorthand `{ text }` gives the identifier itself."""
    if node is None or node.type != "object":
        return []
    found: list[tuple[str, Node]] = []
    for child in node.named_children:
        if child.type == "pair":
            key, value = child.child_by_field_name("key"), child.child_by_field_name("value")
            if key is None or value is None:
                continue
            name = string_value(key) if key.type == "string" else _text(key)
            found.append((name, value))
        elif child.type == "shorthand_property_identifier":
            found.append((_text(child), child))
    return found


def literal_kwargs(call: Node, match: Match, constants: dict[str, str]) -> dict[str, str]:
    """Options written as literals, e.g. {"model": "gpt-4o-mini"}. Anything that looks like a secret is left out.

    The options are the first object argument. `model: openai("gpt-4o")` gives the model name;
    literal texts inside `messages: [...]` are reported as "system" and "prompt".
    """
    args = arguments_of(call)
    found: dict[str, str] = {}
    options = next((a for a in args if a.type == "object"), None)
    for key, value in properties(options):
        if _looks_secret(key):
            continue
        if key == "messages":
            found = {**_message_texts(value, constants), **found}
            continue
        if key == "model" and value.type == "call_expression":
            model_args = arguments_of(value)
            value = model_args[0] if model_args else value
        if value.type == "shorthand_property_identifier":
            text = constants.get(_text(value))
        else:
            text = literal(value, constants, MAX_PROMPT_CHARS if key in PROMPT_KEYS else MAX_VALUE_CHARS)
        if text is not None:
            found[key] = text
    if match.kind == "http_call":
        found.update(_http_target(args, match.api, found, constants))
    return dict(sorted(found.items()))


def _http_target(args: list[Node], api: str, options: dict[str, str], constants: dict[str, str]) -> dict[str, str]:
    """The method and URL of an HTTP call, when they are literals."""
    result: dict[str, str] = {}
    method = options.get("method")
    if api in HTTP_METHODS and api != "request":
        method = api
    result["method"] = (method or "GET").upper()
    if args and args[0].type != "object":
        url = literal(args[0], constants)
        if url:
            result["url"] = url
    return result


def _message_texts(node: Node, constants: dict[str, str]) -> dict[str, str]:
    """From a literal message list: the system text, and the last user text."""
    if node.type != "array":
        return {}
    texts: dict[str, str | None] = {}
    for message in node.named_children:
        fields = dict(properties(message))
        role = literal(fields.get("role"), constants)
        content = fields.get("content")
        if role is None or content is None:
            continue
        text = literal(content, constants, MAX_PROMPT_CHARS)
        if role in ("system", "developer"):
            texts.setdefault("system", text)
        elif role == "user":
            texts["prompt"] = text  # the last user message is the question
    return {key: value for key, value in texts.items() if value is not None}


def _looks_secret(name: str) -> bool:
    lowered = name.lower()
    return not lowered.endswith(("_tokens", "tokens")) and any(word in lowered for word in SECRET_WORDS)
