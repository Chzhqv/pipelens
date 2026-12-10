"""D3.2, D3.4, D3.5: TypeScript / JavaScript import, the mixed sample, guessed walkthroughs on both.

Nothing is installed or run: the importer only reads files. No model is called.

If a sample or the walk rules change on purpose, rewrite the snapshots with:
    cd backend && .venv/bin/python -m tests.importer.test_typescript
"""

import asyncio
import os
import subprocess
from pathlib import Path

import pytest

from pipelens.flow.schema import StepNode
from pipelens.importer.fetch import fetch_project
from pipelens.importer.languages.typescript.adapter import TypeScriptAdapter
from pipelens.importer.languages.typescript.manifests import load_jsonc, read_inside, script_targets
from pipelens.importer.make_runnable import NotRunnable, make_runnable
from pipelens.importer.name import SYSTEM_PROMPT, name_steps, system_prompt
from pipelens.importer.to_flow import to_flow
from pipelens.importer.tour import Tour, build_tour, list_starts
from tests.importer.helpers import REPO_ROOT, SUPPORT_BOT, facts_of, write_project

HERE = Path(__file__).parent
SUPPORT_BOT_TS = REPO_ROOT / "samples" / "support_bot_ts"
MIXED_APP = REPO_ROOT / "samples" / "mixed_app"
ROUTE = "fn:ts:src/server.ts:POST /tickets"
CLI_MAIN = "fn:ts:src/cli.ts:main"
MIXED_ROUTE = "fn:ts:server.ts:POST /tickets"
TOURS = {
    "support_bot_ts.route.tour.json": (SUPPORT_BOT_TS, ROUTE),
    "support_bot_ts.cli.tour.json": (SUPPORT_BOT_TS, CLI_MAIN),
    "mixed_app.route.tour.json": (MIXED_APP, MIXED_ROUTE),
}
NOT_RUNNABLE = "TypeScript code cannot run in pipelens yet. Only its LLM and HTTP calls can be made runnable."


async def _no_model(messages, model):
    raise RuntimeError("no model in tests")


def map_of(folder: Path):
    """The FactGraph and the map with plain names (one box per function), as an import without a key makes."""
    graph = facts_of(folder)
    steps = asyncio.run(name_steps(graph, llm=_no_model)).steps
    return graph, to_flow(graph, steps, "imp_test")


def tour_json(folder: Path, start: str) -> str:
    graph, flow = map_of(folder)
    return build_tour(graph, flow, start).model_dump_json(indent=2) + "\n"


def steps_by_symbol(flow) -> dict[str, StepNode]:
    return {node.source_refs[0].symbol: node for node in flow.nodes if isinstance(node, StepNode)}


# --------------------------------------------------------------------------- the samples


@pytest.mark.parametrize("folder", [SUPPORT_BOT_TS, MIXED_APP], ids=lambda f: f.name)
def test_facts_match_the_snapshot(folder):
    assert facts_of(folder).to_json() == (HERE / f"{folder.name}.facts.json").read_text()


@pytest.mark.parametrize("folder", [SUPPORT_BOT_TS, MIXED_APP], ids=lambda f: f.name)
def test_same_input_gives_the_same_bytes(folder):
    assert facts_of(folder).to_json() == facts_of(folder).to_json()
    first, second = map_of(folder)[1], map_of(folder)[1]
    assert first.model_dump_json() == second.model_dump_json()


def test_support_bot_ts_entry_points():
    roots = {r.function: r.reasons for r in facts_of(SUPPORT_BOT_TS).roots}
    assert roots == {CLI_MAIN: ["package.json script 'start'"], ROUTE: ["web route POST /tickets"]}


def test_support_bot_ts_llm_and_http_calls():
    calls = {(c.kind, c.library, c.api, c.file, c.kwargs.get("model")) for c in facts_of(SUPPORT_BOT_TS).external_calls}
    assert calls == {
        ("llm_call", "openai", "chat.completions.create", "src/classify.ts", "gpt-4o-mini"),
        ("llm_call", "ai", "generateText", "src/lib/answer.ts", "gpt-4o-mini"),
        ("http_call", "fetch", "fetch", "src/tools.ts", None),
    }
    for call in facts_of(SUPPORT_BOT_TS).external_calls:  # the reported line holds the call
        line = (SUPPORT_BOT_TS / call.file).read_text().splitlines()[call.line - 1]
        assert call.api.split(".")[-1] + "(" in line


