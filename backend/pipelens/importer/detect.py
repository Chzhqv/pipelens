"""Step 4: recognise calls to LLM and HTTP libraries.

The parser works out the full dotted name of each callee, replacing import
aliases and variables with what they stand for. For example

    client = OpenAI()
    client.chat.completions.create(...)

becomes `openai.OpenAI.chat.completions.create`. This file matches such names
against plain tables, so adding a library means adding a row.
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import dataclass

from pipelens.importer.facts import CallKind

HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete", "head", "options", "request", "stream"})
SECRET_WORDS = ("key", "token", "secret", "password", "authorization", "credential")
MAX_VALUE_CHARS = 200
MAX_PROMPT_CHARS = 4_000
PROMPT_KEYS = frozenset({"system", "prompt", "input", "instructions"})  # kept longer: they prefill prompts


@dataclass(frozen=True)
class ClientPattern:
    """A method called on an object made by a client class."""

    library: str
    kind: CallKind
    is_client: Callable[[str], bool]  # takes the dotted class name
    methods: frozenset[str]


@dataclass(frozen=True)
class Match:
    library: str
    kind: CallKind
    api: str


def _one_of(*names: str) -> Callable[[str], bool]:
    return lambda cls: cls in names


def _is_langchain_chat(cls: str) -> bool:
    name = cls.rsplit(".", 1)[-1]  # ChatPromptTemplate and friends are not models
    return cls.startswith("langchain") and name.startswith("Chat") and not name.endswith(("Template", "History"))


def _is_langchain_chain(cls: str) -> bool:
    return cls.startswith("langchain") and cls.rsplit(".", 1)[-1] == "LLMChain"


CLIENT_PATTERNS = [
    ClientPattern(
        "openai",
        "llm_call",
        _one_of("openai.OpenAI", "openai.AsyncOpenAI", "openai.AzureOpenAI", "openai.AsyncAzureOpenAI"),
        frozenset({"chat.completions.create", "responses.create", "embeddings.create"}),
    ),
    ClientPattern(
        "anthropic",
        "llm_call",
        _one_of("anthropic.Anthropic", "anthropic.AsyncAnthropic"),
        frozenset({"messages.create", "messages.stream"}),
    ),
    ClientPattern("langchain", "llm_call", _is_langchain_chat, frozenset({"invoke", "ainvoke", "stream", "astream"})),
    ClientPattern("langchain", "llm_call", _is_langchain_chain, frozenset({"run", "arun", "invoke", "ainvoke"})),
    ClientPattern("httpx", "http_call", _one_of("httpx.Client", "httpx.AsyncClient"), HTTP_METHODS),
    ClientPattern("requests", "http_call", _one_of("requests.Session", "requests.session"), HTTP_METHODS),
]

# Functions called directly on the library: dotted name -> (library, kind)
FUNCTION_PATTERNS: dict[str, tuple[str, CallKind]] = {
    **{f"litellm.{name}": ("litellm", "llm_call") for name in ("completion", "acompletion", "embedding", "aembedding")},
    **{f"{lib}.{name}": (lib, "http_call") for lib in ("requests", "httpx") for name in HTTP_METHODS},
}


def match_call(dotted: str) -> Match | None:
    """Is this dotted callee name an LLM or HTTP call?"""
    if dotted in FUNCTION_PATTERNS:
        library, kind = FUNCTION_PATTERNS[dotted]
        return Match(library, kind, dotted.split(".", 1)[1])
    parts = dotted.split(".")
    for split in range(1, len(parts)):
        cls, method = ".".join(parts[:split]), ".".join(parts[split:])
        for pattern in CLIENT_PATTERNS:
            if method in pattern.methods and pattern.is_client(cls):
                return Match(pattern.library, pattern.kind, method)
    return None


def literal_kwargs(call: ast.Call, match: Match, constants: dict[str, str]) -> dict[str, str]:
    """Arguments written as literals (or module constants), e.g. model="gpt-4o-mini".

    Literal texts inside `messages=[...]` are reported as "system" and "prompt".
    Anything that looks like a secret is left out.
    """
    found: dict[str, str] = {}
    for keyword in call.keywords:
        if keyword.arg is None or _looks_secret(keyword.arg):  # arg is None for **kwargs
            continue
        if keyword.arg == "messages":
            found = {**_message_texts(keyword.value, constants), **found}
            continue
        limit = MAX_PROMPT_CHARS if keyword.arg in PROMPT_KEYS else MAX_VALUE_CHARS
        value = _literal(keyword.value, constants, limit)
        if value is not None:
            found[keyword.arg] = value
    if match.kind == "http_call":
        found.update(_http_target(call, match.api, constants))
    return dict(sorted(found.items()))


def _message_texts(node: ast.expr, constants: dict[str, str]) -> dict[str, str]:
    """From a literal chat message list: the system text, and the last user text.

    A text is left out if it is built at run time (a variable, f-string, `+`).
    """
    if not isinstance(node, ast.List):
        return {}
    texts: dict[str, str | None] = {}
    for message in node.elts:
        if not isinstance(message, ast.Dict):
            continue
        fields = {k.value: v for k, v in zip(message.keys, message.values) if isinstance(k, ast.Constant)}
        role = fields.get("role")
        content = fields.get("content")
        if not isinstance(role, ast.Constant) or content is None:
            continue
        text = _literal(content, constants, MAX_PROMPT_CHARS)
        if role.value in ("system", "developer"):
            texts.setdefault("system", text)
        elif role.value == "user":
            texts["prompt"] = text  # the last user message is the question
    return {key: value for key, value in texts.items() if value is not None}


def _looks_secret(name: str) -> bool:
    name = name.lower()
    return not name.endswith("_tokens") and any(word in name for word in SECRET_WORDS)


def _http_target(call: ast.Call, api: str, constants: dict[str, str]) -> dict[str, str]:
    """The method and URL of an HTTP call, when they are literals."""
    args = list(call.args)
    result: dict[str, str] = {}
    if api in ("request", "stream"):  # request("GET", url)
        if args:
            method = _literal(args.pop(0), constants)
            if method:
                result["method"] = method.upper()
    else:
        result["method"] = api.upper()
    if args:
        url = _literal(args[0], constants)
        if url:
            result["url"] = url
    return result


def _literal(node: ast.expr, constants: dict[str, str], limit: int = MAX_VALUE_CHARS) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, (str, int, float, bool)):
        return str(node.value)[:limit]
    if isinstance(node, ast.Name):
        return constants.get(node.id)
    return None
