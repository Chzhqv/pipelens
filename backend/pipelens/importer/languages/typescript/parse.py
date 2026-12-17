"""Parse one TypeScript or JavaScript file with tree-sitter and collect its facts.

What becomes a function fact: function declarations; arrow and function expressions bound
to `const`/`let`/`var`, `export default`, `module.exports` or `exports.x`; class methods
(and class fields holding a function); methods of top-level object literals; route handlers
written inline in `app.get("/path", (req, res) => ...)`, named like "GET /path". Inline
callbacks belong to the function they are written in; a function written inline in a
top-level call (`tool({ execute })`, `server.on("connection", cb)`) belongs to the top-level
code. A project function handed to a call by name (`socket.on("message", onMessage)`,
`{ tools: { search } }`) gets a likely arrow, "is handed to"; see `_handed_site`.
Top-level code that calls an LLM or HTTP API becomes a `<module>` fact, as in Python.

A call's target is worked out in two steps. Here: what the name at its start means in this
file (a local function, an import, `this`, a typed variable, a package). In `link.py`,
after all files: which project function that is (imports and re-exports followed). A call
parsing cannot follow is kept with no targets and `via="unresolved"`.

Ids: "fn:ts:<file>:<qualname>", "cls:ts:<file>:<qualname>", "mod:ts:<file>".

Simplifications (v1):
- A variable's type is what `new X()` / a client factory gave it, or its `: X` annotation.
- Names declared inside a function shadow top-level names only for plain calls.
- Parts of a file that do not parse (ERROR nodes) are left out, with a warning.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from functools import cache
from typing import TYPE_CHECKING, Literal

import tree_sitter
import tree_sitter_javascript
import tree_sitter_typescript
from tree_sitter import Node

from pipelens.importer.facts import CallSite, ClassFact, ExternalCall, FunctionFact, ImportNote, ModuleFact
from pipelens.importer.languages.base import ParsedProject, fact_id
from pipelens.importer.languages.typescript import detect
from pipelens.importer.languages.typescript.manifests import Resolved, TsManifests
from pipelens.importer.source import OutsideProject, resolve_inside

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject

TAG = "ts"
MAX_TEXT_CHARS = 120
FUNCTION_NODES = frozenset(
    {
        "function_declaration",
        "generator_function_declaration",
        "function_expression",
        "function",
        "generator_function",
        "arrow_function",
        "method_definition",
    }
)
CLASS_NODES = frozenset({"class_declaration", "abstract_class_declaration", "class"})
SKIP_IN_TOP_LEVEL = FUNCTION_NODES | CLASS_NODES | {"decorator"}
CALL_NODES = frozenset({"call_expression", "new_expression"})
WRAPPERS = frozenset({"parenthesized_expression", "await_expression", "non_null_expression", "as_expression",
                      "satisfies_expression", "type_assertion"})
LITERALS = frozenset({"string", "template_string", "number", "array", "object", "regex", "true", "false", "null"})
ROUTE_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options", "all"})
APP_TYPES = frozenset(
    {
        "express.default",
        "express",
        "express.Router",
        "express.default.Router",
        "fastify.default",
        "fastify",
        "fastify.fastify",
        "fastify.Fastify",
        "hono.Hono",
    }
)
NEST_METHODS = {"Get": "GET", "Post": "POST", "Put": "PUT", "Delete": "DELETE", "Patch": "PATCH",
                "Head": "HEAD", "Options": "OPTIONS", "All": "ALL"}
GLOBALS = frozenset(
    "console JSON Math Object Array Promise String Number Boolean Date RegExp Error TypeError RangeError "
    "SyntaxError Map Set WeakMap WeakSet Symbol BigInt Reflect Proxy Intl parseInt parseFloat isNaN isFinite "
    "setTimeout setInterval clearTimeout clearInterval setImmediate queueMicrotask structuredClone "
    "encodeURIComponent decodeURIComponent encodeURI decodeURI process Buffer URL URLSearchParams "
    "globalThis window document fetch Response Request Headers AbortController TextEncoder TextDecoder "
    "atob btoa crypto performance require alert WebSocket".split()
)
GRAMMARS = {".ts": "typescript", ".mts": "typescript", ".cts": "typescript", ".tsx": "tsx"}


@cache
def _language(grammar: str) -> tree_sitter.Language:
    if grammar == "typescript":
        return tree_sitter.Language(tree_sitter_typescript.language_typescript())
    if grammar == "tsx":
        return tree_sitter.Language(tree_sitter_typescript.language_tsx())
    return tree_sitter.Language(tree_sitter_javascript.language())


def grammar_of(file: str) -> str:
    suffix = "." + file.rsplit(".", 1)[-1] if "." in file else ""
    return GRAMMARS.get(suffix, "javascript")


def parse_source(source: bytes, file: str) -> tree_sitter.Tree:
    """A new parser per file: parsers are not shared between threads."""
    return tree_sitter.Parser(_language(grammar_of(file))).parse(source)


# --------------------------------------------------------------------------- what a name means


@dataclass(frozen=True)
class Callee:
    """The start of a call, as far as this file can tell. `link.py` finishes it.

    base "name": a top-level name of the file (a function, class, object or import), then attrs.
    base "this": a method of the class (or object literal) `name` that the call is written in.
    base "super": the base class of class `name`.
    base "dispatch": every function in the object literal `name` (`handlers[kind]()`).
    """

    base: Literal["name", "this", "super", "dispatch"]
    name: str
    attrs: tuple[str, ...] = ()
    new: bool = False


@dataclass
class Local:
    """A top-level name of a file."""

    kind: Literal["function", "class", "object", "import"]
    qualname: str = ""  # function / class / object
    props: dict[str, Callee | str] = field(default_factory=dict)  # object: key -> reference or method qualname
    target: Resolved | None = None  # import: the file or package
    imported: str = ""  # import: "default", "*" (namespace or require) or a name


@dataclass
class FileInfo:
    """One file's names, exports and unfinished calls, kept for `link` and `entry_points`."""

    file: str
    locals: dict[str, Local] = field(default_factory=dict)
    exports: dict[str, tuple[str, str] | tuple[str, Resolved, str]] = field(default_factory=dict)
    star_exports: list[str] = field(default_factory=list)
    commonjs: bool = False
    module_value: str | None = None  # `module.exports = <name>`: that local name
    classes: dict[str, ClassFact] = field(default_factory=dict)
    class_bases: dict[str, Callee] = field(default_factory=dict)
    field_types: dict[str, dict[str, Callee | str]] = field(default_factory=dict)  # class -> field -> type
    pending: list[tuple[CallSite, Callee, str]] = field(default_factory=list)  # site, callee, via if found
    routes: list[tuple[Callee | str, str]] = field(default_factory=list)  # handler (or function id), reason
    use_server: bool = False  # a 'use server' file
    server_functions: list[str] = field(default_factory=list)  # functions with 'use server' in their body
    function_ids: dict[str, str] = field(default_factory=dict)  # qualname -> fact id
    positions: list[tuple[CallSite, int, int]] = field(default_factory=list)  # site, line, column (UTF-16, from 1)


def text_of(node: Node | None) -> str:
    return (node.text or b"").decode("utf-8", errors="replace") if node is not None else ""


def short(node: Node) -> str:
    return " ".join(text_of(node).split())[:MAX_TEXT_CHARS]


