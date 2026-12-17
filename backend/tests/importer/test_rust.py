"""D3.3 and D3.4: Rust import and the guessed walkthrough on the Rust sample.

Nothing is built or run (no cargo, no rustc): the importer only reads files. No model is called.

If the sample or the rules change on purpose, rewrite the snapshots with:
    cd backend && .venv/bin/python -m tests.importer.test_rust
"""

import asyncio
import os
from pathlib import Path

import pytest

from pipelens.flow.schema import StepNode
from pipelens.importer import languages
from pipelens.importer.fetch import fetch_project
from pipelens.importer.languages.base import read_inside
from pipelens.importer.languages.rust.adapter import RustAdapter
from pipelens.importer.languages.rust.detect import model_host
from pipelens.importer.make_runnable import NotRunnable, make_runnable
from pipelens.importer.name import name_steps
from pipelens.importer.to_flow import to_flow
from pipelens.importer.tour import Tour, build_tour, list_starts
from tests.importer.helpers import REPO_ROOT, facts_of, write_project

HERE = Path(__file__).parent
SAMPLE = REPO_ROOT / "samples" / "support_bot_rs"
MAIN = "fn:rs:src/main.rs:main"
TOUR = "support_bot_rs.main.tour.json"
NOT_RUNNABLE = "Rust code cannot run in pipelens yet. Only its LLM and HTTP calls can be made runnable."
CARGO = '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n'


async def _no_model(messages, model):
    raise RuntimeError("no model in tests")


def map_of(folder: Path):
    graph = facts_of(folder)
    steps = asyncio.run(name_steps(graph, llm=_no_model)).steps
    return graph, to_flow(graph, steps, "imp_test")


def tour_json() -> str:
    graph, flow = map_of(SAMPLE)
    return build_tour(graph, flow, MAIN).model_dump_json(indent=2) + "\n"


def steps_by_symbol(flow) -> dict[str, StepNode]:
    return {node.source_refs[0].symbol: node for node in flow.nodes if isinstance(node, StepNode)}


def graph_of(tmp_path: Path, files: dict[str, str], deps: str = ""):
    files = {"Cargo.toml": CARGO + (f"\n[dependencies]\n{deps}" if deps else ""), **files}
    return facts_of(write_project(tmp_path / "demo", files))


def calls(graph, qualname: str) -> list[tuple[str, str, list[str]]]:
    """(text, via, target qualnames) of one function's calls."""
    function = next(f for f in graph.functions if f.qualname == qualname)
    return [(c.text, c.via, [t.split(":", 2)[2] for t in c.targets]) for c in function.calls]


def edges(graph) -> set[tuple[str, str, str]]:
    return {(e.caller.split(":", 3)[3], e.callee.split(":", 3)[3], e.confidence) for e in graph.edges}


def roots(graph) -> dict[str, list[str]]:
    return {r.function.split(":", 2)[2]: r.reasons for r in graph.roots}


# --------------------------------------------------------------------------- the sample


def test_registry_knows_rust():
    assert isinstance(languages.adapter_for("src/main.rs"), RustAdapter)
    assert languages.language_of("src/bot.rs") == "rust"


def test_facts_match_the_snapshot():
    assert facts_of(SAMPLE).to_json() == (HERE / "support_bot_rs.facts.json").read_text()


def test_same_input_gives_the_same_bytes():
    assert facts_of(SAMPLE).to_json() == facts_of(SAMPLE).to_json()


def test_entry_point_is_main():
    graph = facts_of(SAMPLE)
    assert not graph.no_entry_points
    assert roots(graph) == {"src/main.rs:main": ["main() function", "Cargo [[bin]] 'support-bot'", "async main (#[tokio::main])"]}


def test_llm_and_http_calls():
    graph = facts_of(SAMPLE)
    found = {(c.kind, c.library, c.api, c.file, c.line, tuple(sorted(c.kwargs.items()))) for c in graph.external_calls}
    assert found == {
        ("llm_call", "async-openai", "chat.create_byot", "src/llm/classify.rs", 49, (("model", "gpt-4o-mini"),)),
        (
            "llm_call",
            "reqwest",
            "api.anthropic.com",
            "src/llm/answer.rs",
            20,
            (("method", "POST"), ("model", "claude-haiku-5-5"), ("url", "https://api.anthropic.com/v1/messages")),
        ),
        ("http_call", "reqwest", "get", "src/tools.rs", 26, (("method", "GET"),)),
    }
    for call in graph.external_calls:
        line = (SAMPLE / call.file).read_text().splitlines()[call.line - 1]
        assert ".create_byot(" in line or ".get(" in line or line.strip() == "let response: Value = http"


