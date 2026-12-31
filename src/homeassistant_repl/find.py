"""`ha-repl find`, and what `ha-repl mcp` finds things with: obj.find() in
API mode, as plain data with a limit on how much of it there is."""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

from .api_objtree import ACTION, ApiAction, ApiObjTree
from .client import HaReplError
from .hints import add_hints, close, did_you_mean, missing_path, notes

DEFAULT_LIMIT = 100
# The most domains or integrations to list in a note, for want of a close one.
_FEW = 10

# State attributes that are credentials, or have one in them, and so are left
# out: pictures are at a URL with a token in it, as are ring's `video_url` and
# netatmo's `vpn_url` and `local_url`, and elkm1's `code` is what was typed on
# an alarm's keypad.
_SECRET_NAMES = frozenset({"entity_picture", "entity_picture_local", "video_url", "vpn_url", "local_url", "code"})
_SECRET_NAME = re.compile(r"(^|_)(token|secret|password|passwd|api_?key|credentials?)$", re.IGNORECASE)
# The same, in the value of any other: a URL that's signed, or has a password.
_SECRET_VALUE = re.compile(
    r"[?&][\w-]*(token|secret|password|passwd|api_?key|auth_?sig|signature)=|://[^/\s:@]*:[^/\s@]+@", re.IGNORECASE
)


def find(
    tree: ApiObjTree,
    path: str = "/",
    *,
    limit: int = DEFAULT_LIMIT,
    attributes: bool = False,
    object_type: str | None = None,
    **filters: Any,
) -> dict[str, Any]:
    """What tree.find(path, **filters) gives, in order of path: `found`, at
    most `limit` of them, how many there are in `total`, and whether that's
    more than are here in `truncated`. With `attributes`, each entity has
    those of its state. `notes` is as notes_on() has it. Raises HaReplError
    for a filter that can't be right, such as an area there isn't."""

    try:
        paths = sorted(tree.find_paths(path, object_type=object_type, **filters))
        lost = not paths and not any(True for _ in tree.find_paths(path, object_type=object_type))
    except re.error as err:
        raise HaReplError(f"not a regular expression: {err}") from err
    except (KeyError, ValueError) as err:
        add_hints(err)
        # Its first argument, as a KeyError's own text is the repr of that.
        raise HaReplError(". ".join([str(err.args[0]), *notes(err)])) from err
    return {
        "found": [_described(tree, where, attributes) for where in paths[:limit]],
        "total": len(paths),
        "truncated": len(paths) > limit,
        "notes": notes_on(path, tree.find_paths(object_type=object_type), object_type, lost=lost, **filters),
    }


def notes_on(
    path: str,
    known: Iterable[str],
    object_type: str | None,
    *,
    lost: bool,
    domain: str | list[str] | None = None,
    platform: str | list[str] | None = None,
    **_: Any,
) -> list[str]:
    """What may be a mistake in what was asked for, rather than there being
    none: a domain or integration that nothing at all has, or a path that's
    `lost`, leading nowhere, each with what may have been meant. Not errors,
    as none may be the true answer. `known` is the path of everything of the
    kind looked for, so nothing else can be given away by a note."""
    parts = [(owner, kind, name) for owner, kind, name in (where.strip("/").split("/") for where in known)]
    thing = object_type or "entity or action"
    found: list[str] = []
    for has, place, values in (("has the domain", 1, domain), ("is from the integration", 0, platform)):
        there = sorted({each[place] for each in parts})
        for value in [values] if isinstance(values, str) else values or ():
            if value not in there:
                few = f"There are only: {', '.join(there)}" if 0 < len(there) <= _FEW else None
                found.append(_note(f"no {thing} {has} {value!r}", did_you_mean(close(value, there)) or few))
    # A pattern may well match nothing, but an entity id or a path was meant to be there
    if lost and re.fullmatch(r"\w+\.\w+|[\w/]+", path):
        ids = [f"{owner if kind == ACTION else kind}.{name}" for owner, kind, name in parts]
        full = tuple(part for part in path.split("/") if part)
        found.append(_note(f"no {thing} is at {path!r}", missing_path(full, parts, entity_ids=ids, actions=ACTION)))
    return found


def _note(problem: str, hint: str | None) -> str:
    return f"{problem}. {hint}" if hint else problem


def _described(tree: ApiObjTree, path: str, attributes: bool) -> dict[str, Any]:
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
    entity = {
        "entity_id": thing.entity_id,
        "path": path,
        "name": thing.name,
        "state": thing.state,
        "unit": thing.unit_of_measurement,
        "area": area.get("name", thing.area_id),
    }
    if attributes:
        entity["attributes"] = without_secrets(thing.state_attributes)
    return entity


def without_secrets(value: Any) -> Any:
    """An entity's state attributes, less any credentials, however deep."""
    if isinstance(value, dict):
        return {
            key: without_secrets(item)
            for key, item in value.items()
            if key not in _SECRET_NAMES
            and not _SECRET_NAME.search(str(key))
            and not (isinstance(item, str) and _SECRET_VALUE.search(item))
        }
    if isinstance(value, list):
        return [without_secrets(item) for item in value if not (isinstance(item, str) and _SECRET_VALUE.search(item))]
    return value


def as_text(result: dict[str, Any]) -> str:
    """A line for each thing found: its id, state and name. Under it, one for
    each of its attributes, if they're there."""
    lines = []
    for thing in result["found"]:
        if "action" in thing:
            parts = [thing["action"], "(action)", thing["name"]]
        else:
            state = "(no state)" if thing["state"] is None else thing["state"]
            parts = [thing["entity_id"], state, thing["unit"], thing["name"]]
        lines.append("  ".join(str(part) for part in parts if part))
        for name, value in thing.get("attributes", {}).items():
            lines.append(f"    {name}: {value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)}")
    if result["truncated"]:
        lines.append(f"... {result['total'] - len(result['found'])} more, with a higher --limit")
    return "\n".join(lines) or "nothing found"
