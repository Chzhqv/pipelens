"""Steps 2 and 3 for Python: parse one file with `ast` and collect its facts.

For every module we record its imports, classes, functions and the calls inside
each function. A call's target is written as a dotted name ("pkg.mod.func").
Whether that name really exists in the project is decided later, in graph.py.

Simplifications (v1):
- Imports anywhere in a file count for the whole file.
- Functions nested in functions are part of the outer function.
- A variable's type is the first thing that is assigned to it.
- Top-level code only becomes a "module" function if it calls an LLM or HTTP API.
"""

from __future__ import annotations

import ast
import tomllib
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pipelens.importer.facts import CallSite, ClassFact, ExternalCall, FunctionFact, ImportNote, ModuleFact
from pipelens.importer.languages.base import ParsedProject
from pipelens.importer.languages.python.choices import python_choices
from pipelens.importer.languages.python.detect import literal_kwargs, match_call
from pipelens.importer.languages.python.roots import ImportRoots, module_name
from pipelens.importer.languages.python.routes import RouteTable, read_routes

if TYPE_CHECKING:
    from pipelens.importer.fetch import FetchedProject

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef
MAX_TEXT_CHARS = 120
NO_LINK = "?"  # put before an imported name that only looks like a project module, so it never gets an arrow


def parse_python_file(
    project: FetchedProject, roots: ImportRoots, routes: RouteTable, file: str, out: ParsedProject
) -> None:
    """Add the facts of one Python file to `out`, and its web routes to `routes`. A file that cannot be parsed
    becomes a warning."""
    tree = _parse_file(project, file, out.warnings)
    if tree is not None:
        parser = _ModuleParser(out, tree, file, module_name(project.module_path(file)), roots)
        parser.run()
        read_routes(tree, file, parser.constants, parser.variable_name, routes)


def read_scripts(project: FetchedProject) -> dict[str, str]:
    """Command line entry points declared in the root pyproject.toml."""
    path = project.root / "pyproject.toml"
    if path.is_symlink() or not path.is_file():
        return {}
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        scripts = dict(data.get("tool", {}).get("poetry", {}).get("scripts", {}))
        scripts.update(data.get("project", {}).get("scripts", {}))
    except (OSError, ValueError, AttributeError, TypeError):
        return {}
    return {name: target for name, target in sorted(scripts.items()) if isinstance(target, str)}


def _parse_file(project: FetchedProject, file: str, warnings: list[ImportNote]) -> ast.Module | None:
    try:
        return ast.parse((project.root / file).read_bytes(), filename=file)
    except SyntaxError as exc:
        warnings.append(
            ImportNote(code="syntax_error", file=file, line=exc.lineno, message=f"Syntax error: {exc.msg}")
        )
    except (OSError, ValueError, RecursionError) as exc:
        warnings.append(ImportNote(code="file_skipped", file=file, message=f"Could not read: {exc}"))
    return None


# --------------------------------------------------------------------------- small ast helpers


def split_callee(node: ast.expr) -> tuple[ast.expr, list[str]]:
    """`a.b.c` -> (Name a, ['b', 'c']). The base may also be e.g. a Call."""
    attrs: list[str] = []
    while isinstance(node, ast.Attribute):
        attrs.append(node.attr)
        node = node.value
    return node, attrs[::-1]


def walk_without_defs(statements: list[ast.stmt]) -> Iterator[ast.AST]:
    """Every node of the statements, without going into functions or classes."""
    stack: list[ast.AST] = list(reversed(statements))
    while stack:
        node = stack.pop()
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        yield node
        stack.extend(reversed(list(ast.iter_child_nodes(node))))


def walk_body(function: FunctionNode) -> Iterator[ast.AST]:
    """Every node in a function's body, nested functions included."""
    for statement in function.body:
        yield from ast.walk(statement)


def iter_definitions(statements: list[ast.stmt]) -> Iterator[FunctionNode | ast.ClassDef]:
    """Functions and classes defined here, also inside if / try / with blocks."""
    for statement in statements:
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield statement
        elif isinstance(statement, (ast.If, ast.Try, ast.With)):
            blocks = [getattr(statement, name, []) for name in ("body", "orelse", "finalbody")]
            blocks += [handler.body for handler in getattr(statement, "handlers", [])]
            for block in blocks:
                yield from iter_definitions(block)


