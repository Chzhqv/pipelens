"""Plan 4.C: the TypeScript compiler as a resolver (the Node checker and its safety).

Needs Node 20+ and the checker's own typescript@6.0.3 (run 'npm ci --ignore-scripts' in the checker folder);
the tests are skipped when either is missing. No network, no key, no project code is run.
"""

import json
import os
import stat
from pathlib import Path

import pytest

from pipelens.importer.fetch import fetch_project
from pipelens.importer.languages.typescript.checker import apply_answers, run_checker, runner
from pipelens.importer.parse import parse_project
from tests.importer.helpers import write_project

pytestmark = pytest.mark.skipif(
    runner.find_node() is None or not runner.installed(), reason="Node or the checker's typescript is missing"
)


def check(tmp_path: Path, files: dict[str, str], **kwargs):
    root = write_project(tmp_path / "proj", files)
    names = [name for name in files if name.endswith((".ts", ".tsx", ".js"))]
    return root, run_checker(root, names, **kwargs)


def found(result, line: int, text: str, kind: str = "call"):
    """The one answer at this line for this callee text, as (qualnames, certain)."""
    hits = [c for c in result.calls if c.line == line and c.text == text and c.kind == kind]
    assert len(hits) == 1, [(c.line, c.text, c.kind) for c in result.calls]
    return [t.qualname for t in hits[0].targets], hits[0].certain


# ---- what a call means

def test_direct_method_private_getter_and_constructor(tmp_path):
    _, result = check(tmp_path, {"a.ts": (
        "export class Box {\n"                                     # 1
        "  #n = 0;\n"                                              # 2
        "  constructor(public id: number) {}\n"                    # 3
        "  put() { this.#bump(); }\n"                              # 4
        "  #bump() { this.#n++; }\n"                               # 5
        "  get size() { return this.#n; }\n"                       # 6
        "  set size(v: number) { this.#n = v; }\n"                 # 7
        "}\n"                                                      # 8
        "export function make() { return new Box(1); }\n"          # 9
        "export function use(b: Box) { b.put(); b.size = b.size + 1; make(); }\n"  # 10
    )})
    assert result.warning is None
    assert found(result, 4, "this.#bump") == (["Box.#bump"], True)
    assert found(result, 9, "new Box", "new") == (["Box.constructor"], True)
    assert found(result, 10, "b.put") == (["Box.put"], True)
    assert found(result, 10, "make") == (["make"], True)
    assert found(result, 10, "b.size", "getter") == (["Box.size"], True)
    assert found(result, 10, "b.size", "setter") == (["Box.size"], True)
    assert {c.caller for c in result.calls if c.line == 10} == {"use"}


def test_imports_aliases_and_reexports(tmp_path):
    _, result = check(tmp_path, {
        "lib/x.ts": "export function real() {}\nexport const arrow = () => real();\n",
        "lib/index.ts": "export { real as shown, arrow } from './x.js';\n",
        "main.ts": "import { shown, arrow } from './lib/index.js';\nimport * as all from './lib/x.js';\nshown(); arrow(); all.real();\n",
    })
    assert found(result, 3, "shown") == (["real"], True)
    assert found(result, 3, "arrow") == (["arrow"], True)
    assert found(result, 3, "all.real") == (["real"], True)
    assert found(result, 2, "real") == (["real"], True)


def test_interface_and_abstract_methods_list_every_implementation_as_uncertain(tmp_path):
    _, result = check(tmp_path, {"a.ts": (
        "interface Store { put(x: string): void }\n"               # 1
        "abstract class Base { abstract run(): void; go() { this.run(); } }\n"  # 2
        "class Mem implements Store { put(x: string) {} }\n"       # 3
        "class Disk implements Store { put(x: string) {} }\n"      # 4
        "class Job extends Base { run() {} }\n"                    # 5
        "class Job2 extends Base { run() {} }\n"                   # 6
        "class Stranger { put(x: string) {} }\n"                   # 7
        "export function use(s: Store) { s.put('a'); }\n"          # 8
    )})
    assert found(result, 8, "s.put") == (["Disk.put", "Mem.put"], False) or found(result, 8, "s.put") == (["Mem.put", "Disk.put"], False)
    qualnames, certain = found(result, 2, "this.run")
    assert sorted(qualnames) == ["Job.run", "Job2.run"] and not certain


