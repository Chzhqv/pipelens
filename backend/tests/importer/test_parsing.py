"""M6: call resolution, LLM/HTTP patterns and entry points on small made-up projects."""

import pytest

from tests.importer.helpers import edge_set, facts_of, write_project


def external(graph) -> set[tuple[str, str]]:
    return {(c.library, c.api) for c in graph.external_calls}


def test_self_method_typed_variable_and_inheritance(tmp_path):
    source = """
class Base:
    def log(self): pass

class Bot(Base):
    def reply(self):
        self.think()
        self.log()

    def think(self): pass

def main():
    bot = Bot()
    bot.reply()
"""
    graph = facts_of(write_project(tmp_path, {"app.py": source}))
    assert edge_set(graph) == {
        ("app.main", "app.Bot.reply", "likely"),
        ("app.Bot.reply", "app.Bot.think", "exact"),
        ("app.Bot.reply", "app.Base.log", "likely"),
    }


def test_import_styles_and_src_layout(tmp_path):
    files = {
        "src/pkg/__init__.py": "",
        "src/pkg/a.py": "def one(): pass\ndef two(): pass\n",
        "src/pkg/b.py": (
            "import pkg.a\nimport pkg.a as alias\nfrom . import a\nfrom .a import two as second\n"
            "def main():\n    pkg.a.one()\n    alias.two()\n    a.one()\n    second()\n"
        ),
    }
    graph = facts_of(write_project(tmp_path, files))
    assert edge_set(graph) == {("pkg.b.main", "pkg.a.one", "exact"), ("pkg.b.main", "pkg.a.two", "exact")}


@pytest.mark.parametrize(
    ("setup", "call", "expected"),
    [
        ("from openai import AsyncOpenAI\nc = AsyncOpenAI()", "c.responses.create()", ("openai", "responses.create")),
        ("import openai", "openai.OpenAI().embeddings.create()", ("openai", "embeddings.create")),
        ("import anthropic as an", "an.AsyncAnthropic().messages.stream()", ("anthropic", "messages.stream")),
        ("from litellm import acompletion", "acompletion(model='x')", ("litellm", "acompletion")),
        ("import litellm", "litellm.embedding()", ("litellm", "embedding")),
        ("from langchain_openai import ChatOpenAI\nm = ChatOpenAI()", "m.invoke('hi')", ("langchain", "invoke")),
        ("from langchain.chains import LLMChain", "LLMChain().run('hi')", ("langchain", "run")),
        ("import httpx", "httpx.post('u')", ("httpx", "post")),
        ("import requests", "requests.Session().get('u')", ("requests", "get")),
    ],
)
def test_patterns(tmp_path, setup, call, expected):
    graph = facts_of(write_project(tmp_path, {"app.py": f"{setup}\ndef main():\n    {call}\n"}))
    assert external(graph) == {expected}


def test_clients_from_self_with_block_and_annotation(tmp_path):
    source = """
import httpx
from openai import OpenAI

class Bot:
    def __init__(self):
        self.client = OpenAI()

    def ask(self):
        self.client.chat.completions.create(model="m")

async def fetch():
    async with httpx.AsyncClient() as client:
        await client.request("post", "https://example.com")

def typed(client: OpenAI):
    client.responses.create(model="m2")
"""
    graph = facts_of(write_project(tmp_path, {"app.py": source}))
    assert external(graph) == {("openai", "chat.completions.create"), ("httpx", "request"), ("openai", "responses.create")}
    http = next(c for c in graph.external_calls if c.library == "httpx")
    assert http.kwargs == {"method": "POST", "url": "https://example.com"}


def test_only_called_getattr_is_treated_as_dispatch(tmp_path):
    source = """
import os

NAMES = ["start", "stop"]

def start(): pass
def stop(): pass

def read(args):
    return getattr(args, NAMES[0], None)

def literal(obj):
    getattr(obj, "start")()

def imported(x):
    getattr(os, x)()

class Bot:
    def on_hello(self): pass

    def run(self, event):
        method = getattr(self, event)
        method()

    KEYS = ["on_hello"]

def main():
    read(None)
    literal(None)
    imported("a")
    Bot().run("x")
"""
    graph = facts_of(write_project(tmp_path, {"app.py": source}))
    unknown = {(caller, callee) for caller, callee, confidence in edge_set(graph) if confidence == "unknown"}
    assert unknown == {("app.Bot.run", "app.Bot.on_hello")}