def line_of(node: Node) -> int:
    return node.start_point.row + 1


def column_of(source: bytes, node: Node) -> int:
    """Where the node starts on its line, from 1, in UTF-16 units as the TypeScript compiler counts (tree-sitter counts bytes)."""
    line_start = source.rfind(b"\n", 0, node.start_byte) + 1
    prefix = source[line_start : node.start_byte].decode("utf-8", errors="replace")
    return len(prefix.encode("utf-16-le")) // 2 + 1


def end_line_of(node: Node) -> int:
    return node.end_point.row + 1


def children(node: Node) -> list[Node]:
    """Named children, without comments and without parts that did not parse."""
    return [c for c in node.named_children if c.type not in ("comment", "ERROR")]


def walk(node: Node, skip: frozenset[str] = frozenset({"decorator"})) -> Iterator[Node]:
    """Every named node under `node` (itself included), never into ERROR nodes or `skip` types."""
    stack = [node]
    while stack:
        current = stack.pop()
        if current.type == "ERROR" or (current is not node and current.type in skip):
            continue
        yield current
        stack.extend(reversed(current.named_children))


def unwrap(node: Node | None) -> Node | None:
    while node is not None and node.type in WRAPPERS:
        inner = children(node)
        node = inner[0] if inner else None
    return node


def is_function(node: Node | None) -> bool:
    return node is not None and node.type in FUNCTION_NODES


# --------------------------------------------------------------------------- one file


def parse_ts_file(project: FetchedProject, manifests: TsManifests, file: str, out: ParsedProject) -> None:
    """Add the facts of one file to `out`. Parts that do not parse become a warning."""
    try:
        source = resolve_inside(project.root, file).read_bytes()
    except (OSError, OutsideProject) as exc:
        out.warnings.append(ImportNote(code="file_skipped", file=file, message=f"Could not read: {exc}"))
        return
    tree = parse_source(source, file)
    root = tree.root_node
    if root.has_error:
        broken = next((n for n in _walk_all(root) if n.type == "ERROR" or n.is_missing), root)
        message = "Syntax error: the parts of this file that could not be parsed are left out."
        out.warnings.append(ImportNote(code="syntax_error", file=file, line=line_of(broken), message=message))
    info = FileInfo(file=file)
    manifests.infos[file] = info
    _FileParser(manifests, info, out, root, file, source).run()


def _walk_all(node: Node) -> Iterator[Node]:
    stack = [node]
    while stack:
        current = stack.pop()
        yield current
        stack.extend(reversed(current.children))


@dataclass
class _Scope:
    """What names mean inside one function."""

    class_name: str | None = None  # for this.x(): the class
    object_name: str | None = None  # for this.x() in an object-literal method
    types: dict[str, Callee | str] = field(default_factory=dict)  # variable -> project type or package dotted
    inner: set[str] = field(default_factory=set)  # functions declared inside
    shadowed: set[str] = field(default_factory=set)  # parameters and local variables
    # (name, key in info.locals, declaring node id, start, end) for a dynamic import's names, valid in start..end
    dynamic: list[tuple[str, str, int, int, int]] = field(default_factory=list)
    declared: list[tuple[str, int, int, int]] = field(default_factory=list)  # (name, declaring node id, start, end)


