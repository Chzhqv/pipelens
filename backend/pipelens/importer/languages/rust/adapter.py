"""The Rust adapter: tree-sitter-rust parsing, Cargo.toml manifests, Rust frameworks.

Nothing is built or run: no cargo, no rustc. See plan "walkthrough, stage 3", section 4.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pipelens.importer.facts import FileImport, FunctionFact
from pipelens.importer.languages.base import BaseAdapter, Manifests, ParsedProject
from pipelens.importer.languages.rust.detect import TABLE
from pipelens.importer.languages.rust.imports import rust_file_imports
from pipelens.importer.languages.rust.link import link_rust
from pipelens.importer.languages.rust.manifests import RustManifests, read_cargo
from pipelens.importer.languages.rust.parse import TAG, parse_rust_file

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject
    from pipelens.importer.graph import FunctionIndex

TEST_FOLDERS = frozenset({"tests", "benches", "examples"})


class RustAdapter(BaseAdapter):
    name = "rust"
    id_tag = TAG  # "fn:rs:src/bot.rs:Bot::reply"
    extensions = frozenset({".rs"})
    skip_dirs = frozenset({"target"})  # Cargo's build output
    llm_http = TABLE

    def is_test_file(self, rel_path: str) -> bool:
        """Integration tests, benchmarks and examples of a crate (tests/ is skipped for every language)."""
        return any(part in TEST_FOLDERS for part in rel_path.split("/")[:-1])

    def skip_file(self, rel_path: str, head: bytes) -> str | None:
        if rel_path.rsplit("/", 1)[-1] == "build.rs":
            return "a Cargo build script (build.rs)."
        return None

    def read_manifests(self, project: FetchedProject) -> Manifests:
        return read_cargo(project)

    def parse_file(self, project: FetchedProject, manifests: Manifests, file: str, out: ParsedProject) -> None:
        assert isinstance(manifests, RustManifests)
        parse_rust_file(project, manifests, file, out)

    def link(self, project: FetchedProject, manifests: Manifests, out: ParsedProject) -> None:
        assert isinstance(manifests, RustManifests)
        link_rust(manifests, out)

    def entry_points(self, manifests: Manifests, out: ParsedProject, index: FunctionIndex) -> dict[str, list[str]]:
        assert isinstance(manifests, RustManifests)
        known = {f.id for f in out.functions}
        return {fn_id: list(reasons) for fn_id, reasons in manifests.roots.items() if fn_id in known}

    def file_imports(self, project: FetchedProject, manifests: Manifests, out: ParsedProject) -> list[FileImport]:
        assert isinstance(manifests, RustManifests)
        return rust_file_imports(project, manifests, sorted(manifests.files))

    def is_public(self, function: FunctionFact) -> bool:
        """`pub` (not `pub(crate)` or `pub(super)`); the parser keeps the visibility with the attributes."""
        return function.kind != "module" and "pub" in function.decorators
