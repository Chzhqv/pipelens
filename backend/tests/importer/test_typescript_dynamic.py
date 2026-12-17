"""Entry points through built paths (tsconfig*.json) and calls through dynamic imports."""

from pathlib import Path

from pipelens.importer.languages.typescript.manifests import read_manifests

from .helpers import edge_set, facts_of, write_project

MAIN = """import { buildString } from "../version.js";
buildString();
function isEntryPoint(): boolean { return process.argv[1] !== undefined; }
if (isEntryPoint()) {
  void import("./cli.js").then(
    ({ runCli }) => runCli(),
    (err: unknown) => { process.exitCode = 1; },
  );
}
"""
CLI = 'import { work } from "../work.js";\nexport async function runCli() { work(); }\n'


def bin_project(tmp_path: Path, extra: dict[str, str] | None = None) -> Path:
    files = {
        "package.json": '{"name": "tool", "bin": {"tool": "dist/cli/main.js"}}',
        "tsconfig.json": '{"compilerOptions": {"noEmit": true}}',
        "tsconfig.build.json": '{"extends": "./tsconfig.json", "compilerOptions": {"rootDir": "src", "outDir": "dist"}}',
        "src/cli/main.ts": MAIN,
        "src/version.ts": "export function buildString(): string { return '1'; }\n",
        "src/cli/cli.ts": CLI,
        "src/work.ts": "export function work() {}\n",
    }
    return write_project(tmp_path, {**files, **(extra or {})})


def test_bin_build_config_and_dynamic_import_reach_run_cli(tmp_path):
    graph = facts_of(bin_project(tmp_path))
    ids = {f.id.removeprefix("fn:ts:") for f in graph.functions}
    assert {"src/cli/cli.ts:runCli", "src/work.ts:work", "src/version.ts:buildString"} <= ids
    roots = {r.function.removeprefix("fn:ts:"): r.reasons for r in graph.roots}
    assert roots["src/cli/cli.ts:runCli"] == ["package.json bin 'tool'"]
    assert ("ts:src/cli/cli.ts:runCli", "ts:src/work.ts:work", "exact") in edge_set(graph)
    assert not [w for w in graph.warnings if "not a source file" in w.message]


def test_out_dir_winner_and_tie_order(tmp_path):
    write_project(tmp_path, {
        "package.json": "{}",
        "tsconfig.json": '{"compilerOptions": {"outDir": "dist", "rootDir": "src"}}',
        "tsconfig.app.json": '{"compilerOptions": {"outDir": "dist", "rootDir": "lib"}}',
        "tsconfig.node.json": '{"compilerOptions": {"outDir": "out", "rootDir": "tools"}}',
        "src/a.ts": "export const a = 1;\n",
        "lib/a.ts": "export const a = 2;\n",
        "lib/b.ts": "export const b = 2;\n",
        "tools/t.ts": "export const t = 1;\n",
    })

    class Project:
        root = tmp_path
        files = ["lib/a.ts", "lib/b.ts", "src/a.ts", "tools/t.ts"]

    manifests = read_manifests(Project())  # type: ignore[arg-type]
    assert manifests.source_of("dist/a.js") == "src/a.ts"  # tsconfig.json wins the tie
    assert manifests.source_of("dist/b.js") == "lib/b.ts"  # the next config maps it when the first cannot
    assert manifests.source_of("out/t.js") == "tools/t.ts"  # only tsconfig.node.json holds out/
    assert manifests.source_of("elsewhere/t.js") is None


def calls_of(tmp_path: Path, body: str, extra: dict[str, str] | None = None) -> set[tuple[str, str, str]]:
    files = {
        "package.json": '{"main": "main.js"}',
        "main.ts": body,
        "x.ts": "export function f() {}\nexport function g() {}\nexport default function d() {}\n",
        **(extra or {}),
    }
    return edge_set(facts_of(write_project(tmp_path, files)))


def targets_of(edges: set[tuple[str, str, str]], caller: str) -> set[str]:
    return {callee for c, callee, _ in edges if c == caller}


def test_then_with_destructuring_namespace_and_name(tmp_path):
    body = """export function a() { return import("./x.js").then(({ f, g: h }) => { f(); h(); }); }
export function b() { return import("./x.js").then((m) => m.f()); }
export function c() { return import("./x.js").then(function (m) { m.default(); }); }
function handler() { return 1; }
export function d() { return import("./x.js").then(handler); }
"""
    edges = calls_of(tmp_path, body)
    assert targets_of(edges, "ts:main.ts:a") == {"ts:x.ts:f", "ts:x.ts:g"}
    assert targets_of(edges, "ts:main.ts:b") == {"ts:x.ts:f"}
    assert targets_of(edges, "ts:main.ts:c") == {"ts:x.ts:d"}
    assert targets_of(edges, "ts:main.ts:d") == {"ts:main.ts:handler"}