class _FileParser:
    def __init__(self, manifests: TsManifests, info: FileInfo, out: ParsedProject, root: Node, file: str, source: bytes = b""):
        self.source = source
        self.manifests = manifests
        self.info = info
        self.out = out
        self.root = root
        self.file = file
        self.module_id = fact_id("mod", TAG, file)
        self.statements = children(root)
        self.constants: dict[str, str] = {}
        self.module_types: dict[str, Callee | str] = {}
        self.top_nodes: set[int] = set()  # ids of nodes that became facts (not top-level code)
        self.inline_functions: list[Node] = []  # functions written inline in top-level calls
        self.route_args: set[int] = set()  # ids of route handlers given by name
        self.reassigned = {
            text_of(n.child_by_field_name("left"))
            for n in walk(root)
            if n.type in ("assignment_expression", "augmented_assignment_expression")
        }

    # ---- the file

    def run(self) -> None:
        self._collect_names()
        module = ModuleFact(
            id=self.module_id,
            name=self.file,
            file=self.file,
            docstring=self._module_doc(),
            imports=self._import_summary(),
        )
        self.out.modules.append(module)
        for statement in self.statements:
            self._add_statement(statement)
        top_calls = self._top_level_calls()
        if self.file in self.manifests.run_files:
            scope = self._top_level_scope()
            sites = [
                self._call_site(call, scope)[0] if call.type in CALL_NODES else self._handed_site(call, scope)
                for call in top_calls
            ]
            module.entry_calls = [site for site in sites if site is not None]
        self._add_module_code(top_calls)

    def _module_doc(self) -> str:
        """A /** */ comment at the very top, followed by an empty line."""
        nodes = [n for n in self.root.named_children]
        if not nodes or nodes[0].type != "comment" or not text_of(nodes[0]).startswith("/**"):
            return ""
        following = nodes[1] if len(nodes) > 1 else None
        if following is not None and following.start_point.row <= nodes[0].end_point.row + 1:
            return ""
        return clean_doc(text_of(nodes[0]))

    def _import_summary(self) -> dict[str, str]:
        summary = {}
        for name, local in self.info.locals.items():
            if local.kind == "import" and local.target is not None:
                summary[name] = f"{local.target[1]}:{local.imported}"
        return dict(sorted(summary.items()))

    # ---- names (pass 1)

    def _collect_names(self) -> None:
        for statement in self.statements:
            node = statement
            if node.type == "export_statement":
                self._collect_export(node)
                node = node.child_by_field_name("declaration") or node.child_by_field_name("value")
                if node is None:
                    continue
            if node.type == "import_statement":
                self._collect_import(node)
            elif node.type in ("function_declaration", "generator_function_declaration"):
                name = text_of(node.child_by_field_name("name"))
                if name:
                    self.info.locals.setdefault(name, Local("function", qualname=name))
            elif node.type in ("class_declaration", "abstract_class_declaration"):
                name = text_of(node.child_by_field_name("name"))
                if name:
                    self.info.locals.setdefault(name, Local("class", qualname=name))
            elif node.type in ("lexical_declaration", "variable_declaration"):
                for declarator in children(node):
                    if declarator.type == "variable_declarator":
                        self._collect_declarator(declarator)
            elif node.type == "expression_statement":
                self._collect_commonjs(node)
            elif node.type == "import_alias" or node.type == "import_require_clause":
                continue
        if self.statements and self.statements[0].type == "expression_statement":
            first = unwrap(children(self.statements[0])[0]) if children(self.statements[0]) else None
            if first is not None and first.type == "string" and detect.string_value(first) == "use server":
                self.info.use_server = True
        for statement in self.statements:  # module-level variable types, after all names are known
            node = statement.child_by_field_name("declaration") if statement.type == "export_statement" else statement
            if node is not None and node.type in ("lexical_declaration", "variable_declaration"):
                self._infer_types(node, self.module_types, top=True)

    def _collect_import(self, node: Node) -> None:
        source = node.child_by_field_name("source")
        if source is None:
            return
        target = self.manifests.resolve(self.file, detect.string_value(source))
        clause = next((c for c in children(node) if c.type == "import_clause"), None)
        if clause is None:
            require = next((c for c in children(node) if c.type == "import_require_clause"), None)
            if require is not None:  # import x = require("y")
                name = next((c for c in children(require) if c.type == "identifier"), None)
                if name is not None:
                    self.info.locals[text_of(name)] = Local("import", target=target, imported="*")
            return
        for part in children(clause):
            if part.type == "identifier":
                self.info.locals[text_of(part)] = Local("import", target=target, imported="default")
            elif part.type == "namespace_import":
                name = next((c for c in children(part) if c.type == "identifier"), None)
                if name is not None:
                    self.info.locals[text_of(name)] = Local("import", target=target, imported="*")
            elif part.type == "named_imports":
                for spec in children(part):
                    if spec.type != "import_specifier":
                        continue
                    name = spec.child_by_field_name("name")
                    alias = spec.child_by_field_name("alias") or name
                    imported = detect.string_value(name) if name is not None and name.type == "string" else text_of(name)
                    self.info.locals[text_of(alias)] = Local("import", target=target, imported=imported)

    def _require_target(self, node: Node | None) -> Resolved | None:
        """`require("x")` or `import("x")` -> what "x" means."""
        node = unwrap(node)
        if node is None or node.type != "call_expression":
            return None
        function = node.child_by_field_name("function")
        args = detect.arguments_of(node)
        if text_of(function) not in ("require", "import") or len(args) != 1 or args[0].type != "string":
            return None
        return self.manifests.resolve(self.file, detect.string_value(args[0]))

    def _collect_declarator(self, declarator: Node) -> None:
        name_node = declarator.child_by_field_name("name")
        value = unwrap(declarator.child_by_field_name("value"))
        required = self._require_target(value)
        if required is not None and name_node is not None:
            for name, imported in _import_bindings(name_node):  # const { a, b: c } = require("x")
                self.info.locals[name] = Local("import", target=required, imported=imported)
            return
        if name_node is None or name_node.type != "identifier" or value is None:
            return
        name = text_of(name_node)
        if is_function(value):
            self.info.locals.setdefault(name, Local("function", qualname=name))
        elif value.type in ("class", "class_expression"):
            self.info.locals.setdefault(name, Local("class", qualname=name))
        elif value.type == "object":
            self.info.locals.setdefault(name, Local("object", qualname=name, props=self._object_props(name, value)))
        else:
            constant = detect.literal(value, {})
            if constant is not None and declarator.parent is not None and "const" in text_of(declarator.parent)[:6]:
                self.constants[name] = constant

    def _object_props(self, name: str, node: Node) -> dict[str, Callee | str]:
        props: dict[str, Callee | str] = {}
        for child in children(node):
            if child.type == "method_definition":
                key = text_of(child.child_by_field_name("name"))
                props[key] = f"{name}.{key}"
            elif child.type == "pair":
                key_node, value = child.child_by_field_name("key"), unwrap(child.child_by_field_name("value"))
                key = detect.string_value(key_node) if key_node is not None and key_node.type == "string" else text_of(key_node)
                if is_function(value):
                    props[key] = f"{name}.{key}"
                elif value is not None and value.type in ("identifier", "member_expression"):
                    callee = self._static_callee(value)
                    if callee is not None:
                        props[key] = callee
            elif child.type == "shorthand_property_identifier":
                props[text_of(child)] = Callee("name", text_of(child))
        return props

    def _static_callee(self, node: Node) -> Callee | None:
        """`a` or `a.b.c` written outside any function: a reference to a top-level name."""
        attrs: list[str] = []
        while node.type == "member_expression":
            attrs.append(text_of(node.child_by_field_name("property")))
            node = node.child_by_field_name("object")
        if node.type != "identifier":
            return None
        return Callee("name", text_of(node), tuple(reversed(attrs)))

    def _collect_export(self, node: Node) -> None:
        source = node.child_by_field_name("source")
        target = self.manifests.resolve(self.file, detect.string_value(source)) if source is not None else None
        clause = next((c for c in children(node) if c.type == "export_clause"), None)
        is_default = any(c.type == "default" for c in node.children)
        declaration = node.child_by_field_name("declaration")
        value = node.child_by_field_name("value")
        if clause is not None:
            for spec in children(clause):
                name = text_of(spec.child_by_field_name("name"))
                alias = text_of(spec.child_by_field_name("alias")) or name
                if target is not None:
                    self.info.exports[alias] = ("from", target, name)
                else:
                    self.info.exports[alias] = ("local", name)
        elif target is not None:  # export * from "x", export * as ns from "x"
            namespace = next((c for c in children(node) if c.type == "namespace_export"), None)
            if namespace is not None:
                alias = text_of(next(iter(children(namespace)), None))
                self.info.exports[alias] = ("from", target, "*")
            elif target[0] == "file":
                self.info.star_exports.append(target[1])
        elif declaration is not None:
            for name in self._declared_names(declaration):
                self.info.exports["default" if is_default else name] = ("local", name)
        elif value is not None:
            value = unwrap(value)
            if value is not None and value.type == "identifier":
                self.info.exports["default"] = ("local", text_of(value))
            elif value is not None and (is_function(value) or value.type in ("class", "class_expression")):
                own = text_of(value.child_by_field_name("name")) or "default"
                kind = "function" if is_function(value) else "class"
                self.info.locals.setdefault(own, Local(kind, qualname=own))
                self.info.exports["default"] = ("local", own)
            elif value is not None and value.type == "object":
                self.info.locals.setdefault("default", Local("object", "default", self._object_props("default", value)))
                self.info.exports["default"] = ("local", "default")

    def _declared_names(self, node: Node) -> list[str]:
        if node.type in ("lexical_declaration", "variable_declaration"):
            names = []
            for declarator in children(node):
                name = declarator.child_by_field_name("name")
                if name is not None and name.type == "identifier":
                    names.append(text_of(name))
            return names
        name = text_of(node.child_by_field_name("name"))
        return [name] if name else []

    def _collect_commonjs(self, statement: Node) -> None:
        """`module.exports = ...`, `module.exports.x = ...` and `exports.x = ...`."""
        assignment = next(iter(children(statement)), None)
        if assignment is None or assignment.type != "assignment_expression":
            return
        left, right = assignment.child_by_field_name("left"), unwrap(assignment.child_by_field_name("right"))
        target = text_of(left)
        if right is None:
            return
        if target == "module.exports":
            self.info.commonjs = True
            if right.type == "object":
                self.info.locals.setdefault("module.exports", Local("object", "module.exports"))
                for key, value in self._object_props("module.exports", right).items():
                    if isinstance(value, Callee) and not value.attrs:
                        self.info.exports[key] = ("local", value.name)
                    elif isinstance(value, str):
                        self.info.locals.setdefault(value, Local("function", qualname=value))
                        self.info.exports[key] = ("local", value)
            elif right.type == "identifier":
                self.info.module_value = text_of(right)
            elif is_function(right) or right.type == "class":
                self.info.locals.setdefault("module.exports", Local("function", qualname="module.exports"))
                self.info.module_value = "module.exports"
            return
        match = re.fullmatch(r"(?:module\.)?exports\.([A-Za-z_$][\w$]*)", target)
        if match is None:
            return
        self.info.commonjs = True
        key = match.group(1)
        if is_function(right):
            self.info.locals.setdefault(key, Local("function", qualname=key))
            self.info.exports[key] = ("local", key)
        elif right.type == "identifier":
            self.info.exports[key] = ("local", text_of(right))

    # ---- types

    def _type_of_value(self, value: Node | None) -> Callee | str | None:
        """`new X()` has type X; a client factory call (`express()`, `axios.create()`) has its dotted name."""
        value = unwrap(value)
        if value is None:
            return None
        if value.type == "new_expression":
            constructor = value.child_by_field_name("constructor")
            if constructor is None:
                return None
            dotted = self._package_dotted(constructor, None)
            if dotted:
                return dotted
            callee = self._static_callee(constructor) if constructor.type in ("identifier", "member_expression") else None
            return Callee(callee.base, callee.name, callee.attrs, new=True) if callee else None
        if value.type == "call_expression":
            if self._require_target(value) is not None:
                return None  # an import, not a value
            function = value.child_by_field_name("function")
            return self._package_dotted(function, None) if function is not None else None
        return None

    def _type_of_annotation(self, node: Node | None) -> Callee | str | None:
        """`: OpenAI` or `: Bot` (a type written as a plain or dotted name)."""
        if node is None:
            return None
        inner = next(iter(children(node)), None) if node.type == "type_annotation" else node
        if inner is None or inner.type not in ("type_identifier", "nested_type_identifier", "generic_type"):
            return None
        if inner.type == "generic_type":
            inner = inner.child_by_field_name("name") or inner
        parts = text_of(inner).split(".")
        if parts[0] in self.info.locals:
            local = self.info.locals[parts[0]]
            if local.kind == "import" and local.target is not None and local.target[0] == "package":
                return ".".join([_package_name(local.target[1], local.imported), *parts[1:]])
            return Callee("name", parts[0], tuple(parts[1:]), new=True)
        return None

    def _infer_types(self, node: Node, types: dict[str, Callee | str], top: bool = False) -> None:
        for declarator in (walk(node, skip=frozenset({"decorator"} | (FUNCTION_NODES if top else set())))):
            if declarator.type != "variable_declarator":
                continue
            name = declarator.child_by_field_name("name")
            if name is None or name.type != "identifier":
                continue
            found = self._type_of_value(declarator.child_by_field_name("value"))
            found = found or self._type_of_annotation(declarator.child_by_field_name("type"))
            if found is not None:
                types.setdefault(text_of(name), found)

    # ---- facts (pass 2)

    def _add_statement(self, statement: Node) -> None:
        node, doc_node = statement, statement
        decorators = [c for c in children(statement) if c.type == "decorator"] if statement.type == "export_statement" else []
        if statement.type == "export_statement":
            inner = statement.child_by_field_name("declaration") or unwrap(statement.child_by_field_name("value"))
            if inner is None:
                return
            node = inner
            if is_function(node) or node.type in ("class", "class_expression"):
                own = text_of(node.child_by_field_name("name")) or "default"
                if is_function(node):
                    self._add_function(node, own, doc_node, scope=_Scope())
                else:
                    self._add_class(node, own, doc_node, decorators)
                return
            if node.type == "object":
                self._add_object_methods("default", node)
                return
        if node.type in ("function_declaration", "generator_function_declaration"):
            self._add_function(node, text_of(node.child_by_field_name("name")), doc_node, scope=_Scope())
        elif node.type in ("class_declaration", "abstract_class_declaration"):
            self._add_class(node, text_of(node.child_by_field_name("name")), doc_node, decorators)
        elif node.type in ("lexical_declaration", "variable_declaration"):
            for declarator in children(node):
                self._add_declarator(declarator, doc_node)
        elif node.type == "expression_statement":
            self._add_expression(node)

    def _add_declarator(self, declarator: Node, doc_node: Node) -> None:
        if declarator.type != "variable_declarator":
            return
        name_node = declarator.child_by_field_name("name")
        value = unwrap(declarator.child_by_field_name("value"))
        if name_node is None or name_node.type != "identifier" or value is None:
            return
        name = text_of(name_node)
        if is_function(value):
            self._add_function(value, name, doc_node, scope=_Scope(), line_node=declarator)
        elif value.type in ("class", "class_expression"):
            self._add_class(value, name, doc_node, [])
        elif value.type == "object":
            self._add_object_methods(name, value)

    def _add_object_methods(self, name: str, node: Node) -> None:
        for child in children(node):
            if child.type == "method_definition":
                key = text_of(child.child_by_field_name("name"))
                self._add_function(child, f"{name}.{key}", child, scope=_Scope(object_name=name))
            elif child.type == "pair":
                value = unwrap(child.child_by_field_name("value"))
                key_node = child.child_by_field_name("key")
                key = detect.string_value(key_node) if key_node is not None and key_node.type == "string" else text_of(key_node)
                if is_function(value):
                    self._add_function(value, f"{name}.{key}", child, scope=_Scope(object_name=name), line_node=child)

    def _add_expression(self, statement: Node) -> None:
        expression = unwrap(next(iter(children(statement)), None))
        if expression is None:
            return
        if expression.type == "assignment_expression":
            left = text_of(expression.child_by_field_name("left"))
            right = unwrap(expression.child_by_field_name("right"))
            if right is None:
                return
            if left == "module.exports":
                if right.type == "object":
                    self._add_object_methods("module.exports", right)
                elif is_function(right):
                    self._add_function(right, "module.exports", statement, scope=_Scope())
                return
            match = re.fullmatch(r"(?:module\.)?exports\.([A-Za-z_$][\w$]*)", left)
            if match and is_function(right):
                self._add_function(right, match.group(1), statement, scope=_Scope(), line_node=statement)
            return
        if expression.type == "call_expression":
            self._add_route(expression)

    def _add_route(self, call: Node) -> None:
        """`app.get("/path", handler)` or `fastify.route({ method, url, handler })` on an app we saw made."""
        function = call.child_by_field_name("function")
        if function is None or function.type != "member_expression":
            return
        obj, method = function.child_by_field_name("object"), text_of(function.child_by_field_name("property"))
        if obj is None or obj.type != "identifier" or self.module_types.get(text_of(obj)) not in APP_TYPES:
            return
        args = detect.arguments_of(call)
        if method == "route" and args and args[0].type == "object":
            options = dict(detect.properties(args[0]))
            verb = detect.literal(options.get("method"), self.constants) or "ROUTE"
            path = detect.literal(options.get("url"), self.constants) or "?"
            handlers = [options["handler"]] if "handler" in options else []
        elif method in ROUTE_METHODS and args:
            path = detect.literal(args[0], self.constants)
            if path is None:
                return
            verb, handlers = method.upper(), args[1:]
        else:
            return
        label = f"{verb.upper()} {path}"
        reason = f"web route {label}"
        for handler in handlers:
            handler = unwrap(handler)
            if handler is None:
                continue
            if is_function(handler):
                fact = self._add_function(handler, label, handler, scope=_Scope(), line_node=call)
                self.info.routes.append((fact.id, reason))
            elif handler.type in ("identifier", "member_expression"):
                self.route_args.add(handler.id)  # an entry point already: not also "handed to"
                callee = self._static_callee(handler)
                if callee is not None:
                    self.info.routes.append((callee, reason))

    def _add_class(self, node: Node, name: str, doc_node: Node, decorators: list[Node]) -> None:
        if not name:
            return
        decorators = decorators + [c for c in children(node) if c.type == "decorator"]
        heritage = next((c for c in children(node) if c.type == "class_heritage"), None)
        bases: list[str] = []
        if heritage is not None:
            extends = next((c for c in walk(heritage) if c.type == "extends_clause"), None)
            value = extends.child_by_field_name("value") if extends is not None else None
            if value is not None:
                bases.append(short(value))
                callee = self._static_callee(value) if value.type in ("identifier", "member_expression") else None
                if callee is not None:
                    self.info.class_bases[name] = callee
        fact = ClassFact(
            id=fact_id("cls", TAG, self.file, name),
            module=self.file,
            qualname=name,
            bases=bases,
            docstring=self._doc_before(doc_node),
            file=self.file,
            line=line_of(node),
            end_line=end_line_of(node),
        )
        self.out.classes.append(fact)
        self.info.classes[name] = fact
        body = node.child_by_field_name("body")
        if body is None:
            return
        self.info.field_types[name] = self._field_types(body)
        prefix = self._nest_prefix(decorators)
        pending_decorators: list[Node] = []
        for member in children(body):
            if member.type == "decorator":
                pending_decorators.append(member)
                continue
            if member.type == "method_definition":
                method = text_of(member.child_by_field_name("name"))
                fact_ = self._add_function(
                    member, f"{name}.{method}", member, scope=_Scope(class_name=name),
                    decorators=pending_decorators, kind="method",
                )
                if prefix is not None:
                    self._nest_route(fact_, prefix, pending_decorators)
            elif member.type == "public_field_definition":
                value = unwrap(member.child_by_field_name("value"))
                if is_function(value):
                    field_name = text_of(member.child_by_field_name("name"))
                    self._add_function(
                        value, f"{name}.{field_name}", member, scope=_Scope(class_name=name),
                        decorators=pending_decorators, kind="method", line_node=member,
                    )
            pending_decorators = []

    def _field_types(self, body: Node) -> dict[str, Callee | str]:
        """`x = new X()` fields, `constructor(private x: X)` and `this.x = new X()` in any method."""
        types: dict[str, Callee | str] = {}
        for member in children(body):
            if member.type == "public_field_definition":
                found = self._type_of_value(member.child_by_field_name("value"))
                found = found or self._type_of_annotation(member.child_by_field_name("type"))
                if found is not None:
                    types.setdefault(text_of(member.child_by_field_name("name")), found)
            if member.type != "method_definition":
                continue
            if text_of(member.child_by_field_name("name")) == "constructor":
                for parameter in children(member.child_by_field_name("parameters") or member):
                    if any(c.type == "accessibility_modifier" or c.type == "readonly" for c in parameter.children):
                        found = self._type_of_annotation(parameter.child_by_field_name("type"))
                        if found is not None:
                            types.setdefault(text_of(parameter.child_by_field_name("pattern")), found)
            for node in walk(member):
                if node.type != "assignment_expression":
                    continue
                left = node.child_by_field_name("left")
                if left is None or left.type != "member_expression" or text_of(left.child_by_field_name("object")) != "this":
                    continue
                found = self._type_of_value(node.child_by_field_name("right"))
                if found is not None:
                    types.setdefault(text_of(left.child_by_field_name("property")), found)
        return types

    def _nest_prefix(self, decorators: list[Node]) -> str | None:
        """The path of a NestJS `@Controller("cats")` class, or None for any other class."""
        for decorator in decorators:
            call = next(iter(children(decorator)), None)
            name = text_of(call.child_by_field_name("function")) if call is not None and call.type == "call_expression" else text_of(call)
            if name != "Controller" or not self._from_package(name, "@nestjs/common"):
                continue
            args = detect.arguments_of(call) if call is not None and call.type == "call_expression" else []
            path = detect.literal(args[0], self.constants) if args else None
            if args and args[0].type == "object":
                path = detect.literal(dict(detect.properties(args[0])).get("path"), self.constants)
            return (path or "").strip("/")
        return None

    def _nest_route(self, fact: FunctionFact, prefix: str, decorators: list[Node]) -> None:
        for decorator in decorators:
            call = next(iter(children(decorator)), None)
            if call is None or call.type != "call_expression":
                continue
            verb = NEST_METHODS.get(text_of(call.child_by_field_name("function")))
            if verb is None:
                continue
            args = detect.arguments_of(call)
            path = (detect.literal(args[0], self.constants) or "") if args else ""
            full = "/" + "/".join(p for p in (prefix, path.strip("/")) if p)
            self.info.routes.append((fact.id, f"web route {verb} {full}"))

    def _from_package(self, name: str, package: str) -> bool:
        local = self.info.locals.get(name)
        return local is not None and local.kind == "import" and local.target == ("package", package)

    def _doc_before(self, node: Node) -> str:
        """The /** */ comment right before a declaration (or before its `export`)."""
        if node.parent is not None and node.parent.type == "export_statement":
            node = node.parent
        previous = node.prev_named_sibling
        while previous is not None and previous.type == "decorator":
            previous = previous.prev_named_sibling
        if previous is None or previous.type != "comment" or not text_of(previous).startswith("/**"):
            return ""
        if previous.end_point.row < node.start_point.row - 1:
            return ""
        return clean_doc(text_of(previous))

    # ---- one function

    def _add_function(
        self,
        node: Node,
        qualname: str,
        doc_node: Node,
        scope: _Scope,
        decorators: list[Node] | None = None,
        kind: Literal["function", "method"] = "function",
        line_node: Node | None = None,
    ) -> FunctionFact:
        line_node = line_node or (doc_node if doc_node.type != "export_statement" else node)
        args, optional = _parameters(node)
        name = qualname.rsplit(".", 1)[-1] if " " not in qualname else qualname
        fact = FunctionFact(
            id=fact_id("fn", TAG, self.file, qualname),
            module=self.file,
            qualname=qualname,
            name=name,
            kind=kind,
            args=args,
            optional_args=optional,
            docstring=self._doc_before(doc_node),
            decorators=[short(d)[1:] for d in decorators or []],
            is_async=any(c.type == "async" for c in node.children),
            file=self.file,
            line=line_of(line_node),
            end_line=end_line_of(node),
        )
        self.top_nodes.add(node.id)
        self.info.function_ids.setdefault(qualname, fact.id)
        scope.types = {**self.module_types, **self._local_types(node, scope)}
        if _has_directive(node, "use server"):
            self.info.server_functions.append(fact.id)
        body_parts = [c for c in (node.child_by_field_name("parameters"), node.child_by_field_name("body")) if c]
        if not body_parts:
            body_parts = [node]
        calls = [n for part in body_parts for n in walk(part) if n.type in CALL_NODES or _handed_to_call(n)]
        self._add_calls(fact, sorted(calls, key=lambda c: c.start_byte), scope)
        return fact

    def _local_types(self, node: Node, scope: _Scope) -> dict[str, Callee | str]:
        types: dict[str, Callee | str] = {}
        for parameter in _parameter_nodes(node):
            pattern = parameter.child_by_field_name("pattern") or parameter
            if pattern.type == "identifier":
                scope.shadowed.add(text_of(pattern))
                found = self._type_of_annotation(parameter.child_by_field_name("type"))
                if found is not None:
                    types[text_of(pattern)] = found
        body = node.child_by_field_name("body")
        if body is not None:
            for inner in walk(body):
                if inner.type in ("function_declaration", "generator_function_declaration"):
                    scope.inner.add(text_of(inner.child_by_field_name("name")))
                elif inner.type == "variable_declarator":
                    name = inner.child_by_field_name("name")
                    if name is not None and name.type == "identifier":
                        scope.shadowed.add(text_of(name))
                elif inner.type in ("required_parameter", "optional_parameter", "identifier") and inner.parent is not None and inner.parent.type == "formal_parameters":
                    pattern = inner.child_by_field_name("pattern") or inner
                    scope.shadowed.add(text_of(pattern))
            self._infer_types(body, types)
        self._bind_dynamic([node], scope)
        return types

    def _dynamic_key(self, target: Resolved, imported: str) -> str:
        """A name in `info.locals` for what a dynamic import gives (never a name written in the code)."""
        key = f"{target[1]}\0{imported}"
        self.info.locals.setdefault(key, Local("import", target=target, imported=imported))
        return key

    def _bind_dynamic(self, roots: list[Node], scope: _Scope) -> None:
        """Names that hold a project file loaded by `import("./x.js")` or `require`, inside these nodes:
        `const { f } = await import(..)`, `const m = await import(..)` and the first parameter of
        `import(..).then((m) => ..)`. A binding holds only inside the node that declares it."""
        for node in (n for root in roots for n in walk(root)):
            if node.type == "variable_declarator":
                pattern = node.child_by_field_name("name")
                start, end = _declared_range(node)
                scope.declared += [(name, node.id, start, end) for name in _pattern_names(pattern)]
                target = self._require_target(node.child_by_field_name("value"))
                if target is not None and target[0] == "file":
                    for name, imported in _import_bindings(pattern):
                        scope.dynamic.append((name, self._dynamic_key(target, imported), node.id, start, end))
            elif is_function(node):
                parameters = _parameter_nodes(node)
                for parameter in parameters:
                    scope.declared += [(name, parameter.id, node.start_byte, node.end_byte) for name in _pattern_names(parameter)]
                module = _then_callback_module(node)
                target = self._require_target(module) if module is not None else None
                if target is not None and target[0] == "file" and parameters:
                    pattern = parameters[0].child_by_field_name("pattern") or parameters[0]
                    for name, imported in _import_bindings(pattern):
                        scope.dynamic.append((name, self._dynamic_key(target, imported), parameters[0].id, node.start_byte, node.end_byte))
            if node.type in ("function_declaration", "generator_function_declaration", "class_declaration"):
                start, end = _declared_range(node)
                scope.declared += [(name, node.id, start, end) for name in _pattern_names(node.child_by_field_name("name"))]
            elif node.type == "for_in_statement":
                scope.declared += [(name, node.id, node.start_byte, node.end_byte) for name in _pattern_names(node.child_by_field_name("left"))]
            elif node.type == "catch_clause":
                scope.declared += [(name, node.id, node.start_byte, node.end_byte) for name in _pattern_names(node.child_by_field_name("parameter"))]

    def _dynamic_at(self, scope: _Scope, name: str, node: Node) -> tuple[str | None, bool]:
        """(key, around): the dynamic import a name means at this node, and whether any binding surrounds it.
        Around but no key: the name is declared again or bound twice in that range, so draw nothing."""
        position = node.start_byte
        around = [b for b in scope.dynamic if b[0] == name and b[3] <= position < b[4]]
        if not around:
            return None, False
        _, key, owner, start, end = min(around, key=lambda b: b[4] - b[3])
        tied = [b for b in around if (b[3], b[4]) == (start, end) and b[2] != owner]
        for other, other_owner, other_start, other_end in scope.declared:
            if other == name and other_owner != owner and start <= other_start and other_end <= end and other_start <= position < other_end:
                return None, True
        return (None, True) if tied else (key, True)

    def _add_calls(self, fact: FunctionFact, calls: list[Node], scope: _Scope) -> None:
        count = 0
        for call in calls:
            if call.type not in CALL_NODES:  # a function handed over by name
                handed = self._handed_site(call, scope)
                if handed is not None:
                    fact.calls.append(handed)
                continue
            site, dotted = self._call_site(call, scope)
            if site is None:
                continue
            fact.calls.append(site)
            if not dotted:
                continue
            if call.type == "call_expression":
                written = detect.match_call(dotted)
                match = detect.to_model_host(call, written, self.constants) if written is not None else None
                kwargs = detect.literal_kwargs(call, written, self.constants) if written is not None else {}
            else:
                match = detect.match_websocket(call, dotted, self.constants)
                kwargs = detect.websocket_kwargs(call, self.constants)
            if match is None:
                continue
            count += 1
            self.out.external_calls.append(
                ExternalCall(
                    id=f"call:{fact.id.removeprefix('fn:')}#{count}",
                    kind=match.kind,
                    library=match.library,
                    api=match.api,
                    function=fact.id,
                    file=self.file,
                    line=line_of(call),
                    end_line=end_line_of(call),
                    kwargs=kwargs,
                )
            )
        self.out.functions.append(fact)

    # ---- what a call points to

    def _note_position(self, site: CallSite, node: Node) -> None:
        """Remember where the call starts, for matching the compiler's answers by exact position."""
        self.info.positions.append((site, line_of(node), column_of(self.source, node)))

    def _handed_site(self, node: Node, scope: _Scope) -> CallSite | None:
        """`server.on("message", handleMessage)`, `streamText({ tools: { getWeather } })`: a project
        function handed to a call by name. Kept only if `link` finds exactly that one project function
        (an arrow "is handed to", likely); never for a parameter, a local, or a reassigned name."""
        name = text_of(node)
        if name in scope.shadowed or name in scope.inner or name in scope.types or name in self.reassigned:
            return None
        local = self.info.locals.get(name)
        if local is None or local.kind not in ("function", "import"):
            return None
        if local.kind == "import" and (local.target is None or local.target[0] != "file"):
            return None
        site = CallSite(text=name, line=line_of(node), via="unresolved", targets=[])
        self._note_position(site, node)
        self.info.pending.append((site, Callee("name", name), "handed"))
        return site

    def _call_site(self, call: Node, scope: _Scope) -> tuple[CallSite | None, str | None]:
        """The call as a CallSite (finished later by link), and its package dotted name if it has one."""
        is_new = call.type == "new_expression"
        function = call.child_by_field_name("constructor" if is_new else "function")
        if function is None:
            return None, None
        if function.type == "import" or (function.type == "identifier" and text_of(function) == "require"):
            return None, None  # loading a module is not a call of the program
        text = ("new " if is_new else "") + short(function)
        site = CallSite(text=text, line=line_of(call), via="unresolved", targets=[])
        self._note_position(site, call)
        dotted = self._package_dotted(function, scope)
        if dotted is not None:
            site.via = "name"  # a package or a global: known, not part of the project
            return site, dotted
        callee, via = self._callee(function, scope, is_new)
        if callee is None:
            if via == "inner":
                site.via = "name"
            return site, None
        self.info.pending.append((site, callee, via))
        return site, None

    def _package_dotted(self, node: Node, scope: _Scope | None) -> str | None:
        """'openai.default.chat.completions.create' for a callee that starts at a package or a global.

        Anything rooted in a package, a global or a literal is outside the project; for those
        the dotted name is returned (only an exact chain of names is useful for the LLM/HTTP tables).
        """
        attrs: list[str] = []
        exact = True
        current = unwrap(node)
        while current is not None:
            if current.type == "member_expression":
                attrs.append(text_of(current.child_by_field_name("property")))
                current = unwrap(current.child_by_field_name("object"))
            elif current.type == "call_expression":
                required = self._require_target(current)
                if required is not None:
                    if required[0] != "package":
                        return None
                    return ".".join([required[1], *reversed(attrs)]) if exact else "<value>"
                exact = False
                attrs = []
                current = unwrap(current.child_by_field_name("function"))
            elif current.type == "new_expression":  # new OpenAI().chat...: the class is the type
                constructor = current.child_by_field_name("constructor")
                head = self._package_dotted(constructor, scope) if constructor is not None else None
                if head is None or head == "<value>":
                    return head
                return ".".join([head, *reversed(attrs)]) if exact else "<value>"
            elif current.type == "subscript_expression":
                exact = False
                attrs = []
                current = unwrap(current.child_by_field_name("object"))
            else:
                break
        if current is None:
            return None
        if current.type in LITERALS:
            return "<value>"
        scope = scope or _Scope()
        types = scope.types
        head: str | None = None
        if current.type == "this" and scope.class_name and attrs:
            field_type = self.info.field_types.get(scope.class_name, {}).get(attrs[-1])
            if isinstance(field_type, str):
                return ".".join([field_type, *reversed(attrs[:-1])]) if exact else "<value>"
            return None
        if current.type != "identifier":
            return None
        name = text_of(current)
        if name in types and isinstance(types[name], str):
            head = types[name]  # type: ignore[assignment]
        elif name in types or name in scope.shadowed:
            return None
        elif name in self.info.locals and self.info.locals[name].kind == "import":
            local = self.info.locals[name]
            if local.target is not None and local.target[0] == "package":
                head = _package_name(local.target[1], local.imported)
        elif name in GLOBALS and name not in self.info.locals:
            head = f"globalThis.{name}"
        if head is None:
            return None
        return ".".join([head, *reversed(attrs)]) if exact else "<value>"

    def _callee(self, node: Node, scope: _Scope, is_new: bool) -> tuple[Callee | None, str]:
        """What a project callee is, and how we know: via name, self, typed or dynamic."""
        node = unwrap(node)
        if node is None:
            return None, "unresolved"
        if node.type == "identifier":
            name = text_of(node)
            key, around = self._dynamic_at(scope, name, node)  # `f` from `const { f } = await import(..)`
            if around:
                return (Callee("name", key, new=is_new), "name") if key else (None, "unresolved")
            if name in scope.inner:
                return None, "inner"  # a function written inside this one: part of it
            if name in scope.shadowed or name not in self.info.locals:
                return None, "unresolved"
            return Callee("name", name, new=is_new), "name"
        if node.type == "super":
            if scope.class_name and scope.class_name in self.info.class_bases:
                return Callee("super", scope.class_name, new=True), "name"
            return None, "unresolved"
        if node.type == "subscript_expression":
            obj = unwrap(node.child_by_field_name("object"))
            if obj is not None and obj.type == "identifier" and text_of(obj) not in scope.shadowed:
                local = self.info.locals.get(text_of(obj))
                if local is not None and local.kind in ("object", "import"):
                    return Callee("dispatch", text_of(obj)), "dynamic"
            return None, "unresolved"
        if node.type != "member_expression":
            return None, "unresolved"
        attrs: list[str] = []
        current: Node | None = node
        while current is not None and current.type == "member_expression":
            attrs.append(text_of(current.child_by_field_name("property")))
            current = unwrap(current.child_by_field_name("object"))
        attrs.reverse()
        if current is None:
            return None, "unresolved"
        if current.type == "this":
            if scope.class_name:
                if len(attrs) == 1:
                    return Callee("this", scope.class_name, tuple(attrs), new=is_new), "self"
                field_type = self.info.field_types.get(scope.class_name, {}).get(attrs[0])
                if isinstance(field_type, Callee):
                    return Callee(field_type.base, field_type.name, field_type.attrs + tuple(attrs[1:])), "typed"
                return None, "unresolved"
            if scope.object_name:
                return Callee("name", scope.object_name, tuple(attrs), new=is_new), "self"
            return None, "unresolved"
        if current.type == "super" and scope.class_name and scope.class_name in self.info.class_bases:
            return Callee("super", scope.class_name, tuple(attrs)), "self"
        if current.type == "new_expression" and len(attrs) == 1:  # new Foo(...).send(): a method of Foo
            constructor = unwrap(current.child_by_field_name("constructor"))
            made = self._static_callee(constructor) if constructor is not None else None
            if made is None or made.name in scope.shadowed or made.name in scope.types or made.name not in self.info.locals:
                return None, "unresolved"
            return Callee("name", made.name, made.attrs + tuple(attrs)), "made"
        if current.type == "call_expression":  # (await import("./x.js")).f()
            target = self._require_target(current)
            if target is not None and target[0] == "file":
                return Callee("name", self._dynamic_key(target, "*"), tuple(attrs), new=is_new), "name"
        if current.type != "identifier":
            return None, "unresolved"
        name = text_of(current)
        key, around = self._dynamic_at(scope, name, current)  # m.f() after `const m = await import(..)`
        if around:
            return (Callee("name", key, tuple(attrs), new=is_new), "name") if key else (None, "unresolved")
        found_type = scope.types.get(name)
        if isinstance(found_type, Callee):
            return Callee(found_type.base, found_type.name, found_type.attrs + tuple(attrs)), "typed"
        if name in scope.shadowed or name not in self.info.locals:
            return None, "unresolved"
        return Callee("name", name, tuple(attrs), new=is_new), "name"

    # ---- top-level code

    def _top_level_calls(self) -> list[Node]:
        """Calls in top-level code, including the functions written inline in a top-level call.

        A function written right in a top-level call's arguments (`tool({ execute: async () => ... })`,
        `server.on("connection", (ws) => ...)`) or called on the spot (`(async () => ...)()`) is not a
        fact of its own: like any inline callback it belongs to the code it is written in, here the
        file's top-level code. Functions that became facts (declarations, route handlers) are left out.
        """
        calls: list[Node] = []
        self.inline_functions = []
        for statement in self.statements:
            if statement.type in SKIP_IN_TOP_LEVEL:
                continue
            stack = [statement]
            while stack:
                node = stack.pop()
                if node.type == "ERROR" or (node is not statement and node.type in CLASS_NODES | {"decorator"}):
                    continue
                if node.id in self.top_nodes:
                    continue
                if is_function(node):
                    if not _written_in_call(node):
                        continue
                    self.inline_functions.append(node)
                if node.type in CALL_NODES or (_handed_to_call(node) and node.id not in self.route_args):
                    calls.append(node)
                stack.extend(reversed(node.named_children))
        return sorted(calls, key=lambda c: c.start_byte)

    def _top_level_scope(self) -> _Scope:
        """Module-level names, minus what the inline functions of top-level code declare for themselves.

        Their parameters and local variables shadow top-level names everywhere in top-level code
        (never a wrong arrow, at worst an unresolved call). A local variable type is kept only if
        no two inline functions disagree about it.
        """
        scope = _Scope()
        types: dict[str, Callee | str] = {}
        conflicts: set[str] = set()
        for node in self.inline_functions:
            for name, found in self._local_types(node, scope).items():
                if name in types and types[name] != found:
                    conflicts.add(name)
                types.setdefault(name, found)
        scope.types = {**self.module_types, **{k: v for k, v in types.items() if k not in conflicts}}
        self._bind_dynamic([s for s in self.statements if s.type not in SKIP_IN_TOP_LEVEL], scope)
        return scope

    def _add_module_code(self, calls: list[Node]) -> None:
        """Script-style code: a '<module>' fact if top-level code calls an LLM or HTTP API."""
        scope = self._top_level_scope()
        if not any(self._is_api_call(call, scope) for call in calls):
            return
        fact = FunctionFact(
            id=fact_id("fn", TAG, self.file, "<module>"),
            module=self.file,
            qualname="<module>",
            name="<module>",
            kind="module",
            docstring=self._module_doc(),
            file=self.file,
            line=min(line_of(call) for call in calls),
            end_line=max(end_line_of(call) for call in calls),
        )
        self.info.function_ids.setdefault("<module>", fact.id)
        self._add_calls(fact, calls, scope)

    def _is_api_call(self, call: Node, scope: _Scope) -> bool:
        if call.type != "call_expression":
            return False
        function = call.child_by_field_name("function")
        dotted = self._package_dotted(function, scope) if function is not None else None
        return bool(dotted and detect.match_call(dotted))