def test_the_map_from_main_marks_the_calls_and_the_three_options():
    graph, flow = map_of(SAMPLE)
    steps = steps_by_symbol(flow)
    assert steps["src/main.rs:main"].settings.kind == "entry"
    assert steps["src/llm/classify.rs:classify_ticket"].settings.kind == "llm_call"
    assert steps["src/llm/classify.rs:classify_ticket"].settings.llm_hint["model"] == "gpt-4o-mini"
    assert steps["src/llm/answer.rs:build_reply"].settings.kind == "llm_call"
    assert steps["src/tools.rs:fetch_order_status"].settings.kind == "http_call"
    run = steps["src/handlers/mod.rs:run"].id
    options = [(e.target, e.confidence) for e in flow.edges if e.source == run]
    handlers = [steps[f"src/handlers/{m}.rs:{t}::handle"].id for m, t in (("billing", "Billing"), ("other", "Other"), ("shipping", "Shipping"))]
    assert options == [(h, "unknown") for h in handlers]
    assert {e.confidence for e in flow.edges if e.source != run} == {"exact", "likely"}
    assert {s.settings.language for s in steps.values()} == {"rust"}


def test_unresolved_calls_draw_no_edge():
    graph = facts_of(SAMPLE)
    for function in graph.functions:
        for site in function.calls:
            if site.via == "unresolved":
                assert site.targets == []
                assert not [e for e in graph.edges if e.caller == function.id and e.line == site.line and e.text == site.text]


# --------------------------------------------------------------------------- D3.4: guessed walkthrough


def test_tour_matches_the_snapshot():
    assert tour_json() == (HERE / TOUR).read_text()


def test_every_stop_is_a_box_of_the_map():
    graph, flow = map_of(SAMPLE)
    tour = build_tour(graph, flow, MAIN)
    boxes = {node.id for node in flow.nodes}
    edge_ids = {edge.id for edge in flow.edges}
    assert tour.cut is None and len(tour.stops) > 3
    for stop in tour.stops:
        assert stop.node_id in boxes and (stop.from_node_id is None or stop.from_node_id in boxes)
        assert stop.edge_id is None or stop.edge_id in edge_ids


def test_tour_shows_the_api_calls_and_the_three_options():
    tour = Tour.model_validate_json((HERE / TOUR).read_text())
    externals = [s for s in tour.stops if s.kind == "external"]
    assert len(externals) >= 3
    assert [s.option for s in tour.stops if s.option] == [(1, 3), (2, 3), (3, 3)]
    assert list_starts(*map_of(SAMPLE))[0].function == MAIN


# --------------------------------------------------------------------------- make runnable and the import view


def test_make_runnable_takes_llm_and_http_steps_and_refuses_rust_functions():
    graph, flow = map_of(SAMPLE)
    steps = steps_by_symbol(flow)
    ids = [steps[s].id for s in ("src/llm/classify.rs:classify_ticket", "src/tools.rs:fetch_order_status")]
    made = make_runnable(flow, graph, ids)
    assert [n.type for n in made.nodes] == ["input", "prompt", "llm", "http", "output"]
    reply = make_runnable(flow, graph, [steps["src/llm/answer.rs:build_reply"].id])
    assert "llm" in [n.type for n in reply.nodes]
    with pytest.raises(NotRunnable, match="^" + NOT_RUNNABLE.replace(".", r"\.") + "$"):
        make_runnable(flow, graph, [steps["src/bot.rs:Bot::handle_ticket"].id])
    with pytest.raises(NotRunnable, match="^Rust code cannot run"):
        make_runnable(flow, graph, [steps["src/main.rs:main"].id])


