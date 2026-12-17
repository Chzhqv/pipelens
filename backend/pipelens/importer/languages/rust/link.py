"""After every Rust file is read: the module tree, names, calls, LLM/HTTP calls and entry points.

Names are resolved the way rustc would for the common cases, from the crate roots that
Cargo.toml (or Cargo's defaults) gives: `mod x;` -> x.rs or x/mod.rs, inline `mod x { }`,
`use` with `crate::`, `self::`, `super::`, aliases, groups, globs (names of that module only)
and `pub use` re-exports (followed up to MAX_DEPTH). Another crate of the project is found by
its package name; any other crate is external.

Calls (see plan section 4):
    exact     foo(), module::foo(), Type::new(), self.method()
    likely    x.method() on a value whose project type we saw; name( inside a macro;
              a function passed by name
    unknown   a trait method on a value whose type we do not know: one target per impl
    unresolved  anything else that may be project code: kept with no targets, no edge
A call that cannot be project code (std, other crates, methods no project type has) is kept
with no targets and via "name", as Python does for library calls.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field

from tree_sitter import Node

from pipelens.importer.facts import CallSite, ExternalCall
from pipelens.importer.languages.base import Match, ParsedProject, match_dotted
from pipelens.importer.languages.rust import detect
from pipelens.importer.languages.rust import syntax as rs
from pipelens.importer.languages.rust.choices import rust_choices
from pipelens.importer.languages.rust.manifests import Crate, RustManifests
from pipelens.importer.languages.rust.parse import FileInfo, FnInfo, ImplInfo, Scope, ScopeItems, TraitInfo

MAX_DEPTH = 8
WRAPPERS = frozenset({"Box", "Arc", "Rc", "Option", "Result", "RefCell", "Mutex", "RwLock", "Cell", "Cow", "Pin"})
PASS_THROUGH = frozenset({"clone", "to_owned", "unwrap", "expect", "as_ref", "as_mut", "borrow", "borrow_mut"})
PRELUDE = frozenset({"Some", "Ok", "Err", "drop", "Box", "Vec", "String", "Default", "panic", "format"})
ROUTE_METHODS = frozenset({"get", "post", "put", "delete", "patch", "head", "options", "trace", "any"})
ROUTE_ATTRIBUTES = ROUTE_METHODS - {"any"}
STOP = frozenset({"function_item", "impl_item", "trait_item", "mod_item", "macro_definition"})

Item = tuple  # ("fn", id) ("type", key) ("trait", key) ("mod", Module) ("ext", dotted) ("variant", None) ("const", value)
TypeKey = tuple[str, Scope, str]  # (file, scope, name)


@dataclass(eq=False)
class CrateView:
    crate: Crate | None
    label: str
    root: Module | None = None
    externs: dict[str, Module] = field(default_factory=dict)


@dataclass(eq=False)
class Module:
    file: str
    scope: Scope
    items: ScopeItems
    view: CrateView
    parent: Module | None
    name: str
    children: dict[str, Module] = field(default_factory=dict)


@dataclass
class Context:
    fn: FnInfo
    module: Module
    self_type: Item | None
    bindings: list[tuple[int, str, Item | None, str | None]] = field(default_factory=list)  # pos, name, type, literal


def link_rust(manifests: RustManifests, out: ParsedProject) -> None:
    _Linker(manifests, out).run()


class _Linker:
    def __init__(self, manifests: RustManifests, out: ParsedProject):
        self.m = manifests
        self.out = out
        self.modules: dict[tuple[str, Scope], Module] = {}
        self.views: list[tuple[CrateView, str, str, bool, str]] = []  # view, root file, kind, in [[bin]], name
        self.methods: dict[TypeKey, list[tuple[str, str, bool]]] = {}  # type -> [(name, fn id, from a trait)]
        self.impls_of_trait: dict[TypeKey, list[tuple[Item | None, ImplInfo]]] = {}
        self.traits: dict[TypeKey, TraitInfo] = {}
        self.trait_of_impl: dict[int, TypeKey] = {}
        self.traits_of_type: dict[TypeKey, list[TypeKey]] = {}
        self.trait_names: dict[str, list[TypeKey]] = {}
        self.method_names: set[str] = set()
        self.fn_info: dict[str, FnInfo] = {}
        self.return_types: dict[str, Item | None] = {}
        self.route_args: set[tuple[int, int]] = set()

    # ------------------------------------------------------------------ the module tree

    def run(self) -> None:
        self.out.warnings += self.m.notes
        self._build_tree()
        self._index()
        for info in self.m.files.values():
            for fn in info.functions:
                self.fn_info[fn.fact.id] = fn
        for info in self.m.files.values():
            for fn in info.functions:
                self._link_function(fn)
        self._entry_points()

    def _build_tree(self) -> None:
        lib_views: dict[str, Module] = {}
        for crate in self.m.crates:
            roots: list[tuple[str, str, str, bool, str]] = []
            if crate.lib:
                roots.append((crate.name, crate.lib, "lib", False, crate.package))
            roots += [(name.replace("-", "_"), file, "bin", declared, name) for name, file, declared in crate.bins]
            for label, file, kind, declared, written in roots:
                view = CrateView(crate=crate, label=label)
                if file in self.m.files and (file, ()) not in self.modules:
                    view.root = self._module(file, (), view, None, [label])
                elif (file, ()) in self.modules:
                    view.root = self.modules[(file, ())]
                self.views.append((view, file, kind, declared, written))
                if kind == "lib" and view.root is not None:
                    lib_views[crate.name] = view.root
        for view, *_ in self.views:
            view.externs = dict(lib_views)
        for file, info in self.m.files.items():  # files no crate root reaches
            if (file, ()) not in self.modules:
                view = CrateView(crate=None, label=file)
                view.root = self._module(file, (), view, None, [file])
            self._name_facts(info)

    def _module(self, file: str, scope: Scope, view: CrateView, parent: Module | None, path: list[str]) -> Module:
        info = self.m.files[file]
        module = Module(file=file, scope=scope, items=info.scopes.get(scope) or ScopeItems(), view=view, parent=parent, name="::".join(path))
        self.modules[(file, scope)] = module
        folder = _child_folder(file, scope, is_root=self._is_root_file(file))
        for name, inline in module.items.modules.items():
            if inline:
                if (file, (*scope, name)) not in self.modules:
                    module.children[name] = self._module(file, (*scope, name), view, module, [*path, name])
                continue
            for candidate in (f"{folder}/{name}.rs" if folder else f"{name}.rs", f"{folder}/{name}/mod.rs" if folder else f"{name}/mod.rs"):
                if candidate in self.m.files:
                    if (candidate, ()) not in self.modules:
                        module.children[name] = self._module(candidate, (), view, module, [*path, name])
                    else:
                        module.children[name] = self.modules[(candidate, ())]
                    break
        return module

    def _is_root_file(self, file: str) -> bool:
        """A crate root (or a file no crate reaches): its `mod x;` files sit next to it."""
        top = self.modules.get((file, ()))
        return top is None or top.parent is None

    def _name_facts(self, info: FileInfo) -> None:
        top = self.modules[(info.file, ())]
        info.module.name = top.name
        items = info.scopes.get((), ScopeItems())
        info.module.imports = {u.name: "::".join(u.path) for u in sorted(items.uses, key=lambda u: u.name) if u.name}
        for fn in info.functions:
            fn.fact.module = top.name

    # ------------------------------------------------------------------ types, impls, traits

    def _index(self) -> None:
        for info in self.m.files.values():
            for trait in info.traits:
                key = (info.file, trait.scope, trait.name)
                self.traits[key] = trait
                for name in trait.methods:
                    self.trait_names.setdefault(name, []).append(key)
                    self.method_names.add(name)
        for info in self.m.files.values():
            for impl in info.impls:
                module = self.modules.get((info.file, impl.scope))
                if module is None:
                    continue
                self.method_names.update(impl.methods)
                target = self._type_ref(impl.type_node, module, None)
                trait_key = None
                if impl.trait_node is not None:
                    trait = self._resolve(module, rs.path_segments(impl.trait_node) or [], 0)
                    if trait is not None and trait[0] == "trait":
                        trait_key = trait[1]
                        self.trait_of_impl[id(impl)] = trait_key
                        self.impls_of_trait.setdefault(trait_key, []).append((target, impl))
                if target is None or target[0] != "type":
                    continue
                listed = self.methods.setdefault(target[1], [])
                listed += [(name, fn_id, trait_key is not None) for name, fn_id in impl.methods.items()]
                if trait_key is not None:
                    self.traits_of_type.setdefault(target[1], []).append(trait_key)
        for listed in self.methods.values():  # inherent methods win over trait methods (stable sort)
            listed.sort(key=lambda entry: entry[2])

    def _method(self, key: TypeKey, name: str) -> str | None:
        for method, fn_id, _ in self.methods.get(key, []):
            if method == name:
                return fn_id
        for trait_key in self.traits_of_type.get(key, []):
            default = self.traits[trait_key].defaults.get(name)
            if default:
                return default
        return None

    def _dispatch(self, trait_key: TypeKey, name: str) -> list[str]:
        """Every project impl of the trait's method (or the trait's default), in source order."""
        trait = self.traits.get(trait_key)
        if trait is None or name not in trait.methods:
            return []
        found: list[str] = []
        for _, impl in self.impls_of_trait.get(trait_key, []):
            fn_id = impl.methods.get(name) or trait.defaults.get(name)
            if fn_id and fn_id not in found:
                found.append(fn_id)
        if not found and name in trait.defaults:
            found.append(trait.defaults[name])
        return found

    # ------------------------------------------------------------------ names

    def _lookup_local(self, module: Module, name: str, depth: int) -> Item | None:
        """What `module::name` is."""
        items = module.items
        if name in items.functions:
            return ("fn", items.functions[name])
        if name in items.types:
            key = (module.file, module.scope, name)
            return ("trait", key) if items.types[name] == "trait" else ("type", key)
        if name in module.children:
            return ("mod", module.children[name])
        if name in items.modules:
            return ("missing", name)  # `mod x;` whose file is not in the project (or is a symlink)
        if name in items.consts:
            return ("const", items.consts[name])
        if depth > MAX_DEPTH:
            return None
        for use in items.uses:
            if use.name == name:
                found = self._resolve(module, use.path, depth + 1)
                if found is not None:
                    return found
        for use in items.uses:
            if use.name == "":
                target = self._resolve(module, use.path, depth + 1)
                if target is not None and target[0] == "mod" and target[1] is not module:
                    found = self._lookup_local(target[1], name, depth + 1)
                    if found is not None:
                        return found
                if target is not None and target[0] == "type" and name in self._variants(target[1]):
                    return ("variant", None)
        return None

    def _lookup(self, module: Module, name: str, depth: int) -> Item | None:
        """A name as the first part of a path: local items, then other crates."""
        found = self._lookup_local(module, name, depth)
        if found is not None:
            return found
        if name in module.view.externs:
            return ("mod", module.view.externs[name])
        crate = module.view.crate
        if name in ("std", "core", "alloc") or (crate is not None and name in crate.deps):
            return ("ext", name)
        return None

    def _resolve(self, module: Module, segments: list[str], depth: int) -> Item | None:
        if not segments or depth > MAX_DEPTH:
            return None
        first, rest = segments[0], segments[1:]
        current: Item | None
        if first == "crate":
            current = ("mod", module.view.root) if module.view.root is not None else None
        elif first == "self":
            current = ("mod", module)
        elif first == "super":
            current = ("mod", module.parent) if module.parent is not None else None
        else:
            current = self._lookup(module, first, depth)
        for segment in rest:
            current = self._step(current, segment, depth)
        return current

    def _step(self, item: Item | None, segment: str, depth: int) -> Item | None:
        if item is None:
            return None
        kind = item[0]
        if kind == "mod":
            if segment == "super":
                return ("mod", item[1].parent) if item[1].parent is not None else None
            if segment == "self":
                return item
            return self._lookup_local(item[1], segment, depth + 1)
        if kind == "ext":
            return ("ext", f"{item[1]}.{segment}")
        if kind in ("type", "trait"):
            if kind == "type" and segment in self._variants(item[1]):
                return ("variant", None)
            return ("member", item, segment)
        return None

    def _variants(self, key: TypeKey) -> list[str]:
        info = self.m.files.get(key[0])
        items = info.scopes.get(key[1]) if info else None
        return items.variants.get(key[2], []) if items else []

    def _fields(self, key: TypeKey) -> dict[str, Node]:
        info = self.m.files.get(key[0])
        items = info.scopes.get(key[1]) if info else None
        return items.fields.get(key[2], {}) if items else {}

    # ------------------------------------------------------------------ types of things

    def _type_ref(self, node: Node | None, module: Module, self_type: Item | None) -> Item | None:
        """A written type -> ("type", key), ("trait", key), ("ext", dotted) or None."""
        if node is None:
            return None
        kind = node.type
        if kind in ("reference_type", "pointer_type"):
            return self._type_ref(rs.field(node, "type"), module, self_type)
        if kind in ("dynamic_type", "abstract_type"):
            found = self._type_ref(rs.field(node, "trait"), module, self_type)
            return found if found is not None and found[0] == "trait" else None
        if kind == "generic_type":
            base = rs.path_segments(rs.field(node, "type")) or []
            if base and base[-1] in WRAPPERS:
                arguments = rs.field(node, "type_arguments")
                first = next((c for c in arguments.named_children), None) if arguments is not None else None
                return self._type_ref(first, module, self_type)
            return self._type_ref(rs.field(node, "type"), module, self_type)
        if kind in ("type_identifier", "scoped_type_identifier", "identifier", "scoped_identifier"):
            segments = rs.path_segments(node)
            if not segments:
                return None
            if segments == ["Self"]:
                return self_type
            found = self._resolve(module, segments, 0)
            if found is not None and found[0] in ("type", "trait", "ext"):
                return found
        return None

    def _return_type(self, fn_id: str) -> Item | None:
        if fn_id in self.return_types:
            return self.return_types[fn_id]
        self.return_types[fn_id] = None  # guards against loops
        fn = self.fn_info.get(fn_id)
        found = None
        if fn is not None:
            module = self.modules.get((fn.fact.file, fn.scope))
            if module is not None:
                found = self._type_ref(rs.field(fn.node, "return_type"), module, self._self_type(fn, module))
        self.return_types[fn_id] = found
        return found

    def _self_type(self, fn: FnInfo, module: Module) -> Item | None:
        if fn.impl is not None:
            return self._type_ref(fn.impl.type_node, module, None)
        if fn.trait is not None:
            return ("trait", (fn.fact.file, fn.trait.scope, fn.trait.name))
        return None

    def _binding(self, ctx: Context, name: str, pos: int) -> tuple[bool, Item | None, str | None]:
        for at, bound, kind, literal in reversed(ctx.bindings):
            if bound == name and at <= pos:
                return True, kind, literal
        return False, None, None

    def _type_of(self, node: Node | None, ctx: Context, depth: int = 0) -> Item | None:
        node = rs.unwrap(node)
        if node is None or depth > MAX_DEPTH:
            return None
        kind = node.type
        if kind == "self":
            return ctx.self_type
        if kind == "identifier":
            known, found, _ = self._binding(ctx, rs.text(node), node.start_byte)
            if known:
                return found
            item = self._lookup(ctx.module, rs.text(node), 0)
            return item if item is not None and item[0] == "type" else None
        if kind == "field_expression":
            base = self._type_of(rs.field(node, "value"), ctx, depth + 1)
            if base is not None and base[0] == "type":
                written = self._fields(base[1]).get(rs.text(rs.field(node, "field")))
                owner = self.modules.get((base[1][0], base[1][1]))
                if written is not None and owner is not None:
                    return self._type_ref(written, owner, base)
            return None
        if kind == "struct_expression":
            found = self._type_ref(rs.field(node, "name"), ctx.module, ctx.self_type)
            return found if found is not None and found[0] == "type" else None
        if kind != "call_expression":
            return None
        function = rs.field(node, "function")
        if function is not None and function.type == "generic_function":
            function = rs.field(function, "function")
        if function is None:
            return None
        if function.type == "field_expression":
            method = rs.text(rs.field(function, "field"))
            receiver = rs.field(function, "value")
            if method in PASS_THROUGH:
                return self._type_of(receiver, ctx, depth + 1)
            if method == "build":
                return self._builder_root(receiver, ctx, depth + 1)
            base = self._type_of(receiver, ctx, depth + 1)
            if base is not None and base[0] == "type":
                fn_id = self._method(base[1], method)
                return self._return_type(fn_id) if fn_id else None
            return None
        segments = rs.path_segments(function)
        if not segments:
            return None
        if len(segments) >= 2 and segments[-2] in WRAPPERS and segments[-1] == "new":
            arguments = rs.field(node, "arguments")
            first = next(iter(rs.named(arguments)), None) if arguments is not None else None
            return self._type_of(first, ctx, depth + 1)
        item = self._callee_item(segments, ctx)
        if item is None:
            return None
        if item[0] == "fn":
            return self._return_type(item[1])
        if item[0] == "member" and item[1][0] == "type":
            fn_id = self._method(item[1][1], item[2])
            return self._return_type(fn_id) if fn_id else None
        if item[0] == "ext" and len(segments) >= 2 and segments[-1] in detect.CONSTRUCTORS:
            return ("ext", item[1].rsplit(".", 1)[0])
        return None

    def _builder_root(self, receiver: Node | None, ctx: Context, depth: int) -> Item | None:
        """`T::builder().x(..).build()`: the external type T at the start of the chain."""
        current = rs.unwrap(receiver)
        while current is not None and current.type == "call_expression":
            function = rs.field(current, "function")
            if function is not None and function.type == "field_expression":
                current = rs.unwrap(rs.field(function, "value"))
                continue
            segments = rs.path_segments(function)
            if segments and len(segments) >= 2:
                item = self._callee_item(segments, ctx)
                if item is not None and item[0] == "ext":
                    return ("ext", item[1].rsplit(".", 1)[0])
            return None
        found = self._type_of(current, ctx, depth + 1)
        return found if found is not None and found[0] == "ext" else None

    def _callee_item(self, segments: list[str], ctx: Context) -> Item | None:
        if segments[0] == "Self":
            current = ctx.self_type
            for segment in segments[1:]:
                current = self._step(current, segment, 0)
            return current
        if len(segments) == 1:
            inner = self._inner(ctx.fn, segments[0])
            if inner:
                return ("fn", inner)
        return self._resolve(ctx.module, segments, 0)

    def _inner(self, fn: FnInfo, name: str) -> str | None:
        current: FnInfo | None = fn
        while current is not None:
            if name in current.inner:
                return current.inner[name]
            current = self.fn_info.get(current.outer) if current.outer else None
        return None

    # ------------------------------------------------------------------ one function

    def _link_function(self, fn: FnInfo) -> None:
        module = self.modules.get((fn.fact.file, fn.scope))
        body = rs.field(fn.node, "body")
        if module is None or body is None:
            return
        ctx = Context(fn=fn, module=module, self_type=self._self_type(fn, module))
        self._parameters(ctx)
        nodes = list(rs.walk(body, stop=STOP))
        fn.fact.choices = rust_choices(nodes)
        for node in nodes:
            self._bind(node, ctx)
        crate = module.view.crate
        uses = {u.path[0] for items in self.m.files[fn.fact.file].scopes.values() for u in items.uses if u.path}
        deps = set(crate.deps) if crate else set()
        self._routes(nodes, ctx, ("axum" in deps or "axum" in uses), ("actix_web" in deps or "actix_web" in uses))
        count = 0
        for node in nodes:
            if node.type == "call_expression":
                site = self._call(node, ctx)
                if site is not None:
                    fn.fact.calls.append(site)
                    count = self._external(node, ctx, count)
                fn.fact.calls += self._passed_by_name(node, ctx)
            elif node.type == "macro_invocation":
                fn.fact.calls += self._macro_calls(node, ctx)

    def _parameters(self, ctx: Context) -> None:
        parameters = rs.field(ctx.fn.node, "parameters")
        for child in parameters.named_children if parameters is not None else []:
            if child.type != "parameter":
                continue
            pattern = rs.field(child, "pattern")
            if pattern is not None and pattern.type == "mut_pattern":
                pattern = next(iter(pattern.named_children), None)
            if pattern is not None and pattern.type == "identifier":
                kind = self._type_ref(rs.field(child, "type"), ctx.module, ctx.self_type)
                ctx.bindings.append((0, rs.text(pattern), kind, None))

    def _bind(self, node: Node, ctx: Context) -> None:
        kind = node.type
        if kind == "let_declaration":
            pattern = rs.field(node, "pattern")
            if pattern is not None and pattern.type == "mut_pattern":
                pattern = next(iter(pattern.named_children), None)
            if pattern is not None and pattern.type == "identifier":
                written = rs.field(node, "type")
                value = rs.field(node, "value")
                found = self._type_ref(written, ctx.module, ctx.self_type) if written is not None else self._type_of(value, ctx)
                literal = self._literal(value, ctx)
                ctx.bindings.append((node.end_byte, rs.text(pattern), found, literal))
            elif pattern is not None:
                self._unknown_names(pattern, node.end_byte, ctx)
        elif kind in ("for_expression", "let_condition", "match_arm"):
            pattern = rs.field(node, "pattern")
            if pattern is not None:
                self._unknown_names(pattern, pattern.start_byte, ctx)
        elif kind == "closure_parameters":
            self._unknown_names(node, node.start_byte, ctx)

    def _unknown_names(self, pattern: Node, pos: int, ctx: Context) -> None:
        """The names a pattern binds. Not the enum, variant or struct a pattern names (`Some` in
        `Some(x)`, `E::A` in `E::A(k)`); `S { x }` binds `x`."""
        if pattern.type == "identifier":
            nodes = [pattern]
        else:
            nodes = [n for n in rs.walk(pattern) if n.type in ("identifier", "shorthand_field_identifier") and not _names_a_type(n)]
        for node in nodes:
            ctx.bindings.append((pos, rs.text(node), None, None))

    def _literal(self, node: Node | None, ctx: Context) -> str | None:
        """A string we can read without running anything: a literal, a constant, or a let of one."""
        node = rs.unwrap(node)
        if node is None:
            return None
        value = rs.string_value(node)
        if value is not None:
            return value
        if node.type == "identifier":
            known, _, literal = self._binding(ctx, rs.text(node), node.start_byte)
            if known:
                return literal
            item = self._lookup(ctx.module, rs.text(node), 0)
            return item[1] if item is not None and item[0] == "const" else None
        if node.type == "scoped_identifier":
            item = self._resolve(ctx.module, rs.path_segments(node) or [], 0)
            return item[1] if item is not None and item[0] == "const" else None
        if node.type == "call_expression":
            function = rs.field(node, "function")
            if function is not None and function.type == "field_expression" and rs.text(rs.field(function, "field")) in ("to_string", "to_owned", "into"):
                return self._literal(rs.field(function, "value"), ctx)
        return None

    def _format_text(self, node: Node | None, ctx: Context) -> str | None:
        """For URLs: a literal, or the format string of `format!("...", ..)`."""
        node = rs.unwrap(node)
        literal = self._literal(node, ctx)
        if literal is not None:
            return literal
        if node is not None and node.type == "macro_invocation" and rs.text(rs.field(node, "macro")) == "format":
            tree = next((c for c in node.children if c.type == "token_tree"), None)
            first = next((c for c in tree.named_children), None) if tree is not None else None
            return rs.string_value(first)
        return None

    # ------------------------------------------------------------------ calls

    def _call(self, node: Node, ctx: Context) -> CallSite | None:
        function = rs.field(node, "function")
        if function is not None and function.type == "generic_function":
            function = rs.field(function, "function")
        if function is None:
            return None
        site = CallSite(text=rs.compact(function), line=rs.line(node), targets=[], via="unresolved")
        kind = function.type
        if kind == "identifier":
            name = rs.text(function)
            inner = self._inner(ctx.fn, name)
            known, _, _ = self._binding(ctx, name, node.start_byte)
            if inner and not known:
                return _set(site, [inner], "name")
            if known:
                return site  # a closure or a function pointer: cannot tell
            item = self._lookup(ctx.module, name, 0)
            if item is None:
                return _set(site, [], "name") if name in PRELUDE else site
            return self._from_item(site, item)
        if kind == "scoped_identifier":
            segments = rs.path_segments(function)
            if not segments:
                return site  # <T as Trait>::f and other qualified paths
            item = self._callee_item(segments, ctx)
            if item is None:
                if segments[0] not in ("crate", "self", "super", "Self") and self._lookup(ctx.module, segments[0], 0) is None:
                    return _set(site, [], "name")  # another crate we have no manifest for
                return site
            return self._from_item(site, item)
        if kind == "field_expression":
            method = rs.text(rs.field(function, "field"))
            receiver = rs.unwrap(rs.field(function, "value"))
            if receiver is not None and receiver.type == "self" and ctx.self_type is not None:
                return self._method_call(site, ctx.self_type, method, "self")
            found = self._type_of(receiver, ctx)
            if found is not None:
                return self._method_call(site, found, method, "typed")
            traits = self.trait_names.get(method, [])
            if len(traits) == 1 and len(self.impls_of_trait.get(traits[0], [])) >= 2:
                return _set(site, self._dispatch(traits[0], method), "dynamic")
            return site if method in self.method_names else _set(site, [], "name")
        return site

    def _from_item(self, site: CallSite, item: Item) -> CallSite:
        kind = item[0]
        if kind == "fn":
            return _set(site, [item[1]], "name")
        if kind in ("type", "variant", "ext", "const"):
            return _set(site, [], "name")
        if kind == "member":
            owner, method = item[1], item[2]
            if owner[0] == "type":
                fn_id = self._method(owner[1], method)
                if fn_id:
                    return _set(site, [fn_id], "name")
                return site if method in self.method_names else _set(site, [], "name")
            if owner[0] == "trait":
                targets = self._dispatch(owner[1], method)
                return _set(site, targets, "dynamic") if targets else site
        return site

    def _method_call(self, site: CallSite, owner: Item, method: str, via: str) -> CallSite:
        if owner[0] == "type":
            fn_id = self._method(owner[1], method)
            if fn_id:
                return _set(site, [fn_id], via)
        elif owner[0] == "trait":
            targets = self._dispatch(owner[1], method)
            if targets:
                return _set(site, targets, "dynamic")
        elif owner[0] == "ext":
            return _set(site, [], "name")
        return site if method in self.method_names else _set(site, [], "name")

    def _passed_by_name(self, node: Node, ctx: Context) -> list[CallSite]:
        """`.map(parse)`: a project function given by name to another call (likely called)."""
        arguments = rs.field(node, "arguments")
        found: list[CallSite] = []
        for argument in rs.named(arguments) if arguments is not None else []:
            if argument.type not in ("identifier", "scoped_identifier") or (argument.start_byte, argument.end_byte) in self.route_args:
                continue
            segments = rs.path_segments(argument)
            if not segments:
                continue
            if len(segments) == 1 and self._binding(ctx, segments[0], argument.start_byte)[0]:
                continue
            item = self._callee_item(segments, ctx)
            fn_id = item[1] if item is not None and item[0] == "fn" else None
            if item is not None and item[0] == "member" and item[1][0] == "type":
                fn_id = self._method(item[1][1], item[2])
            if fn_id:
                found.append(CallSite(text=rs.text(argument), line=rs.line(argument), targets=[_target(fn_id)], via="typed"))
        return found

    def _macro_calls(self, node: Node, ctx: Context) -> list[CallSite]:
        """Inside a macro's arguments only the plain `name(` shape counts, and only if it resolves."""
        found: list[CallSite] = []
        trees = [c for c in node.children if c.type == "token_tree"]
        while trees:
            tree = trees.pop(0)
            tokens = tree.children
            for index, token in enumerate(tokens):
                if token.type == "token_tree":
                    trees.append(token)
                    continue
                if token.type != "identifier" or index + 1 >= len(tokens):
                    continue
                after = tokens[index + 1]
                before = tokens[index - 1].type if index > 0 else ""
                if after.type != "token_tree" or rs.text(after)[:1] != "(" or before in ("::", "!"):
                    continue
                name = rs.text(token)
                if before == ".":  # receiver.name( : only `self` or a local whose project type we saw
                    site = self._macro_method(tokens, index, name, ctx)
                    if site is not None:
                        found.append(site)
                    continue
                if self._binding(ctx, name, token.start_byte)[0]:
                    continue
                fn_id = self._inner(ctx.fn, name)
                item = ("fn", fn_id) if fn_id else self._lookup(ctx.module, name, 0)
                if item is not None and item[0] == "fn":
                    found.append(CallSite(text=name, line=rs.line(token), targets=[_target(item[1])], via="typed"))
        found.sort(key=lambda site: site.line)
        return found

    def _macro_method(self, tokens: list[Node], index: int, method: str, ctx: Context) -> CallSite | None:
        """`self.m(` written in a macro's arguments (`try_join!(self.a(), self.b())`) inside an `impl`:
        that type's method, as outside a macro, but always likely. Nothing for other receivers or chains."""
        if index < 2 or ctx.self_type is None:
            return None
        receiver = tokens[index - 2]
        if receiver.type != "self" or (index >= 3 and tokens[index - 3].type in (".", "::")):
            return None
        site = CallSite(text=f"self.{method}", line=rs.line(tokens[index]), targets=[], via="unresolved")
        site = self._method_call(site, ctx.self_type, method, "typed")
        return site if site.targets else None

    # ------------------------------------------------------------------ LLM and HTTP calls

    def _dotted(self, node: Node, ctx: Context) -> str | None:
        """The external name of a call, e.g. 'async_openai.Client.chat.create' or 'reqwest.get'."""
        function = rs.field(node, "function")
        if function is not None and function.type == "generic_function":
            function = rs.field(function, "function")
        if function is None:
            return None
        if function.type in ("identifier", "scoped_identifier"):
            segments = rs.path_segments(function)
            if not segments:
                return None
            item = self._callee_item(segments, ctx)
            if item is None and len(segments) > 1 and self._lookup(ctx.module, segments[0], 0) is None:
                if segments[0] not in ("crate", "self", "super", "Self"):
                    return ".".join(segments)
            return item[1] if item is not None and item[0] == "ext" else None
        if function.type != "field_expression":
            return None
        methods = [rs.text(rs.field(function, "field"))]
        base = rs.unwrap(rs.field(function, "value"))
        while base is not None and base.type == "call_expression":
            inner = rs.field(base, "function")
            if inner is None or inner.type != "field_expression":
                break
            methods.insert(0, rs.text(rs.field(inner, "field")))
            base = rs.unwrap(rs.field(inner, "value"))
        if "build" in methods:
            last = len(methods) - 1 - methods[::-1].index("build")
            if last == len(methods) - 1:
                return None
            owner = self._builder_root(base, ctx, 0) if base is not None else None
            methods = methods[last + 1 :]
        else:
            owner = self._type_of(base, ctx)
        methods = [m for m in methods if m not in PASS_THROUGH]
        if owner is None or owner[0] != "ext" or not methods:
            return None
        return ".".join([owner[1], *methods])

    def _external(self, node: Node, ctx: Context, count: int) -> int:
        dotted = self._dotted(node, ctx)
        match = match_dotted(detect.TABLE, dotted) if dotted else None
        if match is None:
            return count
        arguments = rs.field(node, "arguments")
        first = next(iter(rs.named(arguments)), None) if arguments is not None else None
        kwargs: dict[str, str] = {}
        if match.kind == "http_call":
            url = self._format_text(first, ctx)
            method = match.api.rsplit(".", 1)[-1]
            if method in detect.HTTP_METHODS:
                kwargs["method"] = method.upper()
            if url is not None and self._literal(first, ctx) is not None:
                kwargs["url"] = url
            host = detect.model_host(url) if url is not None else None
            if host is not None:
                match = Match(match.library, "llm_call", host)
        if match.kind == "llm_call":
            model = self._model(ctx)
            if model is not None:
                kwargs["model"] = model
        count += 1
        fact = ctx.fn.fact
        self.out.external_calls.append(
            ExternalCall(
                id=f"call:{fact.id.removeprefix('fn:')}#{count}",
                kind=match.kind,
                library=match.library,
                api=match.api,
                function=fact.id,
                file=fact.file,
                line=rs.line(node),
                end_line=rs.end_line(node),
                kwargs=dict(sorted(kwargs.items())),
            )
        )
        return count

    def _model(self, ctx: Context) -> str | None:
        """The model, when the function names exactly one: `.model("x")` or `"model": "x"` in json!."""
        body = rs.field(ctx.fn.node, "body")
        found: list[str] = []
        for node in rs.walk(body, stop=STOP) if body is not None else []:
            if node.type == "call_expression":
                function = rs.field(node, "function")
                if function is not None and function.type == "field_expression" and rs.text(rs.field(function, "field")) == "model":
                    arguments = rs.field(node, "arguments")
                    value = self._literal(next(iter(rs.named(arguments)), None), ctx) if arguments is not None else None
                    if value is not None and value not in found:
                        found.append(value)
            elif node.type == "token_tree":
                tokens = node.children
                for index in range(len(tokens) - 2):
                    if rs.string_value(tokens[index]) == "model" and tokens[index + 1].type == ":":
                        value = rs.string_value(tokens[index + 2])
                        if value is not None and value not in found:
                            found.append(value)
        return found[0] if len(found) == 1 else None

    # ------------------------------------------------------------------ entry points

    def _routes(self, nodes: list[Node], ctx: Context, axum: bool, actix: bool) -> None:
        """Axum `.route("/p", get(h).post(h2))` and Actix `.route("/p", web::get().to(h))`."""
        if not (axum or actix):
            return
        for node in nodes:
            if node.type != "call_expression":
                continue
            function = rs.field(node, "function")
            if function is None or function.type != "field_expression":
                continue
            name = rs.text(rs.field(function, "field"))
            arguments = rs.named(rs.field(node, "arguments")) if rs.field(node, "arguments") is not None else []
            if name == "route" and len(arguments) == 2:
                path = rs.string_value(arguments[0]) or ""
                self._route_handlers(arguments[1], path, ctx)
            elif name == "to" and actix and len(arguments) == 1 and not self._inside_route(node):
                method = self._actix_method(rs.field(function, "value"))
                self._add_handler(arguments[0], method or "", "", ctx)

    def _inside_route(self, node: Node) -> bool:
        parent = node.parent
        while parent is not None and parent.type not in ("block", "function_item"):
            if parent.type == "call_expression":
                function = rs.field(parent, "function")
                if function is not None and function.type == "field_expression" and rs.text(rs.field(function, "field")) == "route":
                    return True
            parent = parent.parent
        return False

    def _route_handlers(self, router: Node, path: str, ctx: Context) -> None:
        calls = [router] if router.type == "call_expression" else []
        calls += [n for n in rs.walk(router) if n.type == "call_expression"]
        for call in calls:
            function = rs.field(call, "function")
            arguments = rs.named(rs.field(call, "arguments")) if rs.field(call, "arguments") is not None else []
            if function is None or len(arguments) != 1:
                continue
            if function.type == "field_expression":
                method = rs.text(rs.field(function, "field"))
                if method == "to":
                    self._add_handler(arguments[0], self._actix_method(rs.field(function, "value")) or "", path, ctx)
                elif method in ROUTE_METHODS:
                    self._add_handler(arguments[0], method, path, ctx)
            else:
                segments = rs.path_segments(function)
                if segments and segments[-1] in ROUTE_METHODS:
                    self._add_handler(arguments[0], segments[-1], path, ctx)

    def _actix_method(self, receiver: Node | None) -> str | None:
        receiver = rs.unwrap(receiver)
        if receiver is None or receiver.type != "call_expression":
            return None
        segments = rs.path_segments(rs.field(receiver, "function"))
        return segments[-1] if segments and segments[-1] in ROUTE_METHODS else None

    def _add_handler(self, handler: Node, method: str, path: str, ctx: Context) -> None:
        segments = rs.path_segments(handler) if handler.type in ("identifier", "scoped_identifier") else None
        if not segments:
            return
        self.route_args.add((handler.start_byte, handler.end_byte))
        item = self._callee_item(segments, ctx)
        if item is None or item[0] != "fn":
            return
        words = " ".join(w for w in ("web route", method.upper() if method != "any" else "ANY", path) if w)
        self._root(item[1], words)

    def _root(self, fn_id: str, reason: str) -> None:
        reasons = self.m.roots.setdefault(fn_id, [])
        if reason not in reasons:
            reasons.append(reason)

    def _entry_points(self) -> None:
        for view, file, kind, declared, written in self.views:
            info = self.m.files.get(file)
            if kind != "bin" or info is None:
                continue
            main = next((fn for fn in info.functions if fn.fact.qualname == "main" and fn.scope == () and fn.outer is None and fn.impl is None and fn.trait is None), None)
            if main is None:
                continue
            self._root(main.fact.id, "main() function")
            if declared:
                self._root(main.fact.id, f"Cargo [[bin]] '{written}'")
            for decorator in main.fact.decorators:
                if decorator in ("tokio::main", "actix_web::main", "async_std::main") or decorator.startswith(("tokio::main(", "actix_web::main(")):
                    self._root(main.fact.id, f"async main (#[{decorator.split('(')[0]}])")
            crate = view.crate
            if crate is not None and "clap" in crate.deps and self._has_clap_parser(view):
                self._root(main.fact.id, "command line (clap)")
        for info in self.m.files.values():
            module = self.modules.get((info.file, ()))
            crate = module.view.crate if module else None
            deps = set(crate.deps) if crate else set()
            uses = {u.path[0] for items in info.scopes.values() for u in items.uses if u.path}
            if "actix_web" not in deps and "actix_web" not in uses:
                continue
            for fn in info.functions:
                for decorator in fn.fact.decorators:
                    head, _, rest = decorator.partition("(")
                    method = head.rsplit("::", 1)[-1]
                    if method in ROUTE_ATTRIBUTES and (head == method or head.startswith("actix_web::")) and rest:
                        path = rest.split(",")[0].strip().strip(")").strip('"')
                        self._root(fn.fact.id, f"web route {method.upper()} {path}")

    def _has_clap_parser(self, view: CrateView) -> bool:
        """A `#[derive(Parser)]` in a module of this binary (or of its package's library)."""
        lib = view.externs.get(view.crate.name) if view.crate is not None else None
        for module in self.modules.values():
            if (module.view is view or (lib is not None and module.view is lib.view)) and "Parser" in module.items.derives:
                return True
        return False


def _child_folder(file: str, scope: Scope, is_root: bool) -> str:
    """Where `mod x;` looks for x.rs / x/mod.rs: next to a crate root or mod.rs, else in a folder
    named after the file; inline modules add their names."""
    folder = posixpath.dirname(file)
    stem = posixpath.basename(file).removesuffix(".rs")
    own = folder if (is_root or stem == "mod") else posixpath.join(folder, stem)
    return posixpath.join(own, *scope) if (own or scope) else ""


def _names_a_type(node: Node) -> bool:
    """Is this identifier in a pattern the enum, variant or struct it matches (not a bound name)?"""
    parent = node.parent
    if parent is None:
        return False
    if parent.type in ("scoped_identifier", "scoped_type_identifier"):
        return True
    return parent.type in ("tuple_struct_pattern", "struct_pattern") and parent.child_by_field_name("type") == node


def _target(fn_id: str) -> str:
    """CallSite targets are function ids without "fn:" (what the shared index looks up)."""
    return fn_id.removeprefix("fn:")


def _set(site: CallSite, targets: list[str], via: str) -> CallSite:
    site.targets = [_target(t) for t in targets]
    site.via = via  # type: ignore[assignment]
    return site
