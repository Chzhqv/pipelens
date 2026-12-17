"""D3.1: language adapters. The Python results stay byte-identical; a second adapter plugs in.

If a sample changes on purpose, rewrite the snapshots with the commands in
test_support_bot.py and `same_bytes_flow` below.
"""

import ast
from pathlib import Path

import pytest

from pipelens.importer import languages
from pipelens.importer.facts import CallSite, ExternalCall, FunctionFact, ModuleFact
from pipelens.importer.fetch import FetchError, fetch_project
from pipelens.importer.languages.base import (
    BaseAdapter,
    CallTable,
    LanguageAdapter,
    Manifests,
    fact_id,
    match_dotted,
)
from pipelens.importer.languages.python.adapter import PythonAdapter
from pipelens.importer.name import ModelUnavailable, build_prompt
from pipelens.importer.pipeline import import_project
from tests.importer.helpers import NO_ENTRY_LIB, SUPPORT_BOT, facts_of, write_project

HERE = Path(__file__).parent
IMPORTER = Path(languages.__file__).resolve().parents[1]


# --------------------------------------------------------------------------- same bytes as before


async def _no_llm(messages, model):
    raise ModelUnavailable("no llm")


async def same_bytes_flow(folder: Path, tmp_path: Path) -> str:
    """The map flow with a fixed import id and plain (fallback) names."""
    result = await import_project(str(folder), tmp_path / "imports", "imp_snapshot", llm=_no_llm)
    return result.flow.model_dump_json(indent=2) + "\n"


@pytest.mark.parametrize("folder", [SUPPORT_BOT, NO_ENTRY_LIB], ids=lambda f: f.name)
def test_facts_are_byte_identical_to_the_snapshot(folder):
    snapshot = HERE / f"{folder.name}.facts.json"
    assert facts_of(folder).to_json() == snapshot.read_text()


@pytest.mark.parametrize("folder", [SUPPORT_BOT, NO_ENTRY_LIB], ids=lambda f: f.name)
async def test_map_flow_is_byte_identical_to_the_snapshot(folder, tmp_path):
    snapshot = HERE / f"{folder.name}.flow.json"
    assert await same_bytes_flow(folder, tmp_path) == snapshot.read_text()


def test_python_prompt_has_no_language_field():
    assert '"language"' not in build_prompt(facts_of(SUPPORT_BOT))


# --------------------------------------------------------------------------- the registry


def test_lookup_by_extension():
    python = languages.adapter_for("pkg/mod.py")
    assert isinstance(python, PythonAdapter)
    assert isinstance(python, LanguageAdapter)  # the class meets the protocol
    assert languages.language_of("src/a/b.py") == "python"
    assert languages.extensions() == [".cjs", ".js", ".jsx", ".mjs", ".py", ".rs", ".ts", ".tsx"]
    assert languages.files_word() == "source"


@pytest.mark.parametrize("file", ["notes.txt", "Makefile", "a.pyc", "py"])
def test_unknown_extension_has_no_adapter(file):
    assert languages.adapter_for(file) is None
    assert languages.language_of(file) == ""


def test_python_ids_have_no_tag_and_tagged_ids_cannot_collide():
    assert PythonAdapter().id_tag == ""
    assert fact_id("fn", "fk", "src/a.fake", "Greeter.hi") == "fn:fk:src/a.fake:Greeter.hi"
    assert fact_id("mod", "fk", "src/a.fake") == "mod:fk:src/a.fake"


# --------------------------------------------------------------------------- a second adapter