# --------------------------------------------------------------------------- helpers


def _import_bindings(pattern: Node | None) -> list[tuple[str, str]]:
    """(local name, what it takes from the module) for `m` ("*") or `{ a, b: c }` ("a", "b")."""
    if pattern is None:
        return []
    if pattern.type == "identifier":
        return [(text_of(pattern), "*")]
    found: list[tuple[str, str]] = []
    if pattern.type == "object_pattern":
        for part in children(pattern):
            if part.type == "shorthand_property_identifier_pattern":
                found.append((text_of(part), text_of(part)))
            elif part.type == "pair_pattern":
                key, alias = part.child_by_field_name("key"), part.child_by_field_name("value")
                if key is not None and alias is not None and alias.type == "identifier":
                    imported = detect.string_value(key) if key.type == "string" else text_of(key)
                    found.append((text_of(alias), imported))
    return found


def _pattern_names(pattern: Node | None) -> list[str]:
    """Every name a parameter or declarator pattern declares (`m`, `{ a, b: c }`, `[x, y]`)."""
    if pattern is None:
        return []
    if pattern.type in ("identifier", "shorthand_property_identifier_pattern"):
        return [text_of(pattern)]
    if pattern.type == "pair_pattern":
        return _pattern_names(pattern.child_by_field_name("value"))
    if pattern.type in ("required_parameter", "optional_parameter"):
        return _pattern_names(pattern.child_by_field_name("pattern"))
    names: list[str] = []
    for part in children(pattern) if pattern.type in ("object_pattern", "array_pattern", "rest_pattern", "assignment_pattern", "object_assignment_pattern") else []:
        names += _pattern_names(part)
    return names