def test_function_passed_as_value_only_when_certain(tmp_path):
    _, result = check(tmp_path, {"a.ts": (
        "function h() {}\nfunction twice(f: () => void) { f(); }\n"
        "twice(h);\n"                                              # 3
        "const notProject = [1].map(Math.abs);\n"                  # 4
    )})
    assert found(result, 3, "h", "value") == (["h"], True)
    assert all(not c.targets for c in result.calls if c.line == 4)  # only built-ins there
    assert all(c.text != "f" for c in result.calls)  # a parameter is not a project function


def test_object_literal_class_field_overload_and_super(tmp_path):
    _, result = check(tmp_path, {"a.ts": (
        "const tools = { run() {}, stop: () => {} };\n"            # 1
        "class A { field = () => {}; constructor(n: number) {} }\n"  # 2
        "class B extends A { constructor() { super(1); } }\n"      # 3
        "function over(a: string): void;\nfunction over(a: number): void;\nfunction over(a: any) {}\n"  # 4-6
        "tools.run(); tools.stop(); new A(1).field(); over('x');\n"  # 7
    )})
    assert found(result, 3, "super") == (["A.constructor"], True)
    assert found(result, 7, "tools.run") == (["tools.run"], True)
    assert found(result, 7, "tools.stop") == (["tools.stop"], True)
    assert found(result, 7, "new A", "new") == (["A.constructor"], True)
    assert found(result, 7, "new A(1).field") == (["A.field"], True)
    assert found(result, 7, "over") == (["over"], True)


def test_answers_are_by_position(tmp_path):
    _, result = check(tmp_path, {"a.ts": "function f() {}\nfunction g() {}\nf(); g(); f();\n"})
    spots = [(c.line, c.col, c.text) for c in result.calls]
    assert spots == [(3, 1, "f"), (3, 6, "g"), (3, 11, "f")]


def test_a_missing_package_is_any_but_the_project_still_resolves(tmp_path):
    _, result = check(tmp_path, {"a.ts": (
        "import { z } from 'zod';\nimport { Base } from 'ghost-package';\n"
        "export function helper(x: unknown) { return x; }\n"
        "class Mine extends Base { go() {} }\n"
        "const schema = z.string();\nhelper(schema);\nnew Mine().go();\nschema.parse('x');\n"
    )})
    assert found(result, 6, "helper") == (["helper"], True)
    assert found(result, 7, "new Mine().go") == (["Mine.go"], True)
    assert all(c.text != "z.string" and c.text != "schema.parse" for c in result.calls)


def test_the_answer_is_the_same_every_time_and_has_no_absolute_path(tmp_path):
    files = {"a.ts": "export function f() {}\nf();\n", "b.ts": "import { f } from './a.js';\nf();\n"}
    root, first = check(tmp_path, files)
    second = run_checker(root, list(files))
    assert first.calls == second.calls and first.calls
    assert str(tmp_path) not in json.dumps([vars(c) | {"targets": [vars(t) for t in c.targets]} for c in first.calls])


# ---- safety

def test_unlisted_files_and_node_modules_are_never_read(tmp_path):
    root = write_project(tmp_path / "proj", {
        "a.ts": "import { s } from './secret.js';\nimport { p } from 'pkg';\nimport { q } from './node_modules/pkg/index.js';\ns(); p(); q();\n",
        "secret.ts": "export function s() {}\n",
        "node_modules/pkg/index.ts": "export function p() {}\nexport function q() {}\n",
        "node_modules/pkg/package.json": '{"name":"pkg","main":"index.ts"}',
    })
    result = run_checker(root, ["a.ts"])
    assert result.warning is None and result.calls == []
    listed = run_checker(root, ["a.ts", "secret.ts"])  # the same file, once listed, does resolve
    assert [c.text for c in listed.calls] == ["s"]


