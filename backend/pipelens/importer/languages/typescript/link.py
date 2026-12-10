"""After all files: follow imports and re-exports to the project function a call means.

A name is looked up in its file: a function, a class, an object literal, or an import.
An import is looked up in the exports of the file it names (`export { a as b }`,
`export * from`, `module.exports`), with a depth limit. A package name is outside
the project and gives no target. Whatever cannot be found stays `via="unresolved"`.
"""

from __future__ import annotations

from dataclasses import dataclass

from pipelens.importer.facts import CallSite
from pipelens.importer.languages.base import ParsedProject, fact_id
from pipelens.importer.languages.typescript.manifests import Resolved, TsManifests
from pipelens.importer.languages.typescript.parse import TAG, Callee, FileInfo

MAX_DEPTH = 12


@dataclass(frozen=True)
class _Sym:
    """What a name stands for in the project."""

    kind: str  # "fn", "cls", "obj", "mod", "ext"
    file: str = ""
    name: str = ""  # qualname (fn / cls / obj) or dotted name (ext)


class Linker:
    def __init__(self, manifests: TsManifests, out: ParsedProject):
        self.manifests = manifests
        self.infos = manifests.infos
        self.functions = {f.id for f in out.functions}
        self.out = out
        self.dropped: set[int] = set()  # functions handed over by name that are not project functions

    def run(self) -> None:
        for file, info in sorted(self.infos.items()):
            for site, callee, via in info.pending:
                self._finish(site, info, callee, via)
            for name, base in sorted(info.class_bases.items()):
                found = self._resolve(info, base, 0)
                if found is not None and found.kind == "cls":
                    info.classes[name].bases = [fact_id("cls", TAG, found.file, found.name).removeprefix("cls:")]
        if self.dropped:
            for function in self.out.functions:
                function.calls = [c for c in function.calls if id(c) not in self.dropped]
            for module in self.out.modules:
                module.entry_calls = [c for c in module.entry_calls if id(c) not in self.dropped]
        for file, info in sorted(self.infos.items()):
            for handler, reason in info.routes:
                for function_id in self._function_ids(info, handler):
                    self._add_entry(function_id, reason)
        self.out.warnings.extend(self.manifests.notes)

    def _add_entry(self, function_id: str, reason: str) -> None:
        reasons = self.manifests.entries.setdefault(function_id, [])
        if reason not in reasons:
            reasons.append(reason)

    def _function_ids(self, info: FileInfo, handler: Callee | str) -> list[str]:
        if isinstance(handler, str):
            return [handler]
        found = self._resolve(info, handler, 0)
        target = self._target(found, handler.new)
        return [f"fn:{target}"] if target and f"fn:{target}" in self.functions else []

    # ---- calls

    def _finish(self, site: CallSite, info: FileInfo, callee: Callee, via: str) -> None:
        if callee.base == "dispatch":
            holder = self._lookup_local(info.file, callee.name, 0)
            options = self._object_functions(holder) if holder is not None else None
            if options:
                site.targets, site.via = options, "dynamic"
            return
        found = self._resolve(info, callee, 0)
        if via == "handed":  # f(handler): only exactly one project function; otherwise the site is dropped
            target = self._target(found, False) if found is not None and found.kind == "fn" else None
            if target is not None and f"fn:{target}" in self.functions:
                site.targets, site.via = [target], "typed"
            else:
                self.dropped.add(id(site))
            return
        if found is not None and found.kind == "ext":
            site.via = "name"  # a package: known, not part of the project
            return
        target = self._target(found, callee.new)
        if via == "made":  # new Foo().send(): only a method Foo itself defines (never a guess)
            if found is None or found.kind != "fn" or target is None or f"fn:{target}" not in self.functions:
                return
            via = "name"
        if target is not None:
            site.targets, site.via = [target], via  # type: ignore[assignment]

    def _target(self, found: _Sym | None, new: bool) -> str | None:
        """The dotted name (an id without 'fn:') the call graph looks up."""
        if found is None:
            return None
        if found.kind == "fn":
            return fact_id("fn", TAG, found.file, found.name).removeprefix("fn:")
        if found.kind == "cls":  # new C() runs C's constructor (or an inherited one)
            return fact_id("fn", TAG, found.file, f"{found.name}.constructor").removeprefix("fn:")
        if found.kind == "mod":
            info = self.infos.get(found.file)
            if info is not None and info.module_value:
                return self._target(self._lookup_local(found.file, info.module_value, 0), new)
        return None

    def _object_functions(self, holder: _Sym) -> list[str]:
        """Every function an object literal holds, in the order written (`handlers[kind]()`)."""
        if holder.kind != "obj":
            return []
        info = self.infos[holder.file]
        local = info.locals.get(holder.name)
        targets: list[str] = []
        for value in (local.props if local else {}).values():
            found = self._prop(holder.file, value, 0)
            target = self._target(found, False) if found is not None and found.kind == "fn" else None
            if target and target not in targets:
                targets.append(target)
        return targets

    # ---- names

    def _resolve(self, info: FileInfo, callee: Callee, depth: int) -> _Sym | None:
        if callee.base == "this":
            found: _Sym | None = _Sym("cls", info.file, callee.name)
            attrs = callee.attrs
            if len(attrs) == 1:  # this.m(): the graph also looks in base classes
                return _Sym("fn", info.file, f"{callee.name}.{attrs[0]}")
        elif callee.base == "super":
            base = info.class_bases.get(callee.name)
            found = self._resolve(info, base, depth + 1) if base is not None else None
            attrs = callee.attrs
        else:
            found = self._lookup_local(info.file, callee.name, depth)
            attrs = callee.attrs
        for attr in attrs:
            if found is None:
                return None
            found = self._member(found, attr, depth)
        return found

    def _lookup_local(self, file: str, name: str, depth: int) -> _Sym | None:
        info = self.infos.get(file)
        if info is None or depth > MAX_DEPTH:
            return None
        local = info.locals.get(name)
        if local is None:
            return None
        if local.kind == "function":
            return _Sym("fn", file, local.qualname)
        if local.kind == "class":
            return _Sym("cls", file, local.qualname)
        if local.kind == "object":
            return _Sym("obj", file, local.qualname)
        return self._imported(local.target, local.imported, depth + 1)

    def _imported(self, target: Resolved | None, name: str, depth: int) -> _Sym | None:
        if target is None or target[0] == "missing":
            return None
        if target[0] == "package":
            return _Sym("ext", name=target[1] if name == "*" else f"{target[1]}.{name}")
        if name == "*":
            return _Sym("mod", target[1])
        return self._lookup_export(target[1], name, depth)

    def _lookup_export(self, file: str, name: str, depth: int) -> _Sym | None:
        info = self.infos.get(file)
        if info is None or depth > MAX_DEPTH:
            return None
        export = info.exports.get(name)
        if export is not None:
            if export[0] == "local":
                return self._lookup_local(file, export[1], depth + 1)  # type: ignore[arg-type]
            return self._imported(export[1], export[2], depth + 1)  # type: ignore[arg-type, misc]
        if name == "default" and info.module_value:
            return self._lookup_local(file, info.module_value, depth + 1)
        if name == "default" and info.commonjs:
            return _Sym("mod", file)
        if name != "default":
            for star in info.star_exports:
                found = self._lookup_export(star, name, depth + 1)
                if found is not None:
                    return found
        if info.commonjs and name in info.locals and info.locals[name].kind == "function":
            return None
        return None

    def _member(self, found: _Sym, attr: str, depth: int) -> _Sym | None:
        if found.kind == "mod":
            return self._lookup_export(found.file, attr, depth + 1)
        if found.kind == "ext":
            return _Sym("ext", name=f"{found.name}.{attr}")
        if found.kind == "cls":
            return _Sym("fn", found.file, f"{found.name}.{attr}")
        if found.kind == "obj":
            local = self.infos[found.file].locals.get(found.name)
            value = local.props.get(attr) if local is not None else None
            return self._prop(found.file, value, depth) if value is not None else None
        return None

    def _prop(self, file: str, value: Callee | str, depth: int) -> _Sym | None:
        if isinstance(value, str):
            return _Sym("fn", file, value)
        return self._resolve(self.infos[file], value, depth + 1)


def link(manifests: TsManifests, out: ParsedProject) -> None:
    Linker(manifests, out).run()