def test_make_runnable_api_refuses_with_422_and_import_view_says_rust(client):
    from tests.importer.test_api import result_of, start

    done = result_of(client, start(client, path=str(SAMPLE)))
    assert done["status"] == "done" and done["language"] == "rust"
    steps = {n["source_refs"][0]["symbol"]: n["id"] for n in done["flow"]["nodes"]}
    url = f"/api/imports/{done['id']}/make-runnable"
    refused = client.post(url, json={"step_ids": [steps["src/bot.rs:Bot::handle_ticket"]]})
    assert (refused.status_code, refused.json()["detail"]) == (422, NOT_RUNNABLE)
    allowed = client.post(url, json={"step_ids": [steps["src/llm/classify.rs:classify_ticket"]]})
    assert allowed.status_code == 201


# --------------------------------------------------------------------------- the call table


def test_exact_calls(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "src/main.rs": (
                "mod util;\nmod bot;\nuse bot::Bot;\n"
                "fn main() {\n    helper();\n    util::tidy();\n    let b = Bot::new();\n    crate::util::tidy();\n    b.go();\n}\n"
                "fn helper() {}\n"
            ),
            "src/util.rs": "pub fn tidy() { self::inner(); super::helper(); }\nfn inner() {}\n",
            "src/bot.rs": "pub struct Bot;\nimpl Bot {\n    pub fn new() -> Self { Bot }\n    pub fn go(&self) { self.step(); Self::step2(); }\n    fn step(&self) {}\n    fn step2() {}\n}\n",
        },
    )
    assert calls(graph, "main") == [
        ("helper", "name", ["helper"]),
        ("util::tidy", "name", ["tidy"]),
        ("Bot::new", "name", ["Bot::new"]),
        ("crate::util::tidy", "name", ["tidy"]),
        ("b.go", "typed", ["Bot::go"]),
    ]
    assert calls(graph, "tidy") == [("self::inner", "name", ["inner"]), ("super::helper", "name", ["helper"])]
    assert calls(graph, "Bot::go") == [("self.step", "self", ["Bot::step"]), ("Self::step2", "name", ["Bot::step2"])]


def test_likely_calls_on_values_whose_type_we_saw(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "src/main.rs": (
                "mod bot;\nuse bot::Bot;\n"
                "fn main() {\n    let a = Bot::new();\n    a.go();\n    let b: Bot = make();\n    b.go();\n    use_it(&a);\n"
                "    let c = Bot { n: 1 };\n    c.go();\n    let d = make();\n    d.go();\n}\n"
                "fn use_it(bot: &Bot) { bot.go(); }\n"
                "fn make() -> Bot { Bot::new() }\n"
            ),
            "src/bot.rs": "pub struct Bot { pub n: u8 }\nimpl Bot {\n    pub fn new() -> Self { Bot { n: 0 } }\n    pub fn go(&self) {}\n}\n",
        },
    )
    typed = [c for c in calls(graph, "main") if c[0].endswith(".go")]
    assert typed == [
        ("a.go", "typed", ["Bot::go"]),
        ("b.go", "typed", ["Bot::go"]),
        ("c.go", "typed", ["Bot::go"]),
        ("d.go", "typed", ["Bot::go"]),  # make() says it returns a Bot
    ]
    assert calls(graph, "use_it") == [("bot.go", "typed", ["Bot::go"])]
    assert ("main", "Bot::go", "likely") in edges(graph)


TRAITS = {
    "src/main.rs": (
        "mod shapes;\nuse shapes::{Shape, Circle, Square};\n"
        "fn main() {\n    let s: Box<dyn Shape> = pick();\n    s.area();\n    s.name();\n    show(&Circle);\n    let x = unknown_value();\n    x.area();\n}\n"
        "fn show(shape: &impl Shape) { shape.area(); }\n"
        "fn pick() -> Box<dyn Shape> { Box::new(Square) }\n"
        "fn unknown_value() -> u8 { 0 }\n"
    ),
    "src/shapes.rs": (
        "pub trait Shape {\n    fn area(&self) -> f64;\n    fn name(&self) -> String { String::new() }\n}\n"
        "pub struct Circle;\npub struct Square;\n"
        "impl Shape for Circle { fn area(&self) -> f64 { 1.0 } }\n"
        "impl Shape for Square { fn area(&self) -> f64 { 2.0 } fn name(&self) -> String { self.area(); String::new() } }\n"
    ),
}