def _declared_range(node: Node) -> tuple[int, int]:
    """The bytes where a declaration holds: its block (let, const, class, function), or its whole function for `var`."""
    is_var = node.parent is not None and node.parent.type == "variable_declaration"
    blocks = () if is_var else ("statement_block", "for_statement", "for_in_statement", "switch_body", "class_body")
    parent = node.parent
    while parent is not None and parent.type != "program" and not is_function(parent) and parent.type not in blocks:
        parent = parent.parent
    return (parent.start_byte, parent.end_byte) if parent is not None else (node.start_byte, node.end_byte)


def _then_callback_module(function: Node) -> Node | None:
    """For the first argument of `import("x").then(cb)`: the `import("x")` call, else None."""
    arguments = function.parent
    if arguments is None or arguments.type != "arguments" or not arguments.named_children or arguments.named_children[0].id != function.id:
        return None
    call = arguments.parent
    member = call.child_by_field_name("function") if call is not None and call.type == "call_expression" else None
    if member is None or member.type != "member_expression" or text_of(member.child_by_field_name("property")) != "then":
        return None
    return unwrap(member.child_by_field_name("object"))


def _package_name(spec: str, imported: str) -> str:
    """The dotted start of a package import: 'openai.default', 'ai.generateText', 'axios' (require / `* as`)."""
    return spec if imported == "*" else f"{spec}.{imported}"