def is_main_guard(statement: ast.stmt) -> bool:
    """`if __name__ == "__main__":`"""
    if not isinstance(statement, ast.If) or not isinstance(statement.test, ast.Compare):
        return False
    sides = [statement.test.left, *statement.test.comparators]
    names = {s.id for s in sides if isinstance(s, ast.Name)}
    values = {s.value for s in sides if isinstance(s, ast.Constant) and isinstance(s.value, str)}
    return "__name__" in names and "__main__" in values


def _calls_in(nodes: Iterable[ast.AST]) -> list[ast.Call]:
    calls = [n for n in nodes if isinstance(n, ast.Call)]
    return sorted(calls, key=lambda c: (c.lineno, c.col_offset))


def _called_getattrs(nodes: list[ast.AST]) -> dict[ast.Call, ast.expr]:
    """`getattr(obj, name)` calls whose result is then called, mapped to `obj`.

    Plain attribute reads, and getattr with a literal name, are not dispatch.
    """

    def is_dispatch(node: ast.AST) -> bool:
        return (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "getattr"
            and len(node.args) >= 2
            and not isinstance(node.args[1], ast.Constant)
        )

    calls = [n for n in nodes if isinstance(n, ast.Call)]
    called_names = {c.func.id for c in calls if isinstance(c.func, ast.Name)}
    found = [c.func for c in calls if is_dispatch(c.func)]  # getattr(a, b)()
    for node in nodes:  # handler = getattr(a, b) ... handler()
        if isinstance(node, ast.Assign) and is_dispatch(node.value):
            if any(isinstance(t, ast.Name) and t.id in called_names for t in node.targets):
                found.append(node.value)
    return {getattr_call: getattr_call.args[0] for getattr_call in found}


def _argument_names(function: FunctionNode) -> list[str]:
    a = function.args
    names = [arg.arg for arg in a.posonlyargs + a.args]
    if a.vararg:
        names.append("*" + a.vararg.arg)
    names += [arg.arg for arg in a.kwonlyargs]
    if a.kwarg:
        names.append("**" + a.kwarg.arg)
    return names


def _optional_names(function: FunctionNode) -> list[str]:
    """Parameters that can be left out."""
    a = function.args
    positional = a.posonlyargs + a.args
    names = [arg.arg for arg in positional[len(positional) - len(a.defaults) :]]
    return names + [arg.arg for arg, default in zip(a.kwonlyargs, a.kw_defaults) if default is not None]


def _unparse(node: ast.AST) -> str:
    try:
        text = ast.unparse(node)
    except (ValueError, RecursionError):
        return "<expression>"
    return " ".join(text.split())[:MAX_TEXT_CHARS]


# --------------------------------------------------------------------------- one module


@dataclass
class _Scope:
    """What names mean at one place in a module."""

    types: dict[str, str] = field(default_factory=dict)  # variable -> dotted type
    class_qualname: str | None = None
    attr_types: dict[str, str] = field(default_factory=dict)  # self.<attr> -> dotted type


