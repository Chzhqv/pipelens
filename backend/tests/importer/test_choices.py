"""Choices: where code goes one of several ways by a name, in each language. Nothing is run."""

from pathlib import Path

import pytest

from pipelens.importer.facts import Choice
from tests.importer.helpers import facts_of, write_project

CARGO = '[package]\nname = "demo"\nversion = "0.1.0"\nedition = "2021"\n'
Found = list[tuple[str, list[tuple[list[str], int, int]]]]


def choices_of(tmp_path: Path, files: dict[str, str], name: str) -> list[Choice]:
    graph = facts_of(write_project(tmp_path / "demo", files))
    return next(f for f in graph.functions if f.name == name).choices


def short(choices: list[Choice]) -> Found:
    return [(c.on, [(b.labels, b.line, b.end_line) for b in c.branches]) for c in choices]


def ts(tmp_path: Path, body: str) -> Found:
    return short(choices_of(tmp_path, {"a.ts": "export function run(cmd: any, kind: any) {\n" + body + "}\n"}, "run"))


def py(tmp_path: Path, body: str) -> Found:
    return short(choices_of(tmp_path, {"a.py": "def run(cmd, kind):\n" + body}, "run"))


def rs(tmp_path: Path, body: str) -> Found:
    source = "pub fn run(cmd: Cmd, kind: &str) {\n" + body + "}\n"
    return short(choices_of(tmp_path, {"Cargo.toml": CARGO, "src/lib.rs": source}, "run"))


# --------------------------------------------------------------------------- TypeScript


def test_ts_switch_with_shared_bodies_constants_and_default(tmp_path):
    body = (
        "  switch (cmd.kind) {\n"  # 2
        '    case "a":\n'  # 3
        '    case "b": {\n'
        "      f();\n"
        "      break;\n"
        "    }\n"
        "    case Kind.Post:\n"  # 8
        "      g();\n"
        "      break;\n"
        "    case LIMIT: return h();\n"  # 11
        "    case 7:\n"
        "      break;\n"
        "    default:\n"  # 14
        "      h();\n"
        "  }\n"
    )
    assert ts(tmp_path, body) == [
        ("cmd.kind", [(["a", "b"], 3, 7), (["Post"], 8, 10), (["LIMIT"], 11, 11), ([], 12, 13), ([], 14, 15)])
    ]


def test_ts_else_if_chain_ends_each_branch_above_the_next(tmp_path):
    body = (
        '  if (cmd === "a" || cmd === "x") {\n'  # 2
        "    f();\n"
        '  } else if ("b" == cmd) {\n'  # 4
        "    g();\n"
        "  } else if (cmd === Kind.C) {\n"  # 6
        "    h();\n"
        "  } else {\n"  # 8
        "    f();\n"
        "  }\n"
    )
    assert ts(tmp_path, body) == [("cmd", [(["a", "x"], 2, 3), (["b"], 4, 5), (["C"], 6, 7), ([], 8, 10)])]


def test_ts_early_returns_count_together(tmp_path):
    body = '  if (cmd === "a") return f();\n  g();\n  if (cmd === "b") {\n    g();\n  }\n  if (cmd === "c") return h();\n'
    assert ts(tmp_path, body) == [("cmd", [(["a"], 2, 2), (["b"], 4, 6), (["c"], 7, 7)])]


def test_ts_nested_choices_are_separate_and_the_outer_one_is_first(tmp_path):
    inner = "".join(f'        case "{n}": f(); break;\n' for n in ("x", "y", "z"))
    body = (
        "  switch (cmd) {\n"
        '    case "a":\n      switch (kind) {\n' + inner + "      }\n      break;\n"
        '    case "b": g(); break;\n    case "c": h(); break;\n  }\n'
    )
    assert [c[0] for c in ts(tmp_path, body)] == ["cmd", "kind"]


@pytest.mark.parametrize(
    "body",
    [
        '  switch (cmd) {\n    case "a": f(); break;\n    case "b": g(); break;\n    default: h();\n  }\n',  # two names
        "  switch (cmd) {\n    case 1: f();\n    case true: g();\n    case null: h();\n    case /x/: h();\n  }\n",
        '  switch (cmd) { case "a": f(); break; case "b": g(); break; case "c": h(); }\n',  # one line
        '  if (cmd === "a") {\n    f();\n  } else if (kind === "b") {\n    g();\n  } else if (cmd === "c") {\n    h();\n  }\n',
        '  if (cmd !== "a") f();\n  if (cmd !== "b") g();\n  if (cmd !== "c") h();\n',
        '  if (typeof cmd === "string") f();\n  if (typeof cmd === "object") g();\n  if (typeof cmd === "number") h();\n',
        "  switch (cmd) {\n    case `a${kind}`: f();\n    case `b${kind}`: g();\n    case `c${kind}`: h();\n  }\n",
        "  switch (cmd) {\n    case kind: f();\n    case kind.name: g();\n    case other: h();\n  }\n",  # variables
    ],
)
def test_ts_what_is_not_a_choice(tmp_path, body):
    assert ts(tmp_path, body) == []