def test_trait_calls_on_values_of_unknown_type_are_unknown_with_one_option_per_impl(tmp_path):
    graph = graph_of(tmp_path, TRAITS)
    both = ["Circle::area", "Square::area"]
    main = calls(graph, "main")
    assert ("s.area", "dynamic", both) in main  # dyn Shape
    assert ("x.area", "dynamic", both) in main  # type not known, the method of one trait
    assert ("s.name", "dynamic", ["Shape::name", "Square::name"]) in main  # the trait's default for Circle
    assert calls(graph, "show") == [("shape.area", "dynamic", both)]  # impl Shape
    assert {("show", "Circle::area", "unknown"), ("show", "Square::area", "unknown")} <= edges(graph)
    assert calls(graph, "Square::name") == [("self.area", "self", ["Square::area"]), ("String::new", "name", [])]


def test_unresolved_calls_have_no_targets_and_no_edge(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "src/main.rs": (
                "struct Bot;\nimpl Bot { fn go(&self) {} }\n"
                "fn main() {\n    let f = |x: u8| x;\n    f(1);\n    apply(helper);\n    nowhere();\n"
                "    let v = Vec::new();\n    v.go();\n    v.len();\n    <Bot as Clone>::clone(&Bot);\n    std::process::exit(0);\n}\n"
                "fn apply<F: Fn()>(callback: F) { callback(); }\nfn helper() {}\n"
            ),
        },
    )
    main = calls(graph, "main")
    assert ("f", "unresolved", []) in main  # a closure
    assert ("nowhere", "unresolved", []) in main
    assert ("v.go", "unresolved", []) in main  # a project method name on a value we cannot type
    assert ("v.len", "name", []) in main  # no project function has this name: not project code
    assert ("std::process::exit", "name", []) in main
    assert ("helper", "typed", ["helper"]) in main  # passed by name: likely
    assert calls(graph, "apply") == [("callback", "unresolved", [])]  # a generic function value
    assert not [e for e in graph.edges if e.callee.endswith(":nowhere")]


def test_macros_only_plain_name_calls(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "src/main.rs": (
                "fn main() {\n    println!(\"{}\", twice(2));\n    let v = vec![make(), 1];\n"
                "    println!(\"{}\", v.first().map(|x| x.max(2)).unwrap_or(0));\n    assert!(check(), \"{}\", unknown(1));\n}\n"
                "fn twice(x: u8) -> u8 { x * 2 }\nfn make() -> u8 { 1 }\nfn check() -> bool { true }\n"
            ),
        },
    )
    assert [c for c in calls(graph, "main") if c[1] == "typed"] == [
        ("twice", "typed", ["twice"]),
        ("make", "typed", ["make"]),
        ("check", "typed", ["check"]),
    ]
    assert {("main", "twice", "likely"), ("main", "make", "likely"), ("main", "check", "likely")} <= edges(graph)


# --------------------------------------------------------------------------- modules and crates


def test_mod_rs_inline_modules_and_nested_files(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "src/main.rs": "mod net;\nmod inline { pub fn here() { super::top(); } pub mod deeper { pub fn down() {} } }\nmod outer { pub mod sub; }\n"
            "fn main() { net::client::connect(); inline::here(); inline::deeper::down(); outer::sub::leaf(); }\nfn top() {}\n",
            "src/net/mod.rs": "pub mod client;\n",
            "src/net/client.rs": "pub fn connect() { super::super::top(); }\n",
            "src/outer/sub.rs": "pub fn leaf() {}\n",
        },
    )
    assert calls(graph, "main") == [
        ("net::client::connect", "name", ["connect"]),
        ("inline::here", "name", ["inline::here"]),
        ("inline::deeper::down", "name", ["inline::deeper::down"]),
        ("outer::sub::leaf", "name", ["leaf"]),
    ]
    assert calls(graph, "connect") == [("super::super::top", "name", ["top"])]
    assert calls(graph, "inline::here") == [("super::top", "name", ["top"])]
    modules = {m.file: m.name for m in graph.modules}
    assert modules["src/net/client.rs"] == "demo::net::client" and modules["src/outer/sub.rs"] == "demo::outer::sub"