def test_the_map_marks_the_calls_and_the_uncertain_dispatch():
    graph, flow = map_of(SUPPORT_BOT_TS)
    steps = steps_by_symbol(flow)
    assert steps["src/classify.ts:classifyTicket"].settings.kind == "llm_call"
    assert steps["src/classify.ts:classifyTicket"].settings.llm_hint["model"] == "gpt-4o-mini"
    assert steps["src/lib/answer.ts:buildReply"].settings.kind == "llm_call"
    assert steps["src/tools.ts:fetchOrderStatus"].settings.kind == "http_call"
    assert steps["src/server.ts:POST /tickets"].settings.kind == "entry"
    route = steps["src/router.ts:route"].id
    options = [(e.target, e.confidence) for e in flow.edges if e.source == route]
    handlers = [steps[f"src/handlers.ts:{name}"].id for name in ("handleBilling", "handleShipping", "handleOther")]
    assert options == [(h, "unknown") for h in handlers]
    assert {e.confidence for e in flow.edges if e.source != route} == {"exact"}


def test_steps_have_a_language_and_an_unresolved_count():
    _, flow = map_of(SUPPORT_BOT_TS)
    steps = steps_by_symbol(flow)
    assert {s.settings.language for s in steps.values()} == {"typescript", "javascript"}
    assert steps["src/orderId.cjs:findOrderId"].settings.language == "javascript"
    counts = {symbol: s.settings.unresolved_calls for symbol, s in steps.items() if s.settings.unresolved_calls}
    assert counts == {
        "src/classify.ts:normalise": 4,  # answer.trim().toLowerCase().replace(...) and .includes(...)
        "src/lib/answer.ts:buildReply": 2,  # .map(...) and .join(...) on a search result
        "src/lib/retrieve.ts:search": 7,
        "src/lib/retrieve.ts:overlap": 4,
        "src/server.ts:POST /tickets": 1,  # res.json
    }
    dumped = steps["src/bot.ts:handleTicket"].model_dump(mode="json")["settings"]
    assert dumped["language"] == "typescript" and "unresolved_calls" not in dumped  # 0 is left out


def test_unresolved_calls_draw_no_edge():
    graph = facts_of(SUPPORT_BOT_TS)
    for function in graph.functions:
        for site in function.calls:
            if site.via == "unresolved":
                assert site.targets == []
                assert not [e for e in graph.edges if e.caller == function.id and e.line == site.line and e.text == site.text]


def test_python_maps_have_no_language_field():
    _, flow = map_of(SUPPORT_BOT)
    assert '"language"' not in flow.model_dump_json() and '"unresolved_calls"' not in flow.model_dump_json()
    assert all(n.settings.language == "python" for n in flow.nodes if isinstance(n, StepNode))


def test_mixed_app_has_python_and_typescript_boxes():
    graph, flow = map_of(MIXED_APP)
    assert {r.function: r.reasons for r in graph.roots} == {
        "fn:orders_api.get_order": ["web route"],
        MIXED_ROUTE: ["web route POST /tickets"],
    }
    languages = {s.source_refs[0].symbol: s.settings.language for s in flow.nodes if isinstance(s, StepNode)}
    assert languages == {
        "bot.ts:handleTicket": "typescript",
        "bot.ts:orderStatus": "typescript",
        "orders_api.get_order": "python",
        "orders_api.lookup": "python",
        "server.ts:POST /tickets": "typescript",
    }
    assert {(c.library, c.function) for c in graph.external_calls} == {
        ("openai", "fn:ts:bot.ts:handleTicket"),
        ("fetch", "fn:ts:bot.ts:orderStatus"),
    }


def test_naming_prompt_is_language_neutral_only_with_other_languages():
    assert system_prompt(facts_of(SUPPORT_BOT)) == SYSTEM_PROMPT
    neutral = system_prompt(facts_of(SUPPORT_BOT_TS))
    assert "Python" not in neutral and "a map of a program" in neutral


# --------------------------------------------------------------------------- D3.4: guessed walkthroughs


