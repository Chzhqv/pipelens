"""LLM and HTTP calls in Rust code.

Each crate below was checked on crates.io (it exists) and in its README / docs.rs pages
(the call shapes), on 2026-12-10:

- async-openai 0.43: `Client::new()` / `Client::with_config(..)`, then `client.chat().create(..)`,
  `.responses().create(..)`, `.embeddings().create(..)`, `.completions().create(..)` (+ `_stream`, `_byot`).
- openai-api-rs 10.0: `OpenAIClient::builder()...build()`, then `client.chat_completion(..)`, ...
- anthropic-sdk 0.1: `Client::new().auth(..).model(..)...build()`, then `request.execute(..)`.
- genai 0.7: `Client::default()` / `Client::builder()...build()`, then `client.exec_chat(..)`, ...
- ollama-rs 0.3: `Ollama::default()` / `Ollama::new(..)`, then `ollama.generate(..)`, `.send_chat_messages(..)`, ...
- reqwest 0.13 and ureq 3.6 for HTTP.

rig-core (0.47) exists, but its calls go through provider-specific agent and model builders
(`.agent(..).build().prompt(..)`) whose method names are too common to match safely: not detected.

A call to a known model API host with an HTTP client is an LLM call (plan decision 8).
"""

from __future__ import annotations

from pipelens.importer.languages.base import CallTable, ClientPattern


def _is(*names: str):
    allowed = frozenset(names)
    return lambda dotted: dotted in allowed


HTTP_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head"})

TABLE = CallTable(
    clients=(
        ClientPattern(
            "async-openai",
            "llm_call",
            _is("async_openai.Client"),
            frozenset(
                f"{group}.{method}"
                for group in ("chat", "responses", "embeddings", "completions")
                for method in ("create", "create_stream", "create_byot", "create_stream_byot")
            ),
        ),
        ClientPattern(
            "openai-api-rs",
            "llm_call",
            _is("openai_api_rs.v1.api.OpenAIClient"),
            frozenset(
                {"chat_completion", "chat_completion_stream", "completion", "embedding", "create_response", "create_response_stream"}
            ),
        ),
        ClientPattern("anthropic-sdk", "llm_call", _is("anthropic_sdk.Client"), frozenset({"execute"})),
        ClientPattern(
            "genai",
            "llm_call",
            _is("genai.Client"),
            frozenset({"exec_chat", "exec_chat_stream", "embed", "embed_batch", "exec_embed"}),
        ),
        ClientPattern(
            "ollama-rs",
            "llm_call",
            _is("ollama_rs.Ollama"),
            frozenset(
                {
                    "generate",
                    "generate_stream",
                    "generate_embeddings",
                    "send_chat_messages",
                    "send_chat_messages_stream",
                    "send_chat_messages_with_history",
                    "send_chat_messages_with_history_stream",
                }
            ),
        ),
        ClientPattern(
            "reqwest", "http_call", _is("reqwest.Client", "reqwest.blocking.Client"), HTTP_METHODS | {"request"}
        ),
        ClientPattern("ureq", "http_call", _is("ureq.Agent"), HTTP_METHODS),
    ),
    functions={
        "reqwest.get": ("reqwest", "http_call"),
        "reqwest.blocking.get": ("reqwest", "http_call"),
        **{f"ureq.{method}": ("ureq", "http_call") for method in sorted(HTTP_METHODS)},
    },
)

# How a client value is made: `Type::new()` and friends, or a builder chain ending in `.build()`.
CONSTRUCTORS = frozenset({"new", "default", "with_config", "from_env", "new_with_defaults", "try_new", "from_url"})

MODEL_HOSTS = ("api.openai.com", "api.anthropic.com", "openrouter.ai", "generativelanguage.googleapis.com")


def model_host(url: str) -> str | None:
    """The known model API host in a URL, or None."""
    rest = url.split("://", 1)[1] if "://" in url else url
    host = rest.split("/", 1)[0].split(":", 1)[0].lower()
    for known in MODEL_HOSTS:
        if host == known or host.endswith("." + known):
            return known
    return None