def test_langchain_prompt_template_is_not_a_model(tmp_path):
    source = "from langchain_core.prompts import ChatPromptTemplate\ndef main():\n    ChatPromptTemplate().invoke({})\n"
    assert facts_of(write_project(tmp_path, {"app.py": source})).external_calls == []


def test_unrelated_create_calls_are_not_llm_calls(tmp_path):
    source = "def main(db):\n    db.messages.create()\n    db.chat.completions.create()\n    get('x')\n"
    assert facts_of(write_project(tmp_path, {"app.py": source})).external_calls == []


def test_module_constants_resolved_and_secrets_left_out(tmp_path):
    source = """
import litellm
MODEL = "gpt-4o"

def main():
    litellm.completion(model=MODEL, api_key="sk-secret", max_tokens=5, auth_token="t")
"""
    graph = facts_of(write_project(tmp_path, {"app.py": source}))
    assert graph.external_calls[0].kwargs == {"max_tokens": "5", "model": "gpt-4o"}


def test_script_with_top_level_api_call(tmp_path):
    source = "import requests\nrequests.get('https://example.com')\n"
    graph = facts_of(write_project(tmp_path, {"job.py": source}))
    assert [f.id for f in graph.functions] == ["fn:job.<module>"]
    assert graph.external_calls[0].function == "fn:job.<module>"


def test_web_routes_and_commands_are_entry_points(tmp_path):
    files = {
        "web.py": "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/x')\ndef show(): pass\ndef other(): pass\n",
        "tool.py": "import typer\napp = typer.Typer()\n@app.command()\ndef run(): pass\n",
        "cache.py": "@store.get('k')\ndef not_a_route(): pass\n",
    }
    graph = facts_of(write_project(tmp_path, files))
    assert {r.function for r in graph.roots} == {"fn:web.show", "fn:tool.run"}
    assert {f.id for f in graph.functions} == {"fn:web.show", "fn:tool.run"}


def test_private_modules_are_not_roots(tmp_path):
    files = {"pkg/__init__.py": "", "pkg/_internal.py": "def helper(): pass\n", "pkg/api.py": "def use(): pass\n"}
    graph = facts_of(write_project(tmp_path, files))
    assert [f.id for f in graph.functions] == ["fn:pkg.api.use"]


def test_duplicate_definitions_get_distinct_ids(tmp_path):
    source = """
import requests
try:
    import fast
    def main():
        requests.get('a')
except ImportError:
    def main():
        requests.get('b')
"""
    graph = facts_of(write_project(tmp_path, {"app.py": source}))
    ids = [f.id for f in graph.functions] + [c.id for c in graph.external_calls]
    assert len(ids) == len(set(ids))


def test_analysed_code_is_never_run(tmp_path):
    marker = tmp_path / "ran"
    source = f"open({str(marker)!r}, 'w').write('x')\nraise SystemExit(1)\ndef main(): pass\n"
    graph = facts_of(write_project(tmp_path / "project", {"app.py": source}))
    assert [f.id for f in graph.functions] == ["fn:app.main"]
    assert not marker.exists()


def test_output_is_deterministic(tmp_path):
    project = write_project(tmp_path, {"b.py": "def main(): pass\n", "a.py": "import os\ndef main(): pass\n"})
    assert facts_of(project).to_json() == facts_of(project).to_json()


def test_importing_a_package_folder_resolves_its_absolute_imports(tmp_path):
    files = {
        "__init__.py": "",
        "a.py": "def one(): pass\n",
        "b.py": "from bot.a import one\nfrom .a import one as again\ndef main():\n    one()\n    again()\n",
    }
    graph = facts_of(write_project(tmp_path / "bot", files))
    assert edge_set(graph) == {("bot.b.main", "bot.a.one", "exact")}


def test_only_literal_message_texts_are_kept(tmp_path):
    source = """
import litellm

def main(question):
    litellm.completion(
        model="m",
        messages=[
            {"role": "system", "content": f"You are {question}"},
            {"role": "user", "content": "an example question"},
            {"role": "assistant", "content": "an example answer"},
            {"role": "user", "content": question},
        ],
    )
"""
    graph = facts_of(write_project(tmp_path, {"app.py": source}))
    assert graph.external_calls[0].kwargs == {"model": "m"}