@pytest.mark.parametrize("name", sorted(TOURS))
def test_tour_matches_the_snapshot(name):
    folder, start = TOURS[name]
    assert tour_json(folder, start) == (HERE / name).read_text()


@pytest.mark.parametrize("name", sorted(TOURS))
def test_every_stop_is_a_box_of_the_map(name):
    folder, start = TOURS[name]
    graph, flow = map_of(folder)
    tour = build_tour(graph, flow, start)
    boxes = {node.id for node in flow.nodes}
    edges = {edge.id for edge in flow.edges}
    assert tour.cut is None and len(tour.stops) > 3
    for stop in tour.stops:
        assert stop.node_id in boxes and (stop.from_node_id is None or stop.from_node_id in boxes)
        assert stop.edge_id is None or stop.edge_id in edges


def test_tours_show_the_api_calls_and_the_three_options():
    tour = Tour.model_validate_json((HERE / "support_bot_ts.route.tour.json").read_text())
    externals = [s.text for s in tour.stops if s.kind == "external"]
    assert any("openai" in t for t in externals) and any("ai, generateText" in t for t in externals)
    assert any("fetch" in t for t in externals)
    assert [s.option for s in tour.stops if s.option] == [(1, 3), (2, 3), (3, 3)]
    starts = [s.function for s in list_starts(*map_of(SUPPORT_BOT_TS))]
    assert starts[:2] == [CLI_MAIN, ROUTE]


def test_tour_py_is_not_changed_by_this_stage():
    if not (REPO_ROOT / ".git").exists():
        pytest.skip("not a git checkout")
    diff = subprocess.run(
        ["git", "diff", "--stat", "7c841df", "--", "backend/pipelens/importer/tour.py"],
        cwd=REPO_ROOT, capture_output=True, text=True,
    )
    if diff.returncode != 0:
        pytest.skip("the stage's base commit is not in this checkout")
    assert diff.stdout == ""


# --------------------------------------------------------------------------- resolving names