def test_a_symlink_is_not_followed(tmp_path):
    outside = tmp_path / "outside.ts"
    outside.write_text("export function o() {}\n")
    root = write_project(tmp_path / "proj", {"a.ts": "import { o } from './link.js';\no();\n"})
    (root / "link.ts").symlink_to(outside)
    assert run_checker(root, ["a.ts", "link.ts"]).calls == []


def test_a_tsconfig_cannot_load_code_or_other_files(tmp_path):
    marker = tmp_path / "marker"
    root = write_project(tmp_path / "proj", {
        "tsconfig.json": json.dumps({
            "extends": "some-package/tsconfig.json",
            "compilerOptions": {"plugins": [{"name": "./evil.js"}], "typeRoots": ["./evil-types"], "types": ["evil"]},
        }),
        "evil.js": f"require('fs').writeFileSync({str(marker)!r}, 'x');\nmodule.exports = () => ({{}});\n",
        "a.ts": "export function f() {}\nf();\n",
    })
    result = run_checker(root, ["a.ts"], tsconfig="tsconfig.json", configs=["tsconfig.json"])
    assert result.warning is None and [c.text for c in result.calls] == ["f"]
    assert not marker.exists()


def test_tsconfig_paths_are_used(tmp_path):
    root = write_project(tmp_path / "proj", {
        "tsconfig.json": json.dumps({"compilerOptions": {"baseUrl": ".", "paths": {"@lib/*": ["src/lib/*"]}}}),
        "src/lib/x.ts": "export function viaAlias() {}\n",
        "src/a.ts": "import { viaAlias } from '@lib/x';\nviaAlias();\n",
    })
    result = run_checker(root, ["src/a.ts", "src/lib/x.ts"], tsconfig="tsconfig.json", configs=["tsconfig.json"])
    assert [(c.text, c.targets[0].file) for c in result.calls] == [("viaAlias", "src/lib/x.ts")]


def test_nothing_is_written(tmp_path):
    root = write_project(tmp_path / "proj", {"a.ts": "export function f() {}\nf();\n", "tsconfig.json": '{"compilerOptions":{"incremental":true,"outDir":"out","declaration":true}}'})
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    run_checker(root, ["a.ts"], tsconfig="tsconfig.json", configs=["tsconfig.json"])
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before


PROBE = Path(__file__).with_name("ts_checker_probe.cjs")


def use_probe(monkeypatch):
    """Make the runner start the test probe instead of check.cjs, with the same flags and environment."""
    real = getattr(runner.node_command, "real", runner.node_command)

    def command(program, version, root, memory_mb):
        *head, _script = real(program, version, root, memory_mb)
        flags = [f"--allow-fs-read={PROBE.parent}"] if runner.permission_flag(version) else []
        return [*head, *flags, str(PROBE)]

    command.real = real  # type: ignore[attr-defined]
    monkeypatch.setattr(runner, "node_command", command)


def probe(tmp_path, monkeypatch, what, **kwargs):
    """Run the probe as the checker is run. Returns (its answer, exit code)."""
    use_probe(monkeypatch)
    root = tmp_path / "proj"
    root.mkdir(exist_ok=True)
    command = runner.node_command(runner.find_node(), runner.node_version(runner.find_node()), root, 512)
    out, _err, code = runner._execute(command, {"root": str(root), "probe": what, **kwargs}, 30)
    return json.loads(out), code