def _handed_to_call(node: Node) -> bool:
    """A plain name given as a call argument, or as a property value of an object or array
    literal (nested too) that is a call argument: `f(handler)`, `f({ tools: { getWeather } })`."""
    if node.type not in ("identifier", "shorthand_property_identifier"):
        return False
    child, parent = node, node.parent
    while parent is not None and (parent.type in ("parenthesized_expression", "as_expression", "satisfies_expression",
                                                   "non_null_expression", "pair", "object", "array")):
        if parent.type == "pair" and parent.child_by_field_name("value") != child:
            return False
        child, parent = parent, parent.parent
    return parent is not None and parent.type == "arguments" and parent.parent is not None and parent.parent.type in CALL_NODES


def _written_in_call(node: Node) -> bool:
    """Is this function an argument of a call (directly, or as a value inside an object or array
    argument), or the function of a call (`(() => ...)()`)?"""
    child, parent = node, node.parent
    while parent is not None and (parent.type in WRAPPERS or parent.type in ("pair", "object", "array")):
        if parent.type == "pair" and parent.child_by_field_name("value") != child:
            return False
        child, parent = parent, parent.parent
    if parent is None:
        return False
    if parent.type == "arguments":
        return True
    return parent.type == "call_expression" and parent.child_by_field_name("function") == child


