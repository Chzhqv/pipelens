"""Which project file each TypeScript / JavaScript file imports, with the line.

Counts `import ... from "x"`, `export ... from "x"`, `import("x")`, `require("x")` and `import x = require("x")`.
The path is resolved like the linker does (`paths`, `baseUrl`, built `.js` files back to their source). A package,
or a path that names no project file, gives nothing. Files are only read, inside the project.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pipelens.importer.facts import FileImport
from pipelens.importer.languages.typescript import detect
from pipelens.importer.languages.typescript.manifests import TsManifests
from pipelens.importer.languages.typescript.parse import parse_source, text_of, walk
from pipelens.importer.source import OutsideProject, resolve_inside

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject


def ts_file_imports(project: FetchedProject, manifests: TsManifests, files: list[str]) -> list[FileImport]:
    """The project files each given file imports, in file and line order."""
    found: list[FileImport] = []
    for file in files:
        try:
            source = resolve_inside(project.root, file).read_bytes()
        except (OSError, OutsideProject):
            continue
        seen: set[tuple[int, str]] = set()
        for line, spec in _specifiers(parse_source(source, file).root_node):
            resolved = manifests.resolve(file, spec)
            if resolved[0] == "file" and resolved[1] != file and (line, resolved[1]) not in seen:
                seen.add((line, resolved[1]))
                found.append(FileImport(file=file, target=resolved[1], line=line, text=spec))
    return sorted(found, key=lambda i: (i.file, i.line, i.target))


def _specifiers(root) -> list[tuple[int, str]]:  # noqa: ANN001  (a tree-sitter node)
    """(line, module path as written) for every import, export-from and require in the file."""
    found: list[tuple[int, str]] = []
    for node in walk(root):
        if node.type in ("import_statement", "export_statement"):
            source = node.child_by_field_name("source")
            if source is not None and source.type == "string":
                found.append((node.start_point.row + 1, detect.string_value(source)))
        elif node.type == "call_expression":
            function = node.child_by_field_name("function")
            args = detect.arguments_of(node)
            is_load = function is not None and (function.type == "import" or text_of(function) == "require")
            if is_load and len(args) == 1 and args[0].type == "string":
                found.append((node.start_point.row + 1, detect.string_value(args[0])))
        elif node.type == "import_require_clause":
            source = next((c for c in node.named_children if c.type == "string"), None)
            if source is not None:
                found.append((node.start_point.row + 1, detect.string_value(source)))
    return found