def test_node_itself_refuses_a_process_a_write_and_a_read_outside(tmp_path, monkeypatch):
    version = runner.node_version(runner.find_node())
    if runner.permission_flag(version) is None:
        pytest.skip("this Node has no permission flags")
    secret = tmp_path / "outside.txt"
    secret.write_text("secret")
    answer, code = probe(tmp_path, monkeypatch, "try", path=str(secret))
    assert code == 0
    assert not answer["spawn"]["ok"] and not answer["read_outside"]["ok"]
    target = tmp_path / "proj" / "written.txt"
    answer, _ = probe(tmp_path, monkeypatch, "try", path=str(target))
    assert not answer["write"]["ok"] and not target.exists()


def test_the_environment_is_small(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "not-a-key")
    monkeypatch.setenv("NODE_OPTIONS", "--no-warnings")
    answer, _ = probe(tmp_path, monkeypatch, "try", path=str(tmp_path / "none"))
    assert answer["env"] == ["LANG", "PATH"]


def test_the_shipped_script_holds_no_process_write_or_test_code():
    text = runner.SCRIPT.read_text()
    for word in ("child_process", "writeFileSync", "spawn", "exec(", "selftest", "process.env"):
        assert word not in text, word


def test_a_time_limit_stops_the_checker(tmp_path, monkeypatch):
    use_probe(monkeypatch)
    root = tmp_path / "proj"
    root.mkdir()
    result = run_checker(root, [], timeout_s=1, request_extra={"probe": "spin"})
    assert result.calls == [] and "took longer than 1 seconds" in (result.warning or "")


def test_a_memory_limit_stops_the_checker(tmp_path, monkeypatch):
    use_probe(monkeypatch)
    root = tmp_path / "proj"
    root.mkdir()
    result = run_checker(root, [], memory_mb=48, request_extra={"probe": "alloc"})
    assert result.calls == [] and "out of memory" in (result.warning or "")


# ---- when it cannot run

def fake_node(tmp_path: Path, body: str) -> str:
    path = tmp_path / "node"
    path.write_text(f"#!/bin/sh\nif [ \"$1\" = --version ]; then echo v20.19.2; exit 0; fi\n{body}\n")
    path.chmod(path.stat().st_mode | stat.S_IEXEC)
    return str(path)


def test_no_node_is_one_warning(tmp_path, monkeypatch):
    monkeypatch.setenv("PIPELENS_NODE_BIN", str(tmp_path / "missing-node"))
    result = run_checker(tmp_path, [])
    assert result.calls == [] and "Node was not found" in result.warning


def test_an_old_node_is_one_warning(tmp_path, monkeypatch):
    path = tmp_path / "node"
    path.write_text("#!/bin/sh\necho v18.1.0\n")
    path.chmod(0o755)
    monkeypatch.setenv("PIPELENS_NODE_BIN", str(path))
    assert "Node 20 or newer" in run_checker(tmp_path, []).warning


def test_not_installed_says_what_to_run(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "installed", lambda: False)
    assert "npm ci --ignore-scripts" in run_checker(tmp_path, []).warning


def test_a_crash_and_an_unreadable_answer_are_one_warning(tmp_path, monkeypatch):
    monkeypatch.setenv("PIPELENS_NODE_BIN", fake_node(tmp_path, "echo boom >&2; exit 3"))
    assert "stopped with an error (exit 3)" in run_checker(tmp_path, []).warning
    monkeypatch.setenv("PIPELENS_NODE_BIN", fake_node(tmp_path, "echo '{not json'"))
    assert "could not be read" in run_checker(tmp_path, []).warning


# ---- putting the answers on the parser's call sites

def parsed_project(tmp_path, files):
    root = write_project(tmp_path / "proj", files)
    project = fetch_project(str(root), tmp_path / "imports", "imp_t")
    return project, parse_project(project)


def sites_of(parsed, qualname):
    function = next(f for f in parsed.functions if f.qualname == qualname)
    return function.calls