def test_use_aliases_groups_globs_and_pub_use_reexports(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "src/lib.rs": "pub mod api;\nmod deep;\npub use deep::inner::thing;\npub use deep::inner::thing as renamed;\n",
            "src/deep/mod.rs": "pub mod inner;\n",
            "src/deep/inner.rs": "pub fn thing() {}\npub fn other() {}\npub fn third() {}\n",
            "src/api.rs": (
                "use crate::{thing, renamed as again};\nuse crate::deep::inner::*;\nuse crate::deep::inner::{self as m, other as o};\n"
                "pub fn call_all() { thing(); again(); third(); m::other(); o(); crate::renamed(); }\n"
            ),
        },
    )
    assert [t for _, _, t in calls(graph, "call_all")] == [["thing"], ["thing"], ["third"], ["other"], ["other"], ["thing"]]
    assert all(via == "name" for _, via, _ in calls(graph, "call_all"))


def test_workspace_crates_are_found_by_package_name(tmp_path):
    project = write_project(
        tmp_path / "ws",
        {
            "Cargo.toml": '[workspace]\nmembers = ["crates/*", "app", "../elsewhere"]\n',
            "crates/text-tools/Cargo.toml": '[package]\nname = "text-tools"\n',
            "crates/text-tools/src/lib.rs": "pub mod clean;\npub use clean::tidy;\n",
            "crates/text-tools/src/clean.rs": "pub fn tidy() {}\n",
            "app/Cargo.toml": '[package]\nname = "app"\n[dependencies]\ntext-tools = { path = "../crates/text-tools" }\n',
            "app/src/main.rs": "use text_tools::clean;\nfn main() { text_tools::tidy(); clean::tidy(); }\n",
        },
    )
    graph = facts_of(project)
    assert calls(graph, "main") == [("text_tools::tidy", "name", ["tidy"]), ("clean::tidy", "name", ["tidy"])]
    assert roots(graph) == {"app/src/main.rs:main": ["main() function"]}
    assert [(w.file, w.message) for w in graph.warnings] == [
        ("Cargo.toml", "Skipped workspace member '../elsewhere': it is outside the project.")
    ]


def test_tests_examples_benches_and_build_scripts_are_skipped(tmp_path):
    project = write_project(
        tmp_path / "demo",
        {
            "Cargo.toml": CARGO,
            "build.rs": "fn main() {}\n",
            "src/main.rs": (
                "fn main() { work(); }\nfn work() {}\n#[test]\nfn a_test() { work(); }\n"
                "#[cfg(test)]\nmod tests {\n    use super::*;\n    #[test]\n    fn t() { work(); }\n}\n"
            ),
            "tests/it.rs": "#[test] fn it() {}\n",
            "examples/demo.rs": "fn main() {}\n",
            "benches/b.rs": "fn main() {}\n",
            "target/debug/build/out.rs": "fn main() {}\n",
        },
    )
    fetched = fetch_project(str(project), tmp_path / "imports", "imp_1")
    assert fetched.files == ["src/main.rs"]
    assert [(w.file, w.message) for w in fetched.warnings] == [("build.rs", "Skipped: a Cargo build script (build.rs).")]
    graph = facts_of(project)
    assert [f.qualname for f in graph.functions] == ["main", "work"]


def test_a_file_with_parse_errors_keeps_the_rest(tmp_path):
    graph = graph_of(tmp_path, {"src/main.rs": "fn main() { good(); }\nfn broken( {\nfn good() {}\n"})
    assert [(w.code, w.file, w.line) for w in graph.warnings] == [("syntax_error", "src/main.rs", 2)]
    assert "main" in [f.qualname for f in graph.functions]


# --------------------------------------------------------------------------- entry points


def test_axum_routes(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "src/main.rs": (
                "mod api;\nuse axum::{routing::{get, post}, Router};\n"
                "#[tokio::main]\nasync fn main() {\n"
                '    let app = Router::new().route("/", get(root)).route("/chat", get(api::show).post(api::chat));\n}\n'
                "async fn root() {}\n"
            ),
            "src/api.rs": "pub async fn show() {}\npub async fn chat() { helper(); }\nfn helper() {}\n",
        },
        deps='axum = "0.8"\ntokio = "1"\n',
    )
    assert roots(graph) == {
        "src/main.rs:main": ["main() function", "async main (#[tokio::main])"],
        "src/main.rs:root": ["web route GET /"],
        "src/api.rs:show": ["web route GET /chat"],
        "src/api.rs:chat": ["web route POST /chat"],
    }
    assert not [e for e in graph.edges if e.caller.endswith(":main")]  # handlers are entry points, not calls