def test_commonjs_path_aliases_index_files_and_reexports(tmp_path):
    project = write_project(
        tmp_path / "p",
        {
            "package.json": '{"scripts": {"start": "node src/main.js"}}',
            "jsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"~/*": ["src/*"]}}}',
            "src/main.js": (
                'const util = require("./util");\n'
                'const { tidy } = require("./util");\n'
                'const run = require("./run");\n'
                'import { helper as h } from "~/lib";\n'
                'import { deep } from "./barrel.js";\n'
                "util.tidy(); tidy(); run(); h(); deep(); exports.other();\n"
            ),
            "src/util.js": "function tidy() {}\nmodule.exports = { tidy };\n",
            "src/run.js": "module.exports = function () {};\n",
            "src/lib/index.ts": 'export { helper } from "./helper";\n',
            "src/lib/helper.ts": "export function helper() {}\n",
            "src/barrel.ts": 'export * from "./deep/one";\n',
            "src/deep/one.ts": "export const deep = () => 1;\n",
        },
    )
    graph = facts_of(project)
    main = next(m for m in graph.modules if m.file == "src/main.js")
    assert [(s.text, s.via, s.targets) for s in main.entry_calls] == [
        ("util.tidy", "name", ["ts:src/util.js:tidy"]),
        ("tidy", "name", ["ts:src/util.js:tidy"]),
        ("run", "name", ["ts:src/run.js:module.exports"]),
        ("h", "name", ["ts:src/lib/helper.ts:helper"]),
        ("deep", "name", ["ts:src/deep/one.ts:deep"]),
        ("exports.other", "unresolved", []),
    ]
    roots = {r.function for r in graph.roots}
    assert roots == {
        "fn:ts:src/util.js:tidy",
        "fn:ts:src/run.js:module.exports",
        "fn:ts:src/lib/helper.ts:helper",
        "fn:ts:src/deep/one.ts:deep",
    }


def test_classes_this_new_typed_variables_and_inheritance(tmp_path):
    project = write_project(
        tmp_path / "p",
        {
            "bin.ts": "import { Bot } from './bot';\nnew Bot().noop();\nconst bot = new Bot();\nbot.reply('x');\n",
            "bot.ts": (
                "import { Base } from './base';\n"
                "export class Bot extends Base {\n"
                "  constructor() { super(); }\n"
                "  reply(t: string) { this.clean(t); this.shared(); }\n"
                "  clean(t: string) { return t; }\n"
                "}\n"
            ),
            "base.ts": "export class Base {\n  constructor() {}\n  shared() {}\n}\n",
            "package.json": '{"bin": {"bot": "bin.ts"}}',
        },
    )
    graph = facts_of(project)
    edges = {(e.caller.split(":")[-1], e.callee.split(":")[-1], e.confidence) for e in graph.edges}
    assert ("Bot.reply", "Bot.clean", "exact") in edges
    assert ("Bot.reply", "Base.shared", "likely") in edges  # inherited
    assert ("Bot.constructor", "Base.constructor", "exact") in edges  # super()
    bin_module = next(m for m in graph.modules if m.file == "bin.ts")
    assert [(s.text, s.via, s.targets) for s in bin_module.entry_calls] == [
        ("new Bot().noop", "unresolved", []),  # the outer call first, as in Python
        ("new Bot", "name", ["ts:bot.ts:Bot.constructor"]),
        ("new Bot", "name", ["ts:bot.ts:Bot.constructor"]),
        ("bot.reply", "typed", ["ts:bot.ts:Bot.reply"]),
    ]
    assert next(c for c in graph.classes if c.qualname == "Bot").bases == ["ts:base.ts:Base"]


def test_llm_and_http_libraries(tmp_path):
    project = write_project(
        tmp_path / "p",
        {
            "calls.ts": (
                'import Anthropic from "@anthropic-ai/sdk";\n'
                'import axios from "axios";\n'
                'import { ChatOpenAI } from "@langchain/openai";\n'
                'import { streamText } from "ai";\n'
                "const OpenAI = require('openai');\n"
                "const api = axios.create({ baseURL: 'https://x.test' });\n"
                "export async function all(client: Anthropic) {\n"
                "  await client.messages.create({ model: 'claude-haiku-5-5', max_tokens: 10, apiKey: process.env.KEY });\n"
                "  await axios.post('https://x.test/a', {});\n"
                "  await api.get('/b');\n"
                "  await new ChatOpenAI({ model: 'gpt-4o' }).invoke('hi');\n"
                "  await new OpenAI().embeddings.create({ model: 'text-embedding-3-small', input: 'x' });\n"
                "  streamText({ model: 'm', prompt: 'p' });\n"
                "  await fetch('https://x.test/c', { method: 'post' });\n"
                "}\n"
            ),
        },
    )
    calls = [(c.library, c.api, c.kwargs) for c in facts_of(project).external_calls]
    assert calls == [
        ("anthropic", "messages.create", {"max_tokens": "10", "model": "claude-haiku-5-5"}),  # no apiKey
        ("axios", "post", {"method": "POST", "url": "https://x.test/a"}),
        ("axios", "get", {"method": "GET", "url": "/b"}),
        ("langchain", "invoke", {}),
        ("openai", "embeddings.create", {"input": "x", "model": "text-embedding-3-small"}),
        ("ai", "streamText", {"model": "m", "prompt": "p"}),
        ("fetch", "fetch", {"method": "POST", "url": "https://x.test/c"}),
    ]


def test_langchain_typed_client(tmp_path):
    project = write_project(
        tmp_path / "p",
        {"lc.ts": 'import { ChatAnthropic } from "@langchain/anthropic";\nconst m = new ChatAnthropic();\nexport const ask = () => m.invoke("hi");\n'},
    )
    assert [(c.library, c.api) for c in facts_of(project).external_calls] == [("langchain", "invoke")]


# --------------------------------------------------------------------------- entry points of frameworks


def roots_of(files: dict[str, str], tmp_path) -> dict[str, list[str]]:
    return {r.function.split(":", 2)[2]: r.reasons for r in facts_of(write_project(tmp_path / "p", files)).roots}


def test_express_and_router_routes(tmp_path):
    files = {
        "app.js": (
            "const express = require('express');\n"
            "const { list } = require('./users');\n"
            "const app = express();\n"
            "const router = express.Router();\n"
            "app.get('/users', list);\n"
            "router.delete('/users/:id', function remove(req, res) { res.end(); });\n"
            "app.use(router);\n"
        ),
        "users.js": "exports.list = (req, res) => res.json([]);\n",
    }
    assert roots_of(files, tmp_path) == {
        "app.js:DELETE /users/:id": ["web route DELETE /users/:id"],
        "users.js:list": ["web route GET /users"],
    }


def test_fastify_route(tmp_path):
    files = {
        "server.ts": (
            "import Fastify from 'fastify';\n"
            "const app = Fastify();\n"
            "async function hello() { return 'hi'; }\n"
            "app.route({ method: 'GET', url: '/hello', handler: hello });\n"
        )
    }
    assert roots_of(files, tmp_path) == {"server.ts:hello": ["web route GET /hello"]}


def test_nestjs_controller(tmp_path):
    files = {
        "cats.controller.ts": (
            "import { Controller, Get, Post } from '@nestjs/common';\n"
            "@Controller('cats')\n"
            "export class CatsController {\n"
            "  @Get(':id')\n  findOne() { return this.helper(); }\n"
            "  @Post()\n  create() {}\n"
            "  helper() {}\n"
            "}\n"
        )
    }
    assert roots_of(files, tmp_path) == {
        "cats.controller.ts:CatsController.findOne": ["web route GET /cats/:id"],
        "cats.controller.ts:CatsController.create": ["web route POST /cats"],
    }


def test_nextjs_routes_pages_api_and_server_actions(tmp_path):
    files = {
        "app/api/(group)/chat/route.ts": "export async function POST(req: Request) {}\nfunction local() {}\n",
        "pages/api/hello.ts": "export default function handler(req, res) {}\n",
        "pages/api/index.js": "export default (req, res) => {}\n",
        "app/actions.ts": "'use server';\nexport async function save() {}\n",
        "app/form.tsx": "export async function act() {\n  'use server';\n}\nexport function Form() { return <form action={act} />; }\n",
    }
    assert roots_of(files, tmp_path) == {
        "app/actions.ts:save": ["server action ('use server')"],
        "app/api/(group)/chat/route.ts:POST": ["web route POST /api/chat"],
        "app/form.tsx:act": ["server action ('use server')"],
        "pages/api/hello.ts:handler": ["web route /api/hello"],
        "pages/api/index.js:default": ["web route /api"],
    }


def test_package_json_bin_main_and_built_paths(tmp_path):
    files = {
        "package.json": '{"main": "dist/index.js", "bin": {"tool": "./dist/cli.js"}, "scripts": {"go": "node dist/gone.js"}}',
        "tsconfig.json": '{"compilerOptions": {"outDir": "dist", "rootDir": "src"}}',
        "src/index.ts": "export function lib() {}\nlib();\n",
        "src/cli.ts": "function run() {}\nrun();\n",
    }
    project = write_project(tmp_path / "p", files)
    graph = facts_of(project)
    assert {r.function: r.reasons for r in graph.roots} == {
        "fn:ts:src/cli.ts:run": ["package.json bin 'tool'"],
        "fn:ts:src/index.ts:lib": ["package.json main"],
    }
    assert [(w.file, w.message) for w in graph.warnings] == [
        ("package.json", "package.json script 'go' runs dist/gone.js, which is not a source file of the project; not used as an entry point.")
    ]


def test_script_commands():
    assert script_targets("tsx watch src/a.ts") == ["src/a.ts"]
    assert script_targets("node -r dotenv/config ./bin/x.js --port 3") == ["./bin/x.js"]
    assert script_targets("tsc && node dist/a.js") == ["dist/a.js"]
    assert script_targets("next dev") == [] and script_targets("eslint .") == []


# --------------------------------------------------------------------------- files: skips, errors, escapes


def test_skip_rules(tmp_path):
    long_line = "var a = " + "1+" * 400 + "1;\n"
    files = {
        "src/app.ts": "export function app() {}\n",
        "src/types.d.ts": "declare const x: number;\n",
        "src/vendor.min.js": "var a=1;\n",
        "src/gen.ts": "// @generated by a tool\nexport function gen() {}\n",
        "src/auto.js": "/* This file is auto-generated. */\n",
        "src/packed.js": long_line,
        "src/app.test.ts": "test('x', () => {});\n",
        "src/app.spec.js": "it('x', () => {});\n",
        "src/__tests__/a.ts": "export function t() {}\n",
        **{f"{d}/x.js": "function x() {}\n" for d in TypeScriptAdapter.skip_dirs},
    }
    project = write_project(tmp_path / "p", files)
    fetched = fetch_project(str(project), tmp_path / "imports", "imp_1")
    assert fetched.files == ["src/app.ts"]
    assert [(w.file, w.message) for w in fetched.warnings] == [
        ("src/auto.js", "Skipped: generated file."),
        ("src/gen.ts", "Skipped: generated file."),
        ("src/packed.js", "Skipped: minified file (very long lines)."),
        ("src/types.d.ts", "Skipped: type declarations only (.d.ts)."),
        ("src/vendor.min.js", "Skipped: minified file."),
    ]
    with_tests = fetch_project(str(project), tmp_path / "imports", "imp_2", include_tests=True)
    assert {"src/app.test.ts", "src/app.spec.js", "src/__tests__/a.ts"} <= set(with_tests.files)


def test_a_file_with_parse_errors_keeps_the_rest(tmp_path):
    project = write_project(
        tmp_path / "p",
        {"a.ts": "export function good() { other(); }\nfunction (( broken {\nexport function other() {}\n"},
    )
    graph = facts_of(project)
    assert [(w.code, w.file) for w in graph.warnings] == [("syntax_error", "a.ts")]
    assert {f.qualname for f in graph.functions} >= {"good"}


def test_imports_never_leave_the_project(tmp_path):
    outside = write_project(tmp_path / "outside", {"secret.ts": "export function secret() {}\n", "base.json": "{}"})
    project = write_project(
        tmp_path / "p",
        {
            "tsconfig.json": '{"extends": "../outside/base.json", "compilerOptions": {"baseUrl": ".", "paths": {"@x/*": ["../outside/*"]}}}',
            "a.ts": (
                'import { secret } from "../outside/secret";\n'
                'import { secret as s2 } from "@x/secret";\n'
                f'import {{ secret as s3 }} from "{outside / "secret"}";\n'
                "export function a() { secret(); s2(); s3(); }\n"
            ),
        },
    )
    graph = facts_of(project)
    (a,) = graph.functions
    assert [(s.via, s.targets) for s in a.calls] == [("unresolved", [])] * 3
    assert {f.file for f in graph.functions} == {"a.ts"}
    assert [(w.file, w.message) for w in graph.warnings] == [
        ("tsconfig.json", "tsconfig 'extends' points outside the project or to a missing file (../outside/base.json); not read.")
    ]


@pytest.mark.skipif(not hasattr(os, "symlink"), reason="needs symlinks")
def test_symlinks_are_not_followed(tmp_path):
    outside = write_project(tmp_path / "outside", {"evil.ts": "export function evil() {}\n", "package.json": '{"main": "evil.ts"}'})
    project = write_project(tmp_path / "p", {"a.ts": 'import { evil } from "./evil";\nexport function a() { evil(); }\n'})
    (project / "evil.ts").symlink_to(outside / "evil.ts")
    (project / "package.json").symlink_to(outside / "package.json")
    (project / "linked").symlink_to(outside, target_is_directory=True)
    fetched = fetch_project(str(project), tmp_path / "imports", "imp_1")
    assert fetched.files == ["a.ts"]
    assert read_inside(project, "package.json") is None
    assert read_inside(project, "linked/evil.ts") is None
    assert read_inside(project, "../outside/package.json") is None
    assert read_inside(project, str(outside / "package.json")) is None
    (a,) = facts_of(project).functions
    assert [(s.via, s.targets) for s in a.calls] == [("unresolved", [])]


def test_jsonc():
    assert load_jsonc('{\n // c\n "a": "http://x", /* b */ "b": [1, 2,],\n}') == {"a": "http://x", "b": [1, 2]}


# --------------------------------------------------------------------------- make runnable


def test_make_runnable_takes_llm_and_http_steps_and_refuses_ts_functions():
    graph, flow = map_of(SUPPORT_BOT_TS)
    steps = steps_by_symbol(flow)
    made = make_runnable(flow, graph, [steps["src/classify.ts:classifyTicket"].id, steps["src/tools.ts:fetchOrderStatus"].id])
    assert [n.type for n in made.nodes] == ["input", "prompt", "llm", "http", "output"]
    reply = make_runnable(flow, graph, [steps["src/lib/answer.ts:buildReply"].id])
    assert next(n for n in reply.nodes if n.type == "llm").settings.max_tokens == 300  # maxTokens in the code
    with pytest.raises(NotRunnable, match="^" + NOT_RUNNABLE.replace(".", r"\.") + "$"):
        make_runnable(flow, graph, [steps["src/bot.ts:handleTicket"].id])
    with pytest.raises(NotRunnable, match="^JavaScript code cannot run"):
        make_runnable(flow, graph, [steps["src/orderId.cjs:findOrderId"].id])


def test_make_runnable_api_refuses_with_422_and_import_view_says_the_language(client):
    from tests.importer.test_api import result_of, start

    done = result_of(client, start(client, path=str(SUPPORT_BOT_TS)))
    assert done["status"] == "done" and done["language"] == "typescript"
    steps = {n["source_refs"][0]["symbol"]: n["id"] for n in done["flow"]["nodes"]}
    url = f"/api/imports/{done['id']}/make-runnable"
    refused = client.post(url, json={"step_ids": [steps["src/bot.ts:handleTicket"]]})
    assert (refused.status_code, refused.json()["detail"]) == (422, NOT_RUNNABLE)
    allowed = client.post(url, json={"step_ids": [steps["src/classify.ts:classifyTicket"]]})
    assert allowed.status_code == 201
    mixed = result_of(client, start(client, path=str(MIXED_APP)))
    assert mixed["language"] == "mixed"  # Python and TypeScript
    python = result_of(client, start(client, path=str(SUPPORT_BOT)))
    assert "language" not in python


def test_a_typescript_map_refuses_npm_start(client):
    # Stage 4 records TypeScript maps, but only through node itself (not npm, tsx, ...)
    from tests.importer.test_api import result_of, start

    done = result_of(client, start(client, path=str(SUPPORT_BOT_TS)))
    body = {"command": "npm start", "confirm_runs_code": True}
    refused = client.post(f"/api/imports/{done['id']}/recordings", json=body)
    assert (refused.status_code, refused.json()["detail"]) == (
        422, "pipelens cannot record through npm. Start it with node directly, for example: node src/cli.ts"
    )
    assert client.get(f"/api/imports/{done['id']}/recordings").json() == []


def test_import_view_language_values():
    from pipelens.api.imports import map_language

    def flow_of(*languages):
        graph, flow = map_of(SUPPORT_BOT)
        for node, language in zip([n for n in flow.nodes if isinstance(n, StepNode)], languages):
            node.settings.language = language
        return flow

    assert map_language(None) is None
    assert map_language(map_of(SUPPORT_BOT)[1]) is None
    assert map_language(map_of(SUPPORT_BOT_TS)[1]) == "typescript"  # with one JavaScript file
    assert map_language(flow_of(*["javascript"] * 20)) == "javascript"
    assert map_language(flow_of("rust", *["typescript"] * 20)) == "rust+typescript"
    assert map_language(flow_of("rust")) == "mixed"  # the other steps stay Python


# --------------------------------------------------------------------------- snapshots


FRONTEND_MAP = REPO_ROOT / "frontend" / "src" / "importer" / "fixtures" / "support_bot_ts.map.json"


def frontend_map_json() -> str:
    graph = facts_of(SUPPORT_BOT_TS)
    flow = to_flow(graph, asyncio.run(name_steps(graph, llm=_no_model)).steps, "imp_ts")
    return flow.model_dump_json(indent=2) + "\n"


def test_the_frontend_fixture_is_this_map():
    """The frontend tests show the badge and the count on this map."""
    assert FRONTEND_MAP.read_text() == frontend_map_json()


def write_snapshots() -> None:
    FRONTEND_MAP.parent.mkdir(parents=True, exist_ok=True)
    FRONTEND_MAP.write_text(frontend_map_json())
    for folder in (SUPPORT_BOT_TS, MIXED_APP):
        (HERE / f"{folder.name}.facts.json").write_text(facts_of(folder).to_json())
    for name, (folder, start) in TOURS.items():
        (HERE / name).write_text(tour_json(folder, start))


if __name__ == "__main__":
    write_snapshots()