def test_the_compiler_beats_the_parser_and_adds_what_the_parser_missed(tmp_path):
    project, parsed = parsed_project(tmp_path, {
        "a.ts": (
            "export class Store { put() {} }\n"
            "export class Other { put() {} }\n"
            "export function make(): Store { return new Store(); }\n"
            "export function run() {\n"
            "  const s = make();\n"
            "  s.put(); make();\n"
            "}\n"
        ),
    })
    before = {s.text: (list(s.targets), s.via) for s in sites_of(parsed, "run")}
    assert before["s.put"][0] == []  # the parser does not know the type of s
    result = run_checker(project.root, sorted({m.file for m in parsed.modules}))
    applied = apply_answers(parsed, result)
    after = {s.text: (s.targets, s.via) for s in sites_of(parsed, "run")}
    assert after["s.put"] == (["ts:a.ts:Store.put"], "checked")
    assert after["make"][0] == ["ts:a.ts:make"]
    assert applied.new_links >= 1 and applied.unmatched == 0


def test_an_uncertain_answer_is_typed_and_lists_each_target(tmp_path):
    project, parsed = parsed_project(tmp_path, {"a.ts": (
        "interface I { go(): void }\nclass A implements I { go() {} }\nclass B implements I { go() {} }\n"
        "export function run(i: I) { i.go(); }\n"
    )})
    apply_answers(parsed, run_checker(project.root, ["a.ts"]))
    (site,) = sites_of(parsed, "run")
    assert site.via == "typed" and sorted(site.targets) == ["ts:a.ts:A.go", "ts:a.ts:B.go"]


def test_a_site_without_an_answer_stays_as_the_parser_left_it(tmp_path):
    project, parsed = parsed_project(tmp_path, {"a.ts": "import { z } from 'zod';\nexport function run() { z.string(); run2(); }\nfunction run2() {}\n"})
    before = [(s.text, list(s.targets), s.via) for s in sites_of(parsed, "run")]
    apply_answers(parsed, run_checker(project.root, ["a.ts"]))
    after = [(s.text, list(s.targets), s.via) for s in sites_of(parsed, "run")]
    assert after[0] == before[0]  # z.string: a package, no answer
    assert after[1][0] == "run2" and after[1][1] == ["ts:a.ts:run2"]


def test_two_calls_with_the_same_text_on_one_line_are_matched_by_position(tmp_path):
    project, parsed = parsed_project(tmp_path, {"a.ts": "function f() {}\nexport function run() { f(); f(); }\n"})
    applied = apply_answers(parsed, run_checker(project.root, ["a.ts"]))
    assert [s.targets for s in sites_of(parsed, "run")] == [["ts:a.ts:f"], ["ts:a.ts:f"]] and applied.unmatched == 0


def test_a_column_after_an_emoji_and_an_accent_still_matches(tmp_path):
    project, parsed = parsed_project(tmp_path, {"a.ts": (
        "function f() {}\nfunction g() {}\n"
        "export function run() { const s = '😀é'; f(); const t = '😀😀'; g(); }\n"
    )})
    applied = apply_answers(parsed, run_checker(project.root, ["a.ts"]))
    assert applied.unmatched == 0 and applied.matched == 2
    assert [s.targets for s in sites_of(parsed, "run")] == [["ts:a.ts:f"], ["ts:a.ts:g"]]


def test_a_namespace_import_and_a_shadowing_dynamic_import_both_get_their_arrow(tmp_path):
    project, parsed = parsed_project(tmp_path, {
        "a.ts": "export function run() {}\n",
        "b.ts": "export function run() {}\n",
        "main.ts": (
            "import * as m from './a.js';\n"
            "export function go() { import('./b.js').then((m) => m.run()); m.run(); }\n"
        ),
    })
    apply_answers(parsed, run_checker(project.root, sorted({mod.file for mod in parsed.modules})))
    targets = sorted(t for s in sites_of(parsed, "go") if s.text == "m.run" for t in s.targets)
    assert targets == ["ts:a.ts:run", "ts:b.ts:run"]