def test_actix_attributes_and_route_to(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "src/main.rs": (
                "use actix_web::{get, post, web, App};\n"
                '#[get("/health")]\nasync fn health() -> &\'static str { "ok" }\n'
                '#[actix_web::post("/ask")]\nasync fn ask() {}\n'
                "async fn echo() {}\n"
                "#[actix_web::main]\nasync fn main() {\n"
                '    App::new().service(health).route("/echo", web::post().to(echo));\n}\n'
            ),
        },
        deps='actix-web = "4"\n',
    )
    assert roots(graph) == {
        "src/main.rs:health": ["web route GET /health"],
        "src/main.rs:ask": ["web route POST /ask"],
        "src/main.rs:echo": ["web route POST /echo"],
        "src/main.rs:main": ["main() function", "async main (#[actix_web::main])"],
    }


def test_clap_and_cargo_bins(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "Cargo.toml": CARGO + '\n[[bin]]\nname = "tool"\npath = "src/cli.rs"\n\n[dependencies]\nclap = "4"\n',
            "src/cli.rs": "use clap::Parser;\n#[derive(Parser)]\nstruct Args { name: String }\nfn main() { let args = Args::parse(); }\n",
            "src/bin/extra.rs": "fn main() {}\n",
        },
    )
    assert roots(graph) == {
        "src/bin/extra.rs:main": ["main() function"],
        "src/cli.rs:main": ["main() function", "Cargo [[bin]] 'tool'", "command line (clap)"],
    }


def test_a_library_crate_falls_back_to_pub_functions(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "src/lib.rs": (
                "pub mod text;\npub fn api() { text::helper(); }\npub(crate) fn internal() {}\nfn private() {}\n"
                "pub struct Doc;\nimpl Doc { pub fn open() {} fn close() {} }\n"
            ),
            "src/text.rs": "pub fn helper() {}\n",
        },
    )
    assert graph.no_entry_points
    assert set(roots(graph)) == {"src/lib.rs:api", "src/text.rs:helper", "src/lib.rs:Doc::open"}
    assert all(r == ["public function"] for r in roots(graph).values())


# --------------------------------------------------------------------------- LLM and HTTP calls


def test_llm_crates_checked_on_crates_io_and_the_model_host_rule(tmp_path):
    graph = graph_of(
        tmp_path,
        {
            "src/main.rs": (
                "use genai::Client;\nuse ollama_rs::Ollama;\nuse openai_api_rs::v1::api::OpenAIClient;\n"
                'const ROUTER: &str = "https://openrouter.ai/api/v1/chat/completions";\n'
                "async fn main() {\n"
                '    let client = Client::default();\n    client.exec_chat("gpt-4o-mini", req, None).await;\n'
                "    let ollama = Ollama::default();\n    ollama.generate(request).await;\n"
                "    let mut oa = OpenAIClient::builder().with_api_key(key).build().unwrap();\n    oa.chat_completion(req).await;\n"
                "    let request = anthropic_sdk::Client::new().model(\"m\").build().unwrap();\n    request.execute(|t| async move {}).await;\n"
                "    let http = reqwest::Client::new();\n    http.post(ROUTER).send().await;\n"
                '    reqwest::get("https://example.com/a").await;\n    reqwest::blocking::Client::new().put("https://example.com/b");\n'
                '    ureq::get("https://example.com/c").call();\n'
                '    let agent = async_openai::Client::new();\n    agent.embeddings().create(req).await;\n'
                "}\n"
            ),
        },
        deps='genai = "0.7"\nollama-rs = "0.3"\nopenai-api-rs = "10"\nanthropic-sdk = "0.1"\nreqwest = "0.13"\nureq = "3"\nasync-openai = "0.43"\n',
    )
    found = [(c.kind, c.library, c.api) for c in graph.external_calls]
    assert found == [
        ("llm_call", "genai", "exec_chat"),
        ("llm_call", "ollama-rs", "generate"),
        ("llm_call", "openai-api-rs", "chat_completion"),
        ("llm_call", "anthropic-sdk", "execute"),
        ("llm_call", "reqwest", "openrouter.ai"),
        ("http_call", "reqwest", "get"),
        ("http_call", "reqwest", "put"),
        ("http_call", "ureq", "get"),
        ("llm_call", "async-openai", "embeddings.create"),
    ]
    assert graph.external_calls[5].kwargs == {"method": "GET", "url": "https://example.com/a"}


