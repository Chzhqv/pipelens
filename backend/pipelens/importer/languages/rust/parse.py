"""Read one Rust file: its items (functions, types, traits, impls, modules, uses, constants).

Calls are not resolved here: that needs every file (the module tree, `use` paths across files),
so `link.py` does it once all files are read. Facts outside ERROR nodes are kept; a file with
parse errors gets a warning. Test code (`#[cfg(test)]` items, `#[test]` functions) is skipped.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from tree_sitter import Node, Tree

from pipelens.importer.facts import FunctionFact, ImportNote, ModuleFact
from pipelens.importer.languages.base import ParsedProject, fact_id
from pipelens.importer.languages.rust import syntax as rs
from pipelens.importer.languages.rust.manifests import RustManifests

TAG = "rs"
MAX_FILE_BYTES = 2_000_000

Scope = tuple[str, ...]  # inline modules inside the file: ("inner",) for `mod inner { ... }`


@dataclass
class Use:
    """One name brought in by `use`: `use a::b as c` -> name "c", path ["a", "b"]."""

    name: str  # "" for a glob
    path: list[str]
    is_pub: bool


@dataclass
class ScopeItems:
    """What one module scope (the file, or an inline module in it) defines."""

    functions: dict[str, str] = field(default_factory=dict)  # name -> function id
    types: dict[str, str] = field(default_factory=dict)  # name -> "struct" | "enum" | "trait" | "type" | "union"
    modules: dict[str, bool] = field(default_factory=dict)  # name -> written inline (else `mod x;`)
    uses: list[Use] = field(default_factory=list)
    consts: dict[str, str] = field(default_factory=dict)  # name -> string value
    fields: dict[str, dict[str, Node]] = field(default_factory=dict)  # struct -> field -> type node
    variants: dict[str, list[str]] = field(default_factory=dict)  # enum -> variant names
    derives: list[str] = field(default_factory=list)  # every #[derive(..)] name in this scope


@dataclass
class ImplInfo:
    scope: Scope
    type_node: Node
    trait_node: Node | None
    methods: dict[str, str]  # name -> function id
    order: int


@dataclass
class TraitInfo:
    scope: Scope
    name: str
    methods: list[str]  # every method it declares
    defaults: dict[str, str]  # name -> function id of a method with a body


@dataclass
class FnInfo:
    fact: FunctionFact
    node: Node
    scope: Scope
    impl: ImplInfo | None = None
    trait: TraitInfo | None = None
    outer: str | None = None  # id of the function this one is written in
    inner: dict[str, str] = field(default_factory=dict)  # fns written inside this one: name -> id
    attributes: list[Node] = field(default_factory=list)


@dataclass
class FileInfo:
    file: str
    tree: Tree
    module: ModuleFact
    scopes: dict[Scope, ScopeItems] = field(default_factory=dict)
    functions: list[FnInfo] = field(default_factory=list)
    impls: list[ImplInfo] = field(default_factory=list)
    traits: list[TraitInfo] = field(default_factory=list)


def parse_rust_file(project, manifests: RustManifests, file: str, out: ParsedProject) -> None:
    from pipelens.importer.source import OutsideProject, resolve_inside

    try:
        path = resolve_inside(project.root, file)
        if path.stat().st_size > MAX_FILE_BYTES:
            out.warnings.append(ImportNote(code="file_skipped", file=file, message="Skipped: file is too big."))
            return
        source = path.read_bytes()
    except (OSError, OutsideProject) as exc:
        out.warnings.append(ImportNote(code="file_skipped", file=file, message=f"Could not read: {exc}"))
        return
    tree = rs.parse(source)
    error_line = rs.first_error_line(tree.root_node)
    if error_line is not None:
        out.warnings.append(
            ImportNote(
                code="syntax_error",
                file=file,
                line=error_line,
                message="Syntax error: the parts of the file that could be read are kept.",
            )
        )
    module = ModuleFact(id=fact_id("mod", TAG, file), name=file, file=file, docstring=_inner_doc(tree.root_node))
    info = FileInfo(file=file, tree=tree, module=module)
    manifests.files[file] = info
    out.modules.append(module)
    _Reader(info, out).items(tree.root_node, ())


def _inner_doc(root: Node) -> str:
    lines: list[str] = []
    for child in root.children:
        if child.type == "line_comment" and any(c.type == "inner_doc_comment_marker" for c in child.children):
            lines.append(rs.text(rs.field(child, "doc")).rstrip("\n").removeprefix(" "))
        elif child.type not in ("line_comment", "block_comment"):
            break
    return "\n".join(lines).strip()


def attribute_text(node: Node) -> str:
    """`#[tokio::main]` -> "tokio::main"; `#[get("/x")]` -> 'get("/x")'."""
    inner = next((c for c in node.named_children if c.type == "attribute"), None)
    return " ".join(rs.text(inner).split()) if inner is not None else ""


def is_test_item(attributes: list[Node]) -> bool:
    for attribute in attributes:
        written = attribute_text(attribute).replace(" ", "")
        if written in ("test", "tokio::test", "async_std::test", "actix_rt::test", "actix_web::test"):
            return True
        if written.startswith("cfg(") and _cfg_is_test(written):
            return True
    return False


def _cfg_is_test(written: str) -> bool:
    """`cfg(test)` or `cfg(all(test, ...))`."""
    if written == "cfg(test)":
        return True
    return written.startswith("cfg(all(") and "test" in written[8:].rstrip(")").split(",")


class _Reader:
    def __init__(self, info: FileInfo, out: ParsedProject):
        self.info = info
        self.out = out
        self.impl_count = 0

    def scope(self, scope: Scope) -> ScopeItems:
        return self.info.scopes.setdefault(scope, ScopeItems())

    def items(self, body: Node, scope: Scope, outer: FnInfo | None = None) -> None:
        """Items of a file, an inline module, or a block (functions written inside functions)."""
        items = self.scope(scope)
        attributes: list[Node] = []
        docs: list[str] = []
        for child in body.children:
            kind = child.type
            if kind == "attribute_item":
                attributes.append(child)
                continue
            if kind == "line_comment":
                if any(c.type == "outer_doc_comment_marker" for c in child.children):
                    docs.append(rs.text(rs.field(child, "doc")).rstrip("\n").removeprefix(" "))
                continue
            if kind in ("block_comment", "inner_attribute_item", "{", "}"):
                continue
            if kind != "ERROR" and not is_test_item(attributes):
                self.item(child, scope, items, attributes, "\n".join(docs).strip(), outer)
            attributes, docs = [], []

    def item(self, node: Node, scope: Scope, items: ScopeItems, attributes: list[Node], doc: str, outer: FnInfo | None) -> None:
        kind = node.type
        for attribute in attributes:
            written = attribute_text(attribute)
            if written.startswith("derive("):
                items.derives += [d.strip().rsplit("::", 1)[-1] for d in written[7:-1].split(",") if d.strip()]
                items.derives += [d.strip() for d in written[7:-1].split(",") if "::" in d]
        if kind == "function_item":
            self.function(node, scope, attributes, doc, outer=outer)
        elif kind == "mod_item" and outer is None:
            name = rs.text(rs.field(node, "name"))
            body = rs.field(node, "body")
            items.modules[name] = body is not None
            if body is not None:
                self.items(body, (*scope, name))
        elif kind in ("struct_item", "enum_item", "union_item", "trait_item", "type_item") and outer is None:
            name = rs.text(rs.field(node, "name"))
            items.types[name] = kind.removesuffix("_item")
            if kind == "struct_item":
                items.fields[name] = _fields(rs.field(node, "body"))
            elif kind == "enum_item":
                body = rs.field(node, "body")
                items.variants[name] = [
                    rs.text(rs.field(v, "name")) for v in (body.named_children if body else []) if v.type == "enum_variant"
                ]
            elif kind == "trait_item":
                self.trait(node, scope, name)
        elif kind == "impl_item" and outer is None:
            self.impl(node, scope)
        elif kind == "use_declaration" and outer is None:
            is_pub = any(c.type == "visibility_modifier" for c in node.children)
            for path, name in _use_paths(rs.field(node, "argument"), []):
                items.uses.append(Use(name=name, path=path, is_pub=is_pub))
        elif kind in ("const_item", "static_item") and outer is None:
            value = rs.string_value(rs.field(node, "value"))
            if value is not None:
                items.consts[rs.text(rs.field(node, "name"))] = value

    def trait(self, node: Node, scope: Scope, name: str) -> None:
        trait = TraitInfo(scope=scope, name=name, methods=[], defaults={})
        self.info.traits.append(trait)
        body = rs.field(node, "body")
        attributes: list[Node] = []
        docs: list[str] = []
        for child in body.children if body else []:
            if child.type == "attribute_item":
                attributes.append(child)
                continue
            if child.type == "line_comment":
                if any(c.type == "outer_doc_comment_marker" for c in child.children):
                    docs.append(rs.text(rs.field(child, "doc")).rstrip("\n").removeprefix(" "))
                continue
            if child.type in ("function_item", "function_signature_item"):
                method = rs.text(rs.field(child, "name"))
                trait.methods.append(method)
                if child.type == "function_item" and not is_test_item(attributes):
                    fn = self.function(child, scope, attributes, "\n".join(docs).strip(), owner=name, trait=trait)
                    trait.defaults[method] = fn.fact.id
            attributes, docs = [], []

    def impl(self, node: Node, scope: Scope) -> None:
        type_node = rs.field(node, "type")
        if type_node is None:
            return
        self.impl_count += 1
        impl = ImplInfo(scope=scope, type_node=type_node, trait_node=rs.field(node, "trait"), methods={}, order=self.impl_count)
        self.info.impls.append(impl)
        owner = _type_name(type_node)
        body = rs.field(node, "body")
        attributes: list[Node] = []
        docs: list[str] = []
        for child in body.children if body else []:
            if child.type == "attribute_item":
                attributes.append(child)
                continue
            if child.type == "line_comment":
                if any(c.type == "outer_doc_comment_marker" for c in child.children):
                    docs.append(rs.text(rs.field(child, "doc")).rstrip("\n").removeprefix(" "))
                continue
            if child.type == "function_item" and not is_test_item(attributes):
                fn = self.function(child, scope, attributes, "\n".join(docs).strip(), owner=owner, impl=impl)
                impl.methods.setdefault(rs.text(rs.field(child, "name")), fn.fact.id)
            attributes, docs = [], []

    def function(
        self,
        node: Node,
        scope: Scope,
        attributes: list[Node],
        doc: str,
        owner: str | None = None,
        impl: ImplInfo | None = None,
        trait: TraitInfo | None = None,
        outer: FnInfo | None = None,
    ) -> FnInfo:
        name = rs.text(rs.field(node, "name"))
        parts = list(scope)
        if outer is not None:
            parts = [outer.fact.qualname]
        if owner:
            parts.append(owner)
        qualname = "::".join([*parts, name])
        decorators = [attribute_text(a) for a in attributes]
        visibility = next((c for c in node.children if c.type == "visibility_modifier"), None)
        if visibility is not None:
            decorators.append(" ".join(rs.text(visibility).split()))
        modifiers = next((c for c in node.children if c.type == "function_modifiers"), None)
        args, optional = _parameters(rs.field(node, "parameters"))
        fact = FunctionFact(
            id=fact_id("fn", TAG, self.info.file, qualname),
            module=self.info.module.name,
            qualname=qualname,
            name=name,
            kind="method" if (impl or trait) else "function",
            args=args,
            optional_args=optional,
            docstring=doc,
            decorators=decorators,
            is_async=modifiers is not None and any(c.type == "async" for c in modifiers.children),
            file=self.info.file,
            line=rs.line(node),
            end_line=rs.end_line(node),
        )
        fn = FnInfo(fact=fact, node=node, scope=scope, impl=impl, trait=trait, attributes=attributes)
        if outer is not None:
            fn.outer = outer.fact.id
            fn.impl, fn.trait = outer.impl, outer.trait
            outer.inner[name] = fact.id
        elif not impl and not trait:
            self.scope(scope).functions.setdefault(name, fact.id)
        self.info.functions.append(fn)
        self.out.functions.append(fact)
        body = rs.field(node, "body")
        if body is not None:
            for block in [body, *(n for n in rs.walk(body, stop=frozenset({"function_item", "impl_item", "trait_item", "mod_item"})) if n.type == "block")]:
                if any(c.type == "function_item" for c in block.children):
                    self.items(block, scope, outer=fn)
        return fn


def _fields(body: Node | None) -> dict[str, Node]:
    found: dict[str, Node] = {}
    for child in body.named_children if body is not None else []:
        if child.type == "field_declaration":
            name, kind = rs.field(child, "name"), rs.field(child, "type")
            if name is not None and kind is not None:
                found[rs.text(name)] = kind
    return found


def _type_name(node: Node) -> str:
    """`Bot`, `Bot<T>`, `crate::bot::Bot` -> "Bot"; `&mut Bot` -> "Bot"."""
    while node.type in ("reference_type", "generic_type", "pointer_type"):
        inner = rs.field(node, "type")
        if inner is None:
            break
        node = inner
    segments = rs.path_segments(node)
    return segments[-1] if segments else " ".join(rs.text(node).split())


def _parameters(node: Node | None) -> tuple[list[str], list[str]]:
    names: list[str] = []
    for child in node.named_children if node is not None else []:
        if child.type == "parameter":
            pattern = rs.field(child, "pattern")
            if pattern is not None and pattern.type == "mut_pattern":
                pattern = next(iter(pattern.named_children), None)
            names.append(rs.text(pattern) if pattern is not None and pattern.type == "identifier" else "_")
    return names, []


def _use_paths(node: Node | None, prefix: list[str]) -> list[tuple[list[str], str]]:
    """(path, local name) pairs of one use tree; a glob has the name ""."""
    if node is None:
        return []
    kind = node.type
    if kind == "use_as_clause":
        path = rs.path_segments(rs.field(node, "path"))
        alias = rs.text(rs.field(node, "alias"))
        if path is None or alias == "_":
            return []
        return [([*prefix, *path], alias)]
    if kind == "use_wildcard":
        inner = next(iter(node.named_children), None)
        path = rs.path_segments(inner) if inner is not None else []
        return [([*prefix, *(path or [])], "")] if path is not None else []
    if kind == "scoped_use_list":
        path = rs.path_segments(rs.field(node, "path")) if rs.field(node, "path") is not None else []
        if path is None:
            return []
        return _use_paths(rs.field(node, "list"), [*prefix, *path])
    if kind == "use_list":
        found: list[tuple[list[str], str]] = []
        for child in node.named_children:
            if child.type == "self":
                if prefix:
                    found.append((list(prefix), prefix[-1]))
            else:
                found += _use_paths(child, prefix)
        return found
    path = rs.path_segments(node)
    if path is None:
        return []
    full = [*prefix, *path]
    if full[-1] in ("self",) and len(full) > 1:
        full = full[:-1]
    return [(full, full[-1])]
