"""Which project file imports which, per language. Small fixtures, nothing from the network."""

from pathlib import Path

from pipelens.importer.pipeline import collect_all
from tests.importer.helpers import write_project


def imports_of(root: Path) -> list[tuple[str, str, int]]:
    _, _, facts = collect_all(str(root), root / "_unused", "imp_test")
    return [(i.file, i.target, i.line) for i in facts.file_imports]


def test_python_imports_modules_packages_and_relative_names(tmp_path):
    write_project(tmp_path, {
        "app/__init__.py": "",
        "app/main.py": "import os\nimport app.util\nfrom app import models\nfrom .util import helper\nfrom . import util\n",
        "app/util.py": "def helper():\n    return 1\n",
        "app/models.py": "from app.util import helper\n",
        "app/sub/__init__.py": "",
        "app/sub/deep.py": "from .. import models\nfrom ..util import helper\nfrom app.missing import nothing\n",
    })
    found = imports_of(tmp_path)
    assert ("app/main.py", "app/util.py", 2) in found
    assert ("app/main.py", "app/models.py", 3) in found
    assert ("app/main.py", "app/util.py", 4) in found and ("app/main.py", "app/util.py", 5) in found
    assert ("app/sub/deep.py", "app/models.py", 1) in found and ("app/sub/deep.py", "app/util.py", 2) in found
    assert not any(target == "os" for _, target, _ in found)
    # `from app.missing import nothing` names no module of the project: it falls back to the package app
    assert ("app/sub/deep.py", "app/__init__.py", 3) in found


def test_python_in_a_subfolder_package_is_found_by_its_real_name(tmp_path):
    write_project(tmp_path, {
        "backend/pkg/__init__.py": "",
        "backend/pkg/a.py": "from pkg.b import f\n",
        "backend/pkg/b.py": "def f():\n    return 1\n",
    })
    assert ("backend/pkg/a.py", "backend/pkg/b.py", 1) in imports_of(tmp_path)


def test_typescript_import_export_from_dynamic_import_and_require(tmp_path):
    write_project(tmp_path, {
        "package.json": "{}",
        "tsconfig.json": '{"compilerOptions": {"baseUrl": ".", "paths": {"@lib/*": ["src/lib/*"]}}}',
        "src/a.ts": 'import { b } from "./b.js";\nexport * from "./c";\nimport x from "@lib/d";\nimport fs from "node:fs";\n'
                    'import "react";\nasync function f() {\n  const m = await import("./e");\n  require("./g.cjs");\n}\n',
        "src/b.ts": "export const b = 1;\n",
        "src/c.ts": "export const c = 1;\n",
        "src/lib/d.ts": "export default 1;\n",
        "src/e.ts": "export const e = 1;\n",
        "src/g.cjs": "module.exports = 1;\n",
    })
    found = [i for i in imports_of(tmp_path) if i[0] == "src/a.ts"]
    assert found == [
        ("src/a.ts", "src/b.ts", 1),
        ("src/a.ts", "src/c.ts", 2),
        ("src/a.ts", "src/lib/d.ts", 3),
        ("src/a.ts", "src/e.ts", 7),
        ("src/a.ts", "src/g.cjs", 8),
    ]


def test_rust_mod_declarations_and_use_crate(tmp_path):
    write_project(tmp_path, {
        "Cargo.toml": '[package]\nname = "demo"\nversion = "0.1.0"\n',
        "src/main.rs": "mod bot;\nmod handlers;\nuse std::fmt;\nfn main() {}\n",
        "src/bot.rs": "use crate::handlers::route;\nuse crate::handlers::{billing, other::Thing};\npub fn run() {}\n",
        "src/handlers/mod.rs": "pub mod billing;\npub mod other;\npub fn route() {}\n",
        "src/handlers/billing.rs": "use super::route;\nuse crate::bot::run;\npub fn bill() {}\n",
        "src/handlers/other.rs": "pub struct Thing;\n",
    })
    found = imports_of(tmp_path)
    assert ("src/main.rs", "src/bot.rs", 1) in found and ("src/main.rs", "src/handlers/mod.rs", 2) in found
    assert ("src/bot.rs", "src/handlers/mod.rs", 1) in found
    assert ("src/bot.rs", "src/handlers/billing.rs", 2) in found and ("src/bot.rs", "src/handlers/other.rs", 2) in found
    assert ("src/handlers/mod.rs", "src/handlers/billing.rs", 1) in found
    assert ("src/handlers/billing.rs", "src/handlers/mod.rs", 1) in found
    assert ("src/handlers/billing.rs", "src/bot.rs", 2) in found
    assert not any(target.startswith("std") for _, target, _ in found)


def test_imports_never_leave_the_project(tmp_path):
    outside = tmp_path / "outside"
    write_project(outside, {"secret.ts": "export const s = 1;\n"})
    project = write_project(tmp_path / "proj", {"package.json": "{}", "a.ts": 'import { s } from "../outside/secret";\n'})
    assert imports_of(project) == []