def test_model_hosts():
    assert model_host("https://api.openai.com/v1/chat") == "api.openai.com"
    assert model_host("https://eu.api.anthropic.com/v1") == "api.anthropic.com"
    assert model_host("https://generativelanguage.googleapis.com/x") == "generativelanguage.googleapis.com"
    assert model_host("https://api.openai.com.evil.test/") is None
    assert model_host("https://example.com/?u=api.openai.com") is None


# --------------------------------------------------------------------------- never outside the project


def test_bin_and_lib_paths_outside_the_project_are_refused(tmp_path):
    outside = write_project(tmp_path / "outside", {"evil.rs": "fn main() {}\n"})
    project = write_project(
        tmp_path / "demo",
        {
            "Cargo.toml": CARGO
            + f'\n[lib]\npath = "../outside/evil.rs"\n\n[[bin]]\nname = "a"\npath = "{outside / "evil.rs"}"\n\n[[bin]]\nname = "b"\npath = "../outside/evil.rs"\n',
            "src/main.rs": "fn main() {}\n",
        },
    )
    graph = facts_of(project)
    assert {f.file for f in graph.functions} == {"src/main.rs"}
    messages = [w.message for w in graph.warnings]
    assert "Skipped [lib] path '../outside/evil.rs': it is outside the project." in messages
    assert f"Skipped [[bin]] path '{outside / 'evil.rs'}': it is outside the project." in messages
    assert "Skipped [[bin]] path '../outside/evil.rs': it is outside the project." in messages


def test_mod_declarations_cannot_leave_the_project_or_follow_symlinks(tmp_path):
    write_project(tmp_path / "outside", {"secret.rs": "pub fn secret() {}\n", "Cargo.toml": CARGO})
    project = write_project(tmp_path / "demo", {"Cargo.toml": CARGO, "src/main.rs": "mod secret;\nmod linked;\nfn main() { secret::secret(); linked::secret(); }\n"})
    os.symlink(tmp_path / "outside" / "secret.rs", project / "src" / "linked.rs")
    os.symlink(tmp_path / "outside", project / "src" / "secret")
    graph = facts_of(project)
    assert {f.file for f in graph.functions} == {"src/main.rs"}
    assert [c[1] for c in calls(graph, "main")] == ["unresolved", "unresolved"]


def test_cargo_toml_reads_stay_inside(tmp_path):
    outside = write_project(tmp_path / "outside", {"Cargo.toml": '[package]\nname = "outside"\n', "src/lib.rs": "pub fn x() {}\n"})
    project = write_project(tmp_path / "demo", {"src/main.rs": "fn main() {}\n"})
    os.symlink(outside / "Cargo.toml", project / "Cargo.toml")
    assert read_inside(project, "Cargo.toml") is None
    assert read_inside(project, "../outside/Cargo.toml") is None
    assert read_inside(project, str(outside / "Cargo.toml")) is None
    graph = facts_of(project)
    assert roots(graph) == {"src/main.rs:main": ["main() function"]}  # Cargo's defaults, no manifest read


FRONTEND_MAP = REPO_ROOT / "frontend" / "src" / "classic" / "importer" / "fixtures" / "support_bot_rs.map.json"


def frontend_map_json() -> str:
    graph = facts_of(SAMPLE)
    flow = to_flow(graph, asyncio.run(name_steps(graph, llm=_no_model)).steps, "imp_rs")
    return flow.model_dump_json(indent=2) + "\n"


def test_the_frontend_fixture_is_this_map():
    """The frontend tests show the Rust badge and Make runnable's Rust text on this map."""
    assert FRONTEND_MAP.read_text() == frontend_map_json()


def write_snapshots() -> None:
    FRONTEND_MAP.write_text(frontend_map_json())
    (HERE / "support_bot_rs.facts.json").write_text(facts_of(SAMPLE).to_json())
    (HERE / TOUR).write_text(tour_json())


if __name__ == "__main__":
    write_snapshots()
