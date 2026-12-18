"""Names for Home Assistant's own Debug console, which starts every session
with only `hass`, and has no way for an integration to add more. Instead
of that, one line in the console brings them in:

    from custom_components.ha_repl_server.console import *

`obj`, the object tree - a mapping, so the console shows it as a tree to
click through: integration, domain, then entity or action. `ent_reg` and
`dev_reg`, the entity and device registries. `help()`, the condensed help of
the shell, written to the console rather than to Home Assistant's log as
Python's own help() would be, and `summary()` for the same as a string.
`source()`, where something's source is, with a link to it on GitHub at the
version running.

Each is made as it's imported, so every console session gets an `obj` of
its own. Console code runs on Home Assistant's event loop, which is where
async_get_hass() finds it; importing these from anywhere else fails.
"""

from __future__ import annotations

import io
import sys
from typing import Any

from homeassistant.core import async_get_hass
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_loaded_integration

from .complete import Source
from .complete import source as _source
from .const import DOMAIN
from .objtree import ObjTree
from .session import _capturing_help

__all__ = ["dev_reg", "ent_reg", "help", "obj", "source", "summary"]

# Declared, not bound: __getattr__ makes each when it's imported.
obj: ObjTree
ent_reg: er.EntityRegistry
dev_reg: dr.DeviceRegistry

# Wide enough for most signatures on one line in a browser, without the
# shell's terminal width to go by.
WIDTH = 100


def __getattr__(name: str) -> Any:
    """`obj`, `ent_reg` and `dev_reg`, made afresh for each import."""
    if name == "obj":
        return ObjTree(async_get_hass())
    if name == "ent_reg":
        return er.async_get(async_get_hass())
    if name == "dev_reg":
        return dr.async_get(async_get_hass())
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def summary(thing: Any, *, full: bool = False) -> str:
    """What `thing` is: for a class or an instance, its docstring, and its
    methods, properties and attributes with their types; for anything else,
    Python's own help. `full=True` is Python's own full help page."""
    out = io.StringIO()
    _capturing_help(out, color=False, width=WIDTH)(thing, full=full)
    return out.getvalue()


def help(*args: Any, full: bool = False) -> None:
    """Print `summary(thing)` in the console. Python's own help() writes to
    Home Assistant's standard output, its log, where the console shows
    nothing."""
    # The console's print, from the session the call comes from: the
    # builtin's would go to the log too.
    show = sys._getframe(1).f_globals.get("print", print)
    if not args:
        out = io.StringIO()
        _capturing_help(out, color=False, width=WIDTH)()
        show(out.getvalue())
        return
    show(summary(*args, full=full))


def source(thing: Any) -> Source | None:
    """Where the source of `thing` is - for an instance, its class's - with
    a link to that line on GitHub at the version running, where it's known.
    None for something with no source to find."""
    try:
        version = str(async_get_loaded_integration(async_get_hass(), DOMAIN).version)
    except Exception:  # ruff: ignore[catch-exception-or-base-exception] - not loaded: no link to this integration's own source
        version = ""
    versions = {"custom_components.ha_repl_server": version} if version else {}
    return _source("thing", {"thing": thing}, versions)
