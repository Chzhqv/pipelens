"""Gaps found by the stage 3 trial on real projects (D3.7), each with a small fixture of its own.

1. Functions written inline in a top-level call (`tool({ execute })`, `server.on("x", cb)`) belong to
   the file's top-level code.
2. `new Foo(...).method()` calls Foo's own method.
3. An HTTP or WebSocket call to a known model API host is an LLM call.
4. Rust: `self.method()` inside a macro's arguments (`try_join!(self.a(), self.b())`) is followed.
5. Rust: the enum or struct a pattern names (`Some` in `if let Some(x)`) is not a bound name, and
   `S { x }` binds `x`.
6. A project function handed to a call by name gets a likely arrow ("is handed to").

Nothing is installed or run: the importer only reads files.
"""

from tests.importer.helpers import edge_set, facts_of, write_project


def test_functions_written_in_top_level_calls_belong_to_top_level_code(tmp_path):
    project = write_project(
        tmp_path / "p",
        {
            "tools.ts": (
                'import { tool } from "ai";\n'
                'import { lookup } from "./lookup";\n'
                "export const weather = tool({\n"
                '  description: "Weather for a city",\n'
                "  execute: async ({ city }: { city: string }) => {\n"
                "    await lookup(city);\n"
                '    return fetch("https://weather.example.com/now?city=" + city);\n'
                "  },\n"
                "});\n"
            ),
            "lookup.ts": "export async function lookup(city: string) {\n  return city.trim();\n}\n",
            "server.ts": (
                'import { WebSocketServer } from "ws";\n'
                'import { onCall } from "./calls";\n'
                'import { lookup } from "./lookup";\n'
                "const wss = new WebSocketServer({ port: 8080 });\n"
                'wss.on("connection", (socket: unknown) => {\n'
                "  onCall(socket);\n"
                "});\n"
                'wss.on("close", (lookup: () => void) => lookup());\n'
            ),
            "calls.ts": "export function onCall(socket: unknown) {\n  return socket;\n}\n",
            "helpers.ts": 'export const ping = () => fetch("https://status.example.com");\n',
            "package.json": '{"main": "server.ts"}',
        },
    )
    graph = facts_of(project)
    roots = {r.function: r.reasons for r in graph.roots}
    assert roots["fn:ts:tools.ts:<module>"] == ["top-level API call"]
    assert roots["fn:ts:calls.ts:onCall"] == ["package.json main"]  # called in a callback of the run file
    assert ("ts:tools.ts:<module>", "ts:lookup.ts:lookup", "exact") in edge_set(graph)
    calls = {(c.function, c.library, c.kind, c.line) for c in graph.external_calls}
    assert ("fn:ts:tools.ts:<module>", "fetch", "http_call", 7) in calls
    # A callback parameter shadows the import of the same name: no arrow, never a guess.
    server = next(m for m in graph.modules if m.file == "server.ts")
    assert [(s.text, s.via, s.targets) for s in server.entry_calls if s.text == "lookup"] == [("lookup", "unresolved", [])]
    # A function bound to a name stays a function of its own (and is not reached here).
    assert all(f.file != "helpers.ts" for f in graph.functions)


def test_method_called_on_a_new_instance(tmp_path):
    project = write_project(
        tmp_path / "p",
        {
            "errors.ts": (
                "export class Base {\n  shared() {\n    return 1;\n  }\n}\n"
                "export class Reply extends Base {\n"
                "  constructor(public code: string) {\n    super();\n  }\n"
                "  send() {\n    return this.code;\n  }\n"
                "}\n"
            ),
            "route.ts": (
                'import { Reply } from "./errors";\n'
                'import * as errors from "./errors";\n'
                "export function handle() {\n"
                '  new Reply("bad").send();\n'
                '  new errors.Reply("worse").send();\n'
                '  new Reply("x").missing();\n'
                '  new Reply("y").shared();\n'
                "}\n"
            ),
        },
    )
    # No entry point in this project: every public function is shown.
    graph = facts_of(project)
    handle = next(f for f in graph.functions if f.qualname == "handle")
    sites = [(s.text, s.via, s.targets) for s in handle.calls]
    assert ('new Reply("bad").send', "name", ["ts:errors.ts:Reply.send"]) in sites
    assert ('new errors.Reply("worse").send', "name", ["ts:errors.ts:Reply.send"]) in sites
    assert ('new Reply("x").missing', "unresolved", []) in sites  # Reply has no such method
    assert ('new Reply("y").shared', "unresolved", []) in sites  # inherited: not followed in this shape
    assert ("ts:route.ts:handle", "ts:errors.ts:Reply.send", "exact") in edge_set(graph)