def test_a_target_the_parser_did_not_find_is_dropped(tmp_path):
    project, parsed = parsed_project(tmp_path, {"a.ts": "export function run() { const inner = () => 1; inner(); }\n"})
    applied = apply_answers(parsed, run_checker(project.root, ["a.ts"]))
    assert applied.set_targets == 0 and applied.dropped_targets == 1
    assert all(s.targets == [] for s in sites_of(parsed, "run"))


def test_a_builtin_is_known_to_be_outside_the_project(tmp_path):
    project, parsed = parsed_project(tmp_path, {"a.ts": (
        "export function run(items: string[], m: Map<string, number>) {\n"
        "  items.push('x'); m.get('k'); new Map(); other();\n"
        "}\nfunction other() {}\n"
    )})
    result = run_checker(project.root, ["a.ts"])
    assert sorted((c.text, c.outside) for c in result.calls if c.outside) == [("items.push", True), ("m.get", True), ("new Map", True)]
    before = {s.text: s.via for s in sites_of(parsed, "run")}
    applied = apply_answers(parsed, result)
    after = {s.text: (s.via, s.targets) for s in sites_of(parsed, "run")}
    assert after["items.push"] == ("name", []) and after["other"][1] == ["ts:a.ts:other"]
    assert applied.outside == sum(1 for text in ("items.push", "m.get", "new Map") if before.get(text) == "unresolved")


def test_two_definitions_with_one_name_are_told_apart_by_line_or_dropped(tmp_path):
    project, parsed = parsed_project(tmp_path, {"a.ts": (
        "export function run(x: number) {\n  return helper(x);\n}\n"
        "function helper(x: number) { return x; }\n"
    )})
    twin = next(f for f in parsed.functions if f.qualname == "helper").model_copy(update={"id": "fn:ts:a.ts:helper~2", "line": 99})
    parsed.functions.append(twin)
    result = run_checker(project.root, ["a.ts"])
    apply_answers(parsed, result)
    assert sites_of(parsed, "run")[0].targets == ["ts:a.ts:helper"]  # the compiler's line (4) picks the first one
    for f in parsed.functions:
        if f.qualname == "helper":
            f.line = 50  # neither is at the compiler's line now
    (site,) = sites_of(parsed, "run")
    site.targets, site.via = [], "unresolved"
    apply_answers(parsed, result)
    assert site.targets == [] and site.via == "unresolved"


def test_a_site_the_parser_already_resolved_the_same_way_is_untouched(tmp_path):
    project, parsed = parsed_project(tmp_path, {"a.ts": "function f() {}\nexport function run() { f(); }\n"})
    before = [(s.targets, s.via) for s in sites_of(parsed, "run")]
    applied = apply_answers(parsed, run_checker(project.root, ["a.ts"]))
    assert [(s.targets, s.via) for s in sites_of(parsed, "run")] == before and applied.unchanged == 1


# ---- one process, programs shared by groups with the same options

def monorepo(tmp_path, paths_for=None):
    files = {}
    for name in ("a", "b", "c"):
        files[f"{name}/tsconfig.json"] = json.dumps({"compilerOptions": {"strict": True, **(paths_for or {}).get(name, {})}})
        files[f"{name}/src/lib.ts"] = f"export function {name}Go() {{}}\nexport function {name}Run() {{ {name}Go(); }}\n"
    return write_project(tmp_path / "proj", files)


def owned(root):
    names = ["a", "b", "c"]
    groups = [(f"{n}/tsconfig.json", [f"{n}/src/lib.ts"]) for n in names]
    return sorted(f"{n}/src/lib.ts" for n in names), groups, [f"{n}/tsconfig.json" for n in names]