def test_ts_choices_belong_to_the_function_its_calls_belong_to(tmp_path):
    """An inline callback is part of the function it is written in; top-level code has its own."""
    switch = 'switch (m) {\n case "a": f(); break;\n case "b": f(); break;\n case "c": f(); break;\n}\n'
    source = (
        "function f() {}\n"
        "export function run(on: any) {\n  on((m: string) => {\n" + switch + "  });\n}\n"
        'server.on("message", (m: string) => {\n  fetch("https://example.com");\n' + switch + "});\n"
    )
    files = {"a.ts": source}
    assert [c.on for c in choices_of(tmp_path, files, "run")] == ["m"]
    top = choices_of(tmp_path, files, "<module>")
    assert [c.on for c in top] == ["m"] and top[0].line > 11


# --------------------------------------------------------------------------- Python


def test_python_match(tmp_path):
    body = (
        "    match cmd.kind:\n"  # 2
        '        case "a" | "b":\n'
        "            f()\n"
        "        case Kind.Post if kind:\n"  # 5
        "            g()\n"
        '        case "c" as name:\n'
        "            h()\n"
        "        case 3 | None:\n"  # 9
        "            h()\n"
        "        case _:\n"
        "            h()\n"
    )
    assert py(tmp_path, body) == [
        ("cmd.kind", [(["a", "b"], 3, 4), (["Post"], 5, 6), (["c"], 7, 8), ([], 9, 10), ([], 11, 12)])
    ]


def test_python_elif_chain_with_in_and_or(tmp_path):
    body = (
        '    if cmd in ("a", "b"):\n        f()\n'
        '    elif cmd == "c" or cmd == "d":\n        g()\n'
        "    elif kind:\n        g()\n"
        "    elif cmd == Kind.E:\n        h()\n"
        "    else:\n        h()\n"
    )
    assert py(tmp_path, body) == [
        ("cmd", [(["a", "b"], 2, 3), (["c", "d"], 4, 5), ([], 6, 7), (["E"], 8, 9), ([], 11, 11)])
    ]


def test_python_early_returns_also_inside_a_block(tmp_path):
    body = "    for cmd in kind:\n" + "".join(f'        if cmd == "{n}":\n            return f()\n' for n in "abc")
    assert py(tmp_path, body) == [("cmd", [(["a"], 3, 4), (["b"], 5, 6), (["c"], 7, 8)])]


@pytest.mark.parametrize(
    "body",
    [
        '    if cmd == "a":\n        f()\n    elif cmd == "b":\n        g()\n    else:\n        h()\n',
        "    if cmd == 1:\n        f()\n    elif cmd == 2:\n        g()\n    elif cmd == 3:\n        h()\n",
        '    if cmd == "a": f()\n    if cmd == "b": g()\n    if kind == "c": h()\n',
        "    if cmd is None:\n        f()\n    elif cmd == True:\n        g()\n    elif cmd == kind:\n        h()\n",
    ],
)
def test_python_what_is_not_a_choice(tmp_path, body):
    assert py(tmp_path, body) == []


# --------------------------------------------------------------------------- Rust


def test_rust_match_on_variants_strings_and_options(tmp_path):
    body = (
        "    match cmd {\n"
        "        Commands::Add { name } => add(name),\n"  # 3
        "        Commands::List(args) | Commands::Show => {\n"
        "            list();\n"
        "        }\n"
        "        Commands::Quit => quit(),\n"
        "        other => help(other),\n"
        "    }\n"
        "    match kind.get(1) {\n"  # 10
        '        Some("a") => f(),\n'
        '        Some("b") => g(),\n'
        "        Some(Kind::C) => h(),\n"
        "        Some(x) => h(),\n"
        "        None => h(),\n"
        "    }\n"
    )
    assert rs(tmp_path, body) == [
        ("cmd", [(["Add"], 3, 3), (["List", "Show"], 4, 6), (["Quit"], 7, 7), ([], 8, 8)]),
        ("kind.get()", [(["a"], 11, 11), (["b"], 12, 12), (["C"], 13, 13), ([], 14, 14), ([], 15, 15)]),
    ]


def test_rust_if_chain_and_early_returns(tmp_path):
    chain = (
        '    if kind == "a" {\n        f();\n'
        '    } else if kind == "b" {\n        g();\n'
        "    } else if kind == Kind::C {\n        h();\n    }\n"
    )
    assert rs(tmp_path, chain) == [("kind", [(["a"], 2, 3), (["b"], 4, 5), (["C"], 6, 8)])]
    early = "".join(f'    if kind == "{n}" {{\n        return f();\n    }}\n' for n in "abc")
    assert rs(tmp_path, early) == [("kind", [(["a"], 2, 4), (["b"], 5, 7), (["c"], 8, 10)])]


@pytest.mark.parametrize(
    "body",
    [
        "    match kind {\n        1 => f(),\n        2..=5 => g(),\n        true => h(),\n        x => h(),\n    }\n",
        "    match cmd {\n        Ok(x) => f(),\n        Err(e) => g(),\n        None => h(),\n    }\n",
        '    match kind { "a" => f(), "b" => g(), "c" => h(), _ => h() }\n',
    ],
)
def test_rust_what_is_not_a_choice(tmp_path, body):
    assert rs(tmp_path, body) == []