def test_calls_to_model_api_hosts_are_llm_calls(tmp_path):
    project = write_project(
        tmp_path / "p",
        {
            "calls.ts": (
                'import axios from "axios";\n'
                'import WebSocket from "ws";\n'
                "export async function run(path: string) {\n"
                '  await fetch("https://api.openai.com/v1/chat/completions", { method: "POST" });\n'
                "  await fetch(`https://api.anthropic.com/v1/${path}`);\n"
                '  await axios.post("https://openrouter.ai/api/v1/chat/completions", {});\n'
                '  await fetch("https://example.com/orders");\n'
                '  const live = new WebSocket("wss://api.openai.com/v1/realtime?model=gpt-4o-realtime-preview");\n'
                '  const other = new WebSocket("wss://chat.example.com/socket");\n'
                "  return [live, other];\n"
                "}\n"
            ),
        },
    )
    graph = facts_of(project)
    calls = [(c.line, c.kind, c.library, c.api, c.kwargs) for c in graph.external_calls]
    assert calls == [
        (4, "llm_call", "fetch", "api.openai.com",
         {"method": "POST", "url": "https://api.openai.com/v1/chat/completions"}),
        (5, "llm_call", "fetch", "api.anthropic.com", {"method": "GET"}),
        (6, "llm_call", "axios", "openrouter.ai", {"method": "POST", "url": "https://openrouter.ai/api/v1/chat/completions"}),
        (7, "http_call", "fetch", "fetch", {"method": "GET", "url": "https://example.com/orders"}),
        (8, "llm_call", "ws", "api.openai.com",
         {"model": "gpt-4o-realtime-preview", "url": "wss://api.openai.com/v1/realtime?model=gpt-4o-realtime-preview"}),
    ]


# --------------------------------------------------------------------------- Rust (stage 3 trial, part 2)

RS_CARGO = '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n'


def _rust_graph(tmp_path, files: dict[str, str]):
    return facts_of(write_project(tmp_path / "demo", {"Cargo.toml": RS_CARGO, **files}))


def _rust_calls(graph, qualname: str) -> list[tuple[str, str, list[str]]]:
    function = next(f for f in graph.functions if f.qualname == qualname)
    return [(c.text, c.via, [t.split(":", 2)[2] for t in c.targets]) for c in function.calls]


def test_rust_self_method_calls_inside_macro_arguments(tmp_path):
    graph = _rust_graph(
        tmp_path,
        {
            "src/lib.rs": (  # a library: its pub functions are the starts
                "pub struct Writer;\n"
                "impl Writer {\n"
                "    async fn title(&self) -> u8 { 1 }\n"
                "    async fn body(&self) -> u8 { 2 }\n"
                "    fn other(&self) -> u8 { 3 }\n"
                "    pub async fn all(&self, w: Writer) -> u8 {\n"
                "        let (a, b) = tokio::try_join!(self.title(), self.body()).unwrap();\n"
                "        println!(\"{} {} {}\", w.other(), self.missing(), self.inner.other());\n"
                "        a + b\n"
                "    }\n"
                "}\n"
            ),
        },
    )
    typed = [c for c in _rust_calls(graph, "Writer::all") if c[1] == "typed"]
    assert typed == [
        ("self.title", "typed", ["Writer::title"]),
        ("self.body", "typed", ["Writer::body"]),
    ]  # w.other(): not self; self.missing(): no such method; self.inner.other(): a chain