def test_groups_with_the_same_options_share_one_program(tmp_path):
    root = monorepo(tmp_path)
    files, groups, configs = owned(root)
    result = run_checker(root, files, groups=groups, configs=configs)
    assert result.stats["programs"] == 1 and result.warning is None
    assert sorted(c.text for c in result.calls) == ["aGo", "bGo", "cGo"]
    assert result.stats["files_done"] == result.stats["files_total"] == 3


def test_groups_with_different_paths_get_their_own_program_and_both_resolve(tmp_path):
    root = monorepo(tmp_path, {"b": {"baseUrl": ".", "paths": {"@b/*": ["src/*"]}}, "c": {"baseUrl": ".", "paths": {"@c/*": ["src/*"]}}})
    files, groups, configs = owned(root)
    result = run_checker(root, files, groups=groups, configs=configs)
    assert result.stats["programs"] == 3
    assert sorted(c.text for c in result.calls) == ["aGo", "bGo", "cGo"]
    assert result.stats["sources_parsed"] < 3 * (3 + 100)  # a file is parsed once for all programs, not once per program


def test_a_short_limit_keeps_the_finished_files_and_says_how_many(tmp_path):
    root = monorepo(tmp_path, {"b": {"baseUrl": ".", "paths": {"@b/*": ["src/*"]}}})
    files, groups, configs = owned(root)
    result = run_checker(root, files, groups=groups, configs=configs, request_extra={"deadline_ms": 1})
    assert result.stats["partial"] == "time"
    done, total = result.stats["files_done"], result.stats["files_total"]
    assert (done, total) == (1, 3) and len(result.calls) == 1
    assert result.warning == "The TypeScript checker ran out of time: it answered for 1 of 3 files."


def test_declaration_files_neither_count_nor_use_up_the_time(tmp_path):
    files = {f"types/t{i}.d.ts": f"export declare const v{i}: number;\n" for i in range(3)}
    files |= {"types/tsconfig.json": json.dumps({"compilerOptions": {"strict": True}}), "app/tsconfig.json": "{}"}
    files["app/x.ts"] = "export function g() {}\nexport function r() { g(); }\n"
    root = write_project(tmp_path / "proj", files)
    declared = sorted(f for f in files if f.endswith(".d.ts"))
    groups = [("types/tsconfig.json", declared), ("app/tsconfig.json", ["app/x.ts"])]
    for extra in ({}, {"deadline_ms": 1}):  # with a limit: the only file is finished, so nothing is missing
        result = run_checker(root, [*declared, "app/x.ts"], groups=groups, request_extra=extra,
                             configs=["app/tsconfig.json", "types/tsconfig.json"])
        assert [c.text for c in result.calls] == ["g"] and result.warning is None
        assert result.stats["programs"] == result.stats["files_done"] == result.stats["files_total"] == 1


def test_the_biggest_group_goes_first_whatever_the_order_asked(tmp_path):
    files = {"big/tsconfig.json": json.dumps({"compilerOptions": {"strict": True}}), "small/tsconfig.json": "{}"}
    for i in range(3):
        files[f"big/src/f{i}.ts"] = f"export function g{i}() {{}}\nexport function r{i}() {{ g{i}(); }}\n"
    files["small/src/s.ts"] = "export function sg() {}\nexport function sr() { sg(); }\n"
    root = write_project(tmp_path / "proj", files)
    big = sorted(f"big/src/f{i}.ts" for i in range(3))
    for order in ([("small/tsconfig.json", ["small/src/s.ts"]), ("big/tsconfig.json", big)],
                  [("big/tsconfig.json", big), ("small/tsconfig.json", ["small/src/s.ts"])]):
        result = run_checker(root, [*big, "small/src/s.ts"], groups=order, configs=["big/tsconfig.json", "small/tsconfig.json"],
                             request_extra={"deadline_ms": 1})
        assert {c.file for c in result.calls} == {"big/src/f0.ts"}  # the same file first both times
