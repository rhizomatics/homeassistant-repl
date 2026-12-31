"""`ha-repl find`, and what `ha-repl mcp` finds things with: obj.find() in
API mode, as plain data with a limit on how much of it there is."""

from __future__ import annotations

import re
from typing import Any

from .api_objtree import ApiAction, ApiObjTree
from .client import HaReplError
from .hints import add_hints, notes

DEFAULT_LIMIT = 100


def find(tree: ApiObjTree, path: str = "/", *, limit: int = DEFAULT_LIMIT, **filters: Any) -> dict[str, Any]:
    """What tree.find(path, **filters) gives, in order of path: `found`, at
    most `limit` of them, how many there are in `total`, and whether that's
    more than are here in `truncated`. Raises HaReplError for a filter that
    can't be right, such as an area there isn't."""

    try:
        paths = sorted(tree.find_paths(path, **filters))
    except re.error as err:
        raise HaReplError(f"not a regular expression: {err}") from err
    except (KeyError, ValueError) as err:
        add_hints(err)
        # Its first argument, as a KeyError's own text is the repr of that.
        raise HaReplError(". ".join([str(err.args[0]), *notes(err)])) from err
    return {
        "found": [_described(tree, where) for where in paths[:limit]],
        "total": len(paths),
        "truncated": len(paths) > limit,
    }


def _described(tree: ApiObjTree, path: str) -> dict[str, Any]:
    thing: Any = tree[path]
    if isinstance(thing, ApiAction):
        return {
            "action": thing.action_id,
            "path": path,
            "name": thing.name,
            "description": thing.description,
            "fields": thing.fields,
            "target": thing.target,
            "supports_response": thing.supports_response,
        }
    area = tree.cache.areas.get(thing.area_id or "", {})
    return {
        "entity_id": thing.entity_id,
        "path": path,
        "name": thing.name,
        "state": thing.state,
        "unit": thing.unit_of_measurement,
        "area": area.get("name", thing.area_id),
    }


def as_text(result: dict[str, Any]) -> str:
    """A line for each thing found: its id, state and name."""
    lines = []
    for thing in result["found"]:
        if "action" in thing:
            parts = [thing["action"], "(action)", thing["name"]]
        else:
            state = "(no state)" if thing["state"] is None else thing["state"]
            parts = [thing["entity_id"], state, thing["unit"], thing["name"]]
        lines.append("  ".join(str(part) for part in parts if part))
    if result["truncated"]:
        lines.append(f"... {result['total'] - len(result['found'])} more, with a higher --limit")
    return "\n".join(lines) or "nothing found"