class FakeAdapter(BaseAdapter):
    """A toy language: "fn NAME" starts a function, "call NAME" calls one, "ai" calls a model.

    Calls are left unresolved by parse_file and resolved across files by link().
    """

    name = "fake"
    id_tag = "fk"
    extensions = frozenset({".fake", ".fk2"})
    skip_dirs = frozenset({"fake_cache"})
    test_dirs = frozenset({"__fake_tests__"})
    llm_http = CallTable(functions={"fakeai.complete": ("fakeai", "llm_call")})

    def language_of(self, file):
        return "fake2" if file.endswith(".fk2") else "fake"

    def is_test_file(self, rel_path):
        return rel_path.endswith(".spec.fake")

    def skip_file(self, rel_path, head):
        return "generated file." if head.startswith(b"# @generated") else None

    def read_manifests(self, project):
        return Manifests(scripts={"go": "start"})

    def parse_file(self, project, manifests, file, out):
        out.modules.append(ModuleFact(id=fact_id("mod", self.id_tag, file), name=file, file=file))
        current = None
        for number, line in enumerate((project.root / file).read_text().splitlines(), start=1):
            word, _, arg = line.strip().partition(" ")
            if word == "fn":
                current = FunctionFact(
                    id=fact_id("fn", self.id_tag, file, arg),
                    module=file,
                    qualname=arg,
                    name=arg,
                    file=file,
                    line=number,
                    end_line=number,
                )
                out.functions.append(current)
            elif current is not None:
                current.end_line = number
                if word == "call":
                    current.calls.append(CallSite(text=arg, line=number, via="unresolved"))
                elif word == "ai":
                    match = match_dotted(self.llm_http, "fakeai.complete")
                    out.external_calls.append(
                        ExternalCall(
                            id=f"call:{current.id.removeprefix('fn:')}#1",
                            kind=match.kind,
                            library=match.library,
                            api=match.api,
                            function=current.id,
                            file=file,
                            line=number,
                            end_line=number,
                        )
                    )

    def link(self, project, manifests, out):
        mine = {f.name: f.id.removeprefix("fn:") for f in out.functions if f.id.startswith("fn:fk:")}
        for function in out.functions:
            for site in function.calls:
                if site.via == "unresolved" and site.text in mine:
                    site.targets, site.via = [mine[site.text]], "name"

    def entry_points(self, manifests, out, index):
        roots = {}
        for name, target in manifests.scripts.items():
            for function in out.functions:
                if function.id.startswith("fn:fk:") and function.name == target:
                    roots[function.id] = [f"fake script '{name}'"]
        return roots

    def is_public(self, function):
        return not function.name.startswith("_")


@pytest.fixture
def with_fake(monkeypatch):
    monkeypatch.setattr(languages, "ADAPTERS", [PythonAdapter(), FakeAdapter()])


MIXED = {
    "app.py": "import requests\n\ndef main():\n    helper()\n\ndef helper():\n    requests.get('https://x.test')\n",
    "greet.fake": "fn start\n  call hello\n  call nowhere\nfn _unused\n",
    "lib/hello.fk2": "fn hello\n  ai\n",
    "gen.fake": "# @generated\nfn junk\n",
    "greet.spec.fake": "fn spec\n",
    "__fake_tests__/t.fake": "fn t\n",
    "fake_cache/c.fake": "fn c\n",
    "notes.txt": "fn not_code\n",
}


def test_registry_lookup_with_a_second_adapter(with_fake):
    assert isinstance(languages.adapter_for("lib/hello.fk2"), FakeAdapter)
    assert isinstance(FakeAdapter(), LanguageAdapter)
    assert [languages.language_of(f) for f in ("a.py", "a.fake", "a.fk2", "a.txt")] == ["python", "fake", "fake2", ""]
    assert languages.extensions() == [".fake", ".fk2", ".py"]
    assert languages.files_word() == "source"


def test_listing_uses_every_adapter_and_warns_about_skipped_files(with_fake, tmp_path):
    project = write_project(tmp_path / "mixed", MIXED)
    fetched = fetch_project(str(project), tmp_path / "imports", "imp_1")
    assert fetched.files == ["app.py", "greet.fake", "lib/hello.fk2"]
    assert [(w.code, w.file, w.message) for w in fetched.warnings] == [
        ("file_skipped", "gen.fake", "Skipped: generated file.")
    ]
    with_tests = fetch_project(str(project), tmp_path / "imports", "imp_2", include_tests=True)
    assert "greet.spec.fake" in with_tests.files and "__fake_tests__/t.fake" in with_tests.files
    assert fetched.import_root == fetched.root