def _parameter_nodes(node: Node) -> list[Node]:
    parameters = node.child_by_field_name("parameters")
    if parameters is None:
        single = node.child_by_field_name("parameter")  # x => ...
        return [single] if single is not None else []
    return [p for p in children(parameters) if p.type != "decorator"]


def _parameters(node: Node) -> tuple[list[str], list[str]]:
    """(names, names that may be left out). Destructured parameters are written as in the code."""
    names: list[str] = []
    optional: list[str] = []
    for parameter in _parameter_nodes(node):
        pattern = parameter.child_by_field_name("pattern") if parameter.type.endswith("_parameter") else parameter
        has_default = parameter.child_by_field_name("value") is not None or parameter.type == "optional_parameter"
        if pattern is not None and pattern.type == "assignment_pattern":
            pattern, has_default = pattern.child_by_field_name("left"), True
        if pattern is None or text_of(pattern) == "this":
            continue
        if pattern.type == "rest_pattern":
            name = "..." + text_of(next(iter(children(pattern)), pattern))
        else:
            name = short(pattern)
        names.append(name)
        if has_default:
            optional.append(name)
    return names, optional


def _has_directive(node: Node, directive: str) -> bool:
    body = node.child_by_field_name("body")
    if body is None or body.type != "statement_block":
        return False
    first = next(iter(children(body)), None)
    if first is None or first.type != "expression_statement":
        return False
    value = unwrap(next(iter(children(first)), None))
    return value is not None and value.type == "string" and detect.string_value(value) == directive


def clean_doc(comment: str) -> str:
    """The text of a /** */ comment, without the stars and without @tag lines."""
    body = comment.removeprefix("/**").removesuffix("*/")
    lines = [re.sub(r"^\s*\* ?", "", line).rstrip() for line in body.split("\n")]
    kept: list[str] = []
    for line in lines:
        if line.lstrip().startswith("@"):
            break
        kept.append(line)
    return "\n".join(kept).strip()
