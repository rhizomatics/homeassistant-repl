"""Completing an import with what Home Assistant's own Python has, for a
shell whose Python has no Home Assistant installed: the submodules of a
package, and the names in a module.

Imports nothing to find out. Submodules are listed from the package's
directory, and names read from the module if it's already loaded, or else
from its source. Reads files, so it's called in an executor job.
"""

from __future__ import annotations

import ast
import pkgutil
import sys
from collections.abc import Iterator
from importlib.machinery import PathFinder
from types import ModuleType

from .complete import HA_PACKAGES, LIMIT, Completions, Item, _item, _matching, context_start, import_at


def complete_import(text: str, limit: int = LIMIT) -> Completions | None:
    """The completions for the import being typed at the end of `text`.
    None if it isn't one from Home Assistant, or there's no such module."""
    if (wanted := import_at(text)) is None:
        return None
    module, members = wanted
    if module.partition(".")[0] not in HA_PACKAGES or (found := _find(module)) is None:
        return None
    loaded, file, path = found
    items = {info.name: Item(info.name, "module") for info in pkgutil.iter_modules(path) if info.name.isidentifier()}
    if members:
        if loaded is not None:
            items |= {name: _item(name, value) for name, value in list(vars(loaded).items())}
        elif file is not None:
            items |= {item.label: item for item in _defined(file)}
    return _matching(items, text[context_start(text) :], limit)


def _find(module: str) -> tuple[ModuleType | None, str | None, list[str]] | None:
    """The module if it's loaded, its source file, and where its submodules
    are - found a package at a time, since importlib.util.find_spec()
    imports the packages a module is in."""
    loaded: ModuleType | None = None
    file: str | None = None
    path: list[str] | None = None
    name = ""
    for part in module.split("."):
        name = f"{name}.{part}" if name else part
        if (loaded := sys.modules.get(name)) is not None:
            file, path = None, [str(entry) for entry in getattr(loaded, "__path__", ())]
            continue
        try:
            spec = PathFinder.find_spec(name, path)
        except KeyError:  # a namespace package inside one that isn't loaded
            return None
        if spec is None:
            return None
        file, path = spec.origin, list(spec.submodule_search_locations or ())
    return loaded, file, path or []


def _defined(file: str) -> Iterator[Item]:
    """The names a module's source binds at its top level."""
    if not file.endswith(".py"):
        return
    try:
        with open(file, "rb") as source:
            body = ast.parse(source.read()).body
    except OSError, SyntaxError, ValueError:
        return
    for node in body:
        match node:
            case ast.FunctionDef() | ast.AsyncFunctionDef():
                yield Item(node.name, "function")
            case ast.ClassDef():
                yield Item(node.name, "class")
            case ast.Import() | ast.ImportFrom():
                for alias in node.names:
                    if alias.name != "*":
                        yield Item((alias.asname or alias.name).partition(".")[0], "import")
            case ast.Assign(targets=targets):
                for target in targets:
                    if isinstance(target, ast.Name):
                        yield Item(target.id, "variable")
            case ast.AnnAssign(target=ast.Name(id=name)) | ast.TypeAlias(name=ast.Name(id=name)):
                yield Item(name, "variable")