def test_rust_pattern_names_do_not_hide_variants(tmp_path):
    graph = _rust_graph(
        tmp_path,
        {
            "src/main.rs": (
                "struct Pair { left: u8 }\n"
                "fn left(x: u8) -> u8 { x }\n"
                "fn wrap(v: Option<u8>, p: Pair) -> Option<u8> {\n"
                "    if let Some(x) = v {\n"
                "        return Some(x);\n"
                "    }\n"
                "    let Pair { left } = p;\n"
                "    left(1);\n"
                "    None\n"
                "}\n"
                "fn main() { wrap(None, Pair { left: 1 }); }\n"
            ),
        },
    )
    sites = _rust_calls(graph, "wrap")
    assert ("Some", "name", []) in sites  # the variant, not a bound name
    assert ("left", "unresolved", []) in sites  # `left` is bound by the struct pattern: not the function


# --------------------------------------------------------------------------- TS: functions handed over by name


def test_functions_handed_over_by_name_get_a_likely_arrow(tmp_path):
    project = write_project(
        tmp_path / "p",
        {
            "weather.ts": "export async function getWeather(city: string) {\n  return fetch('https://w.example.com/' + city);\n}\n",
            "chat.ts": (
                'import { streamText } from "ai";\n'
                'import { getWeather } from "./weather";\n'
                'import { helper } from "some-package";\n'
                "class Store {}\n"
                "function onMessage(data: string) {\n  return data;\n}\n"
                "function onClose() {\n  return 0;\n}\n"
                "let swap = () => 1;\n"
                "swap = () => 2;\n"
                "export function start(socket: any, cb: () => void, tools: any) {\n"
                '  socket.on("message", onMessage);\n'
                '  socket.on("close", { handler: onClose });\n'
                '  streamText({ model: "m", prompt: "p", tools: { getWeather } });\n'
                "  [1].map(cb);\n"
                "  [2].map(tools.run);\n"
                "  [3].map(swap);\n"
                "  [4].map(helper);\n"
                "  [5].map(Store);\n"
                "}\n"
            ),
            "server.ts": (
                'import express from "express";\n'
                'import { start } from "./chat";\n'
                "const app = express();\n"
                "function home(req: any, res: any) {\n  res.send('ok');\n}\n"
                'app.get("/", home);\n'
                'process.on("message", start);\n'
            ),
            "package.json": '{"main": "server.ts"}',
        },
    )
    graph = facts_of(project)
    start = next(f for f in graph.functions if f.qualname == "start")
    handed = [(s.text, s.via, s.targets) for s in start.calls if s.via == "typed"]
    assert handed == [
        ("onMessage", "typed", ["ts:chat.ts:onMessage"]),
        ("onClose", "typed", ["ts:chat.ts:onClose"]),
        ("getWeather", "typed", ["ts:weather.ts:getWeather"]),
    ]
    # A parameter, a member, a reassigned name, a package value and a class are not handed-over
    # project functions: no site at all (not even an unresolved one).
    assert not {"cb", "tools.run", "swap", "helper", "Store"} & {s.text for s in start.calls}
    edges = edge_set(graph)
    assert ("ts:chat.ts:start", "ts:weather.ts:getWeather", "likely") in edges
    assert ("ts:chat.ts:start", "ts:chat.ts:onMessage", "likely") in edges
    roots = {r.function: r.reasons for r in graph.roots}
    assert roots["fn:ts:chat.ts:start"] == ["package.json main"]  # handed over in the run file's top-level code
    assert roots["fn:ts:server.ts:home"] == ["web route GET /"]
    server = next(m for m in graph.modules if m.file == "server.ts")
    assert "home" not in [s.text for s in server.entry_calls]  # a route handler is an entry point, not "handed to"
    assert any(e.callee.endswith("getWeather") for e in graph.edges)
    assert any(c.function == "fn:ts:weather.ts:getWeather" for c in graph.external_calls)