class _ModuleParser:
    """Collects the facts of one module into `parsed`."""

    def __init__(self, parsed: ParsedProject, tree: ast.Module, file: str, module: str, roots: ImportRoots):
        self.parsed = parsed
        self.tree = tree
        self.file = file
        self.module = module
        self.roots = roots
        self.relative: set[str] = set()  # aliases of relative imports: their names are fact names already
        self.is_package = file.endswith("__init__.py")
        self.aliases = self._collect_imports()
        self.top_names = {d.name for d in iter_definitions(tree.body)}
        self.constants = self._collect_constants()
        self.string_literals = {
            n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
        }
        self.module_types = self._infer_types(walk_without_defs(tree.body), _Scope())
        self.method_names: dict[str, list[str]] = {}  # class qualname -> method names

    def run(self) -> None:
        self.parsed.modules.append(
            ModuleFact(
                id=f"mod:{self.module}",
                name=self.module,
                file=self.file,
                docstring=ast.get_docstring(self.tree) or "",
                imports=dict(sorted(self.aliases.items())),
                entry_calls=self._entry_calls(),
            )
        )
        self._add_definitions(self.tree.body, prefix="", scope=_Scope())
        self._add_module_code()

    # ---- module level

    def _collect_imports(self) -> dict[str, str]:
        aliases: dict[str, str] = {}
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                for item in node.names:
                    if item.asname:
                        aliases.setdefault(item.asname, item.name)
                    else:  # `import a.b` binds the name `a`
                        top = item.name.split(".")[0]
                        aliases.setdefault(top, top)
            elif isinstance(node, ast.ImportFrom) and node.module != "__future__":
                base = self._import_base(node)
                for item in node.names:
                    if item.name != "*":
                        target = f"{base}.{item.name}" if base else item.name
                        alias = item.asname or item.name
                        if node.level and alias not in aliases:
                            self.relative.add(alias)
                        aliases.setdefault(alias, target)
        return aliases

    def _import_base(self, node: ast.ImportFrom) -> str:
        """The module in `from X import …`, with leading dots resolved."""
        if node.level == 0:
            return node.module or ""
        package = self.module.split(".")
        if not self.is_package:
            package = package[:-1]
        if node.level > 1:
            package = package[: -(node.level - 1)]
        return ".".join(package + ([node.module] if node.module else []))

    def _collect_constants(self) -> dict[str, str]:
        """Top-level `NAME = "literal"` assignments."""
        constants: dict[str, str] = {}
        for node in self.tree.body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
                if isinstance(node.value.value, (str, int, float)):
                    for target in node.targets:
                        if isinstance(target, ast.Name):
                            constants[target.id] = str(node.value.value)[:200]
        return constants

    def _entry_calls(self) -> list[CallSite]:
        """Calls that run when the file is started as a script."""
        if self.module.split(".")[-1] == "__main__":
            statements = self.tree.body
        else:
            statements = [s for guard in self.tree.body if is_main_guard(guard) for s in guard.body]
        scope = _Scope(types=self.module_types)
        return [self._call_site(call, scope) for call in _calls_in(walk_without_defs(statements))]

    def _add_module_code(self) -> None:
        """Script-style code: add a 'module' function if top-level code calls an API."""
        calls = _calls_in(walk_without_defs(self.tree.body))
        scope = _Scope(types=self.module_types)
        if not any(self._match(call, scope) for call in calls):
            return
        fact = FunctionFact(
            id=f"fn:{self.module}.<module>",
            module=self.module,
            qualname="<module>",
            name="<module>",
            kind="module",
            docstring=ast.get_docstring(self.tree) or "",
            file=self.file,
            line=min(call.lineno for call in calls),
            end_line=max(call.end_lineno or call.lineno for call in calls),
        )
        nodes = list(walk_without_defs(self.tree.body))
        fact.choices = python_choices(self.tree.body, nodes, _unparse)
        self._add_function(fact, nodes, scope)

    # ---- classes and functions

    def _add_definitions(self, statements: list[ast.stmt], prefix: str, scope: _Scope) -> None:
        for node in iter_definitions(statements):
            qualname = prefix + node.name
            if isinstance(node, ast.ClassDef):
                self._add_class(node, qualname)
            else:
                self._add_def(node, qualname, scope)

    def _add_class(self, node: ast.ClassDef, qualname: str) -> None:
        bases = [self._qualify_expr(base) or _unparse(base) for base in node.bases]
        self.parsed.classes.append(
            ClassFact(
                id=f"cls:{self.module}.{qualname}",
                module=self.module,
                qualname=qualname,
                bases=bases,
                docstring=ast.get_docstring(node) or "",
                file=self.file,
                line=node.lineno,
                end_line=node.end_lineno or node.lineno,
            )
        )
        self.method_names[qualname] = [
            d.name for d in iter_definitions(node.body) if not isinstance(d, ast.ClassDef)
        ]
        scope = _Scope(class_qualname=qualname, attr_types=self._infer_attr_types(node))
        self._add_definitions(node.body, qualname + ".", scope)

    def _add_def(self, node: FunctionNode, qualname: str, class_scope: _Scope) -> None:
        scope = _Scope(class_qualname=class_scope.class_qualname, attr_types=class_scope.attr_types)
        scope.types = {**self.module_types, **self._types_in_function(node)}
        fact = FunctionFact(
            id=f"fn:{self.module}.{qualname}",
            module=self.module,
            qualname=qualname,
            name=node.name,
            kind="method" if class_scope.class_qualname else "function",
            args=_argument_names(node),
            optional_args=_optional_names(node),
            docstring=ast.get_docstring(node) or "",
            decorators=[_unparse(d) for d in node.decorator_list],
            is_async=isinstance(node, ast.AsyncFunctionDef),
            file=self.file,
            line=node.lineno,
            end_line=node.end_lineno or node.lineno,
        )
        nodes = list(walk_body(node))
        fact.choices = python_choices(node.body, nodes, _unparse)
        self._add_function(fact, nodes, scope)

    def _add_function(self, fact: FunctionFact, nodes: list[ast.AST], scope: _Scope) -> None:
        """Record the function, its calls, and its LLM/HTTP calls."""
        count = 0
        dispatchers = _called_getattrs(nodes)
        for call in _calls_in(nodes):
            if call in dispatchers:
                fact.calls.append(self._dispatch_site(call, scope, fact.name, dispatchers[call]))
            else:
                fact.calls.append(self._call_site(call, scope))
            match = self._match(call, scope)
            if match is None:
                continue
            count += 1
            self.parsed.external_calls.append(
                ExternalCall(
                    id=f"call:{fact.id.removeprefix('fn:')}#{count}",
                    kind=match.kind,
                    library=match.library,
                    api=match.api,
                    function=fact.id,
                    file=self.file,
                    line=call.lineno,
                    end_line=call.end_lineno or call.lineno,
                    kwargs=literal_kwargs(call, match, self.constants),
                )
            )
        self.parsed.functions.append(fact)

    # ---- what a call points to

    def _match(self, call: ast.Call, scope: _Scope):
        dotted, _ = self._resolve(call.func, scope)
        return match_call(dotted.removeprefix(NO_LINK)) if dotted else None

    def _call_site(self, call: ast.Call, scope: _Scope) -> CallSite:
        dotted, via = self._resolve(call.func, scope)
        if dotted and dotted.startswith(NO_LINK):
            dotted, via = None, "name"
        return CallSite(text=_unparse(call.func), line=call.lineno, via=via, targets=[dotted] if dotted else [])

    def _dispatch_site(self, call: ast.Call, scope: _Scope, own_name: str, target: ast.expr) -> CallSite:
        """Guess what a called `getattr(target, name)` may run.

        Candidates are functions whose name appears as a string in this module:
        methods of the class for `self`, nothing for an imported object (we
        cannot tell), otherwise functions of this module.
        """
        names: list[str] = []
        prefix = self.module
        if isinstance(target, ast.Name) and target.id in ("self", "cls") and scope.class_qualname:
            prefix = f"{self.module}.{scope.class_qualname}"
            names = self.method_names.get(scope.class_qualname, [])
        elif not (isinstance(target, ast.Name) and target.id in self.aliases):
            names = [d.name for d in iter_definitions(self.tree.body) if not isinstance(d, ast.ClassDef)]
        found = sorted((set(names) & self.string_literals) - {own_name})
        targets = [f"{prefix}.{name}" for name in found]
        return CallSite(text="getattr", line=call.lineno, via="dynamic", targets=targets)

    def _resolve(self, callee: ast.expr, scope: _Scope) -> tuple[str | None, str]:
        """The dotted name of a callee, and how we found it."""
        base, attrs = split_callee(callee)
        if isinstance(base, ast.Call):  # e.g. OpenAI().chat.completions.create
            cls = self._qualify_expr(base.func)
            return (".".join([cls, *attrs]), "typed") if cls and attrs else (None, "name")
        if not isinstance(base, ast.Name):
            return None, "name"
        if base.id in ("self", "cls") and scope.class_qualname and attrs:
            return self._resolve_self(attrs, scope)
        if base.id in scope.types and attrs:
            return ".".join([scope.types[base.id], *attrs]), "typed"
        return self._qualify([base.id, *attrs]), "name"

    def _resolve_self(self, attrs: list[str], scope: _Scope) -> tuple[str | None, str]:
        if len(attrs) == 1:
            return f"{self.module}.{scope.class_qualname}.{attrs[0]}", "self"
        if attrs[0] in scope.attr_types:
            return ".".join([scope.attr_types[attrs[0]], *attrs[1:]]), "typed"
        return None, "name"

    def _qualify(self, parts: list[str]) -> str | None:
        """Replace the first part by what it was imported as, or mark it as ours."""
        head, rest = parts[0], parts[1:]
        if head in self.aliases:
            return self._imported(head, ".".join([self.aliases[head], *rest]))
        if head in self.top_names:
            return ".".join([self.module, head, *rest])
        return None

    def _imported(self, alias: str, dotted: str) -> str:
        """The name in fact ids of something imported; a package from outside the project keeps its own name."""
        if alias in self.relative:
            return dotted
        found = self.roots.qualify(dotted, self.file)
        if found is None and self.roots.is_project_name(dotted):
            return NO_LINK + dotted
        return found or dotted

    def _qualify_expr(self, node: ast.expr) -> str | None:
        base, attrs = split_callee(node)
        return self._qualify([base.id, *attrs]) if isinstance(base, ast.Name) else None

    def variable_name(self, node: ast.expr) -> str | None:
        """The dotted name of a module-level variable, also one from another file: "shop.api.router"."""
        base, attrs = split_callee(node)
        if not isinstance(base, ast.Name):
            return None
        return self._qualify([base.id, *attrs]) or ".".join([self.module, base.id, *attrs])

    # ---- variable types

    def _type_of_value(self, value: ast.expr | None) -> str | None:
        """`Foo()` (or `await Foo()`) has type Foo."""
        if isinstance(value, ast.Await):
            value = value.value
        return self._qualify_expr(value.func) if isinstance(value, ast.Call) else None

    def _infer_types(self, nodes: Iterator[ast.AST], scope: _Scope) -> dict[str, str]:
        """Variable -> dotted type, from `x = Foo()`, `x: Foo` and `with Foo() as x`."""
        types = scope.types
        for node in nodes:
            pairs: list[tuple[ast.expr, str | None]] = []
            if isinstance(node, ast.Assign):
                pairs = [(target, self._type_of_value(node.value)) for target in node.targets]
            elif isinstance(node, ast.AnnAssign):
                pairs = [(node.target, self._type_of_value(node.value) or self._qualify_expr(node.annotation))]
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                pairs = [(i.optional_vars, self._type_of_value(i.context_expr)) for i in node.items]
            for target, type_name in pairs:
                if isinstance(target, ast.Name) and type_name:
                    types.setdefault(target.id, type_name)
        return types

    def _types_in_function(self, function: FunctionNode) -> dict[str, str]:
        types: dict[str, str] = {}
        a = function.args
        for arg in a.posonlyargs + a.args + a.kwonlyargs:
            type_name = self._qualify_expr(arg.annotation) if arg.annotation else None
            if type_name:
                types[arg.arg] = type_name
        return self._infer_types(walk_body(function), _Scope(types=types))

    def _infer_attr_types(self, cls: ast.ClassDef) -> dict[str, str]:
        """`self.x = Foo()` or `self.x = argument_annotated_Foo` in any method."""
        types: dict[str, str] = {}
        for method in iter_definitions(cls.body):
            if isinstance(method, ast.ClassDef):
                continue
            local = self._types_in_function(method)
            for node in walk_body(method):
                if not isinstance(node, (ast.Assign, ast.AnnAssign)):
                    continue
                value_type = self._type_of_value(node.value)
                if isinstance(node.value, ast.Name):
                    value_type = local.get(node.value.id)
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for target in targets:
                    is_self = isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                    if is_self and target.value.id == "self" and value_type:
                        types.setdefault(target.attr, value_type)
        return types