def test_parse_loop_link_ids_and_entry_points_of_two_languages(with_fake, tmp_path):
    graph = facts_of(write_project(tmp_path / "mixed", MIXED))
    ids = [f.id for f in graph.functions]
    assert ids == ["fn:app.main", "fn:app.helper", "fn:fk:greet.fake:start", "fn:fk:lib/hello.fk2:hello"]
    roots = {r.function: r.reasons for r in graph.roots}
    assert roots == {"fn:app.main": ["main() function"], "fn:fk:greet.fake:start": ["fake script 'go'"]}
    edges = {(e.caller, e.callee, e.confidence) for e in graph.edges}
    assert ("fn:fk:greet.fake:start", "fn:fk:lib/hello.fk2:hello", "exact") in edges  # linked across files
    start = next(f for f in graph.functions if f.name == "start")
    assert [(c.text, c.via, c.targets) for c in start.calls][1] == ("nowhere", "unresolved", [])
    assert len([e for e in graph.edges if e.caller == "fn:fk:greet.fake:start"]) == 1  # no edge for "nowhere"
    calls = {(c.id, c.library) for c in graph.external_calls}
    assert calls == {("call:fk:lib/hello.fk2:hello#1", "fakeai"), ("call:app.helper#1", "requests")}
    prompt = build_prompt(graph)
    assert '"language": "fake2"' in prompt and '"language": "python"' in prompt


def test_public_fallback_asks_each_adapter(with_fake, tmp_path):
    project = write_project(tmp_path / "lib", {"util.py": "def tidy():\n    pass\n", "x.fake": "fn shown\nfn _hidden\n"})
    graph = facts_of(project)
    assert graph.no_entry_points
    assert {r.function for r in graph.roots} == {"fn:util.tidy", "fn:fk:x.fake:shown"}


def test_messages_say_source_files_once_there_is_a_second_language(with_fake, tmp_path):
    (tmp_path / "empty").mkdir()
    with pytest.raises(FetchError, match=r"^No source files found in .*\.fake, \.fk2, \.py files"):
        fetch_project(str(tmp_path / "empty"), tmp_path / "imports", "imp_1")


# --------------------------------------------------------------------------- never runs code


FORBIDDEN_MODULES = {"subprocess", "runpy", "multiprocessing", "ctypes", "importlib", "pty"}
FORBIDDEN_CALLS = {"exec", "eval", "compile", "__import__", "execfile"}
FORBIDDEN_OS = {"system", "popen", "fork", "forkpty", "posix_spawn", "posix_spawnp", "startfile"}
FORBIDDEN_OS_PREFIXES = ("exec", "spawn")
FORBIDDEN_ATTRS = {"create_subprocess_exec", "create_subprocess_shell"}


def _importer_files() -> list[Path]:
    files = sorted(IMPORTER.rglob("*.py"))
    assert IMPORTER / "fetch.py" in files and IMPORTER / "languages" / "python" / "parse.py" in files
    return files


def _problems(path: Path) -> list[str]:
    tree = ast.parse(path.read_text())
    found: list[str] = []
    for node in ast.walk(tree):
        names: list[str] = []
        if isinstance(node, ast.Import):
            names = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names = [node.module or ""]
            if node.module == "os":
                names += [f"os.{alias.name}" for alias in node.names]
        for name in names:
            top = name.split(".")[0]
            last = name.rsplit(".", 1)[-1]
            if top in FORBIDDEN_MODULES or (top == "os" and "." in name and _bad_os(last)):
                found.append(f"{path.name}:{node.lineno} imports {name}")
        if isinstance(node, ast.Attribute):
            is_os = isinstance(node.value, ast.Name) and node.value.id == "os"
            if (is_os and _bad_os(node.attr)) or node.attr in FORBIDDEN_ATTRS:
                found.append(f"{path.name}:{node.lineno} uses .{node.attr}")
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
            found.append(f"{path.name}:{node.lineno} calls {node.func.id}()")
    return found


def _bad_os(name: str) -> bool:
    return name in FORBIDDEN_OS or name.startswith(FORBIDDEN_OS_PREFIXES)