def test_await_forms(tmp_path):
    body = """export async function a() { const { f, default: dd } = await import("./x.js"); f(); dd(); }
export async function b() { const m = await import("./x.js"); m.g(); }
export async function c() { (await import("./x.js")).f(); }
export async function d() { const m = await import("lodash"); m.chunk(); }
"""
    edges = calls_of(tmp_path, body)
    assert targets_of(edges, "ts:main.ts:a") == {"ts:x.ts:f", "ts:x.ts:d"}
    assert targets_of(edges, "ts:main.ts:b") == {"ts:x.ts:g"}
    assert targets_of(edges, "ts:main.ts:c") == {"ts:x.ts:f"}
    assert targets_of(edges, "ts:main.ts:d") == set()  # a package is outside the project


def test_a_name_declared_twice_or_shadowed_gets_no_arrow(tmp_path):
    body = """export async function a(f: () => void) { const { g } = await import("./x.js"); { const g = () => 1; g(); } f(); }
export async function b() { const m = await import("./x.js"); const other = { f() {} }; m.f(); other.f(); }
"""
    edges = calls_of(tmp_path, body)
    assert targets_of(edges, "ts:main.ts:a") == set()
    assert targets_of(edges, "ts:main.ts:b") == {"ts:x.ts:f"}


def test_top_level_dynamic_import_in_a_run_file(tmp_path):
    body = """const { f } = await import("./x.js");
if (process.argv.length > 2) {
  import("./x.js").then((m) => m.g());
  f();
}
"""
    graph = facts_of(write_project(tmp_path, {
        "package.json": '{"main": "main.js"}', "main.ts": body,
        "x.ts": "export function f() {}\nexport function g() {}\n",
    }))
    assert {r.function for r in graph.roots} == {"fn:ts:x.ts:f", "fn:ts:x.ts:g"}


def test_dynamic_imports_do_not_leave_the_project(tmp_path):
    graph = facts_of(write_project(tmp_path, {
        "package.json": '{"main": "main.js"}',
        "main.ts": 'export function a() { import("../outside/x.js").then((m) => m.f()); }\n',
    }))
    assert not graph.edges


def test_then_binding_holds_only_inside_the_callback(tmp_path):
    body = """import { f } from "./a.js";
export function go() { import("./b.js").then(({ f }) => f()); f(); }
"""
    edges = calls_of(tmp_path, body, {"a.ts": "export function f() {}\n", "b.ts": "export function f() {}\n"})
    assert targets_of(edges, "ts:main.ts:go") == {"ts:a.ts:f", "ts:b.ts:f"}


def test_await_binding_holds_only_inside_its_block(tmp_path):
    body = """import { f } from "./a.js";
export async function go(x: boolean) {
  if (x) { const { f } = await import("./b.js"); f(); } else { f(); }
}
"""
    edges = calls_of(tmp_path, body, {"a.ts": "export function f() {}\n", "b.ts": "export function f() {}\n"})
    assert targets_of(edges, "ts:main.ts:go") == {"ts:a.ts:f", "ts:b.ts:f"}


def test_same_name_in_two_sibling_blocks_goes_to_its_own_file(tmp_path):
    body = """export async function go(x: boolean) {
  if (x) { const { f } = await import("./a.js"); f(); } else { const { f } = await import("./b.js"); f(); }
}
export async function two() { { const m = await import("./a.js"); m.f(); } { const m = await import("./b.js"); m.f(); } }
"""
    extra = {"a.ts": "export function f() {}\n", "b.ts": "export function f() {}\n"}
    edges = calls_of(tmp_path, body, extra)
    assert targets_of(edges, "ts:main.ts:go") == {"ts:a.ts:f", "ts:b.ts:f"}
    assert targets_of(edges, "ts:main.ts:two") == {"ts:a.ts:f", "ts:b.ts:f"}
    one = {(c, t) for c, t, _ in edges if c == "ts:main.ts:go"}
    assert len(one) == 2


def test_inner_parameter_or_variable_shadowing_a_binding_gives_no_arrow(tmp_path):
    body = """export function a() { import("./x.js").then(({ f }) => { [1].forEach((f: () => void) => f()); }); }
export async function b() { const { f } = await import("./x.js"); { const f = () => 1; f(); } }
export function c() { import("./x.js").then(({ f }) => { const g = (f: () => void) => { f(); }; g(() => 1); }); }
"""
    edges = calls_of(tmp_path, body)
    assert targets_of(edges, "ts:main.ts:a") == set()
    assert targets_of(edges, "ts:main.ts:b") == set()
    assert targets_of(edges, "ts:main.ts:c") == set()