def test_importer_package_starts_no_process_except_git_clone():
    for path in _importer_files():
        problems = _problems(path)
        if path == IMPORTER / "fetch.py":
            # the only exception: `import subprocess` for clone_repo's `git clone`
            assert problems == [p for p in problems if "imports subprocess" in p], problems
            assert len(problems) == 1, problems
            _check_fetch_uses_subprocess_only_for_git_clone(path)
        elif path == IMPORTER / "languages" / "typescript" / "checker" / "runner.py":
            # the second exception: starts the TypeScript checker (Node), which reads only the listed files
            assert len(problems) == 1 and "imports subprocess" in problems[0], problems
            _check_checker_runner_starts_only_the_fixed_script(path)
        else:
            assert problems == [], problems


def _check_checker_runner_starts_only_the_fixed_script(path: Path) -> None:
    tree = ast.parse(path.read_text())
    functions = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    users = {
        name
        for name, function in functions.items()
        for node in ast.walk(function)
        if isinstance(node, ast.Name) and node.id == "subprocess"
    }
    assert users == {"node_version", "_execute", "_kill"}
    assert _shell_problems(tree) == []
    version_runs = [n for n in ast.walk(functions["node_version"]) if isinstance(n, ast.Call) and ast.unparse(n.func) == "subprocess.run"]
    assert len(version_runs) == 1 and ast.unparse(version_runs[0].args[0]) == "[program, '--version']"
    execute = ast.unparse(functions["_execute"])
    assert "cwd=CHECKER_DIR" in execute and "subprocess.Popen(command," in execute
    # the command comes only from node_command, whose last item is the fixed script of our package
    assert ast.unparse(functions["node_command"].body[-1]) == "return [*command, str(SCRIPT)]"
    assert any(ast.unparse(n) == "SCRIPT = CHECKER_DIR / 'check.cjs'" for n in tree.body)
    calls = [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, ast.Call) and ast.unparse(n.func) == "_execute"]
    assert len(calls) == 1 and calls[0].startswith("_execute(command,")
    assert "command = node_command(program, version, root, memory_mb)" in ast.unparse(functions["run_checker"])


def _shell_problems(tree: ast.AST) -> list[str]:
    """Calls that pass shell=... to anything, or spread **kwargs into a subprocess call."""
    found: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        in_subprocess = ast.unparse(node.func).startswith("subprocess.")
        for keyword in node.keywords:
            if keyword.arg == "shell" or (keyword.arg is None and in_subprocess):
                found.append(f"line {node.lineno}: {ast.unparse(node.func)} with {keyword.arg or '**kwargs'}")
    return found


def _check_fetch_uses_subprocess_only_for_git_clone(path: Path) -> None:
    tree = ast.parse(path.read_text())
    functions = {n.name: n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    users = {
        name
        for name, function in functions.items()
        for node in ast.walk(function)
        if isinstance(node, ast.Name) and node.id == "subprocess"
    }
    assert users == {"clone_repo"}
    clone = ast.unparse(functions["clone_repo"])
    runs = [n for n in ast.walk(functions["clone_repo"]) if isinstance(n, ast.Call) and ast.unparse(n.func) == "subprocess.run"]
    assert len(runs) == 1
    assert 'command = ["git", "clone"' in clone.replace("'", '"')


def test_the_shell_rule_finds_shell_true_and_spread_keywords():
    bad = ast.parse("import subprocess\nsubprocess.run(['a'], shell=True)\nsubprocess.Popen(['a'], **opts)\nos.system2('x', shell=False)\n")
    assert len(_shell_problems(bad)) == 3
    assert _shell_problems(ast.parse("subprocess.run(['a'], cwd='.')\nf(**opts)\n")) == []


def test_the_rule_finds_what_it_forbids(tmp_path):
    bad = tmp_path / "bad.py"
    bad.write_text("import os, subprocess\nfrom os import system\nos.popen('x')\neval('1')\nos.execv('a', [])\n")
    assert len(_problems(bad)) == 5
