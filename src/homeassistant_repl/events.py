"""`ha-repl find --type event`, and `ha-repl mcp`'s find_events: the event types
Home Assistant fires, which it can't list itself. See RFC0003.

They come from the event catalogue, made by dev/events/scan.py, whose copy in
this package is event_catalogue.json. A running Home Assistant adds how many
listeners each has, and so any event listened for that the catalogue lacks.
"""

from __future__ import annotations

import asyncio
import difflib
import functools
import json
import re
from importlib import resources
from typing import Any

from homeassistant_api.errors import HomeassistantAPIError

from .client import HaReplError
from .find import DEFAULT_LIMIT
from .hints import close, did_you_mean
from .rest import hass_api

# The integration of an event that's from none, but Home Assistant itself
CORE = "homeassistant"
# Seconds to wait for Home Assistant's listeners
LISTENERS_WAIT = 10.0
# The most names to explain in notes
_FEW = 10
# How like an event's a listener's must be to be taken for a misspelling of it,
# from 0 to 1: high, as a custom integration's may well be named much like one
_MISSPELT = 0.9
# What a name is, if it's in the catalogue but isn't an event's
_OTHERWISE = {
    "entity_event_type": "a value of `event_type` in an event entity's attributes, seen by its `state_changed`",
    "data_key": "a key in the data of an event",
    "unknown": "named like an event, but whether it's fired couldn't be told from the code",
}


@functools.cache
def catalogue() -> dict[str, Any]:
    return json.loads(resources.files(__package__).joinpath("event_catalogue.json").read_text(encoding="utf-8"))


async def listeners(url: str, token: str) -> dict[str, int]:
    """How many listeners each event type has now. One with none isn't there."""
    try:
        async with asyncio.timeout(LISTENERS_WAIT):
            api = await hass_api(url, token)
            try:
                return {event.event: event.listener_count for event in await api.get_events()}
            finally:
                await api.__aexit__(None, None, None)
    except TimeoutError as err:
        raise HaReplError(f"no answer in {LISTENERS_WAIT:g} seconds") from err
    except (HomeassistantAPIError, OSError, ValueError) as err:
        raise HaReplError(str(err)) from err


def find_events(
    path: str = "/",
    *,
    integration: list[str] | None = None,
    limit: int = DEFAULT_LIMIT,
    listening: dict[str, int] | HaReplError,
) -> dict[str, Any]:
    """The events whose type or constant `path` matches from its start, in the
    form find() gives entities and actions. `listening` is what listeners()
    gave, or why it couldn't, which leaves `listeners` null in each event."""
    try:
        pattern = re.compile("" if path == "/" else path)
    except re.error as err:
        raise HaReplError(f"not a regular expression: {err}") from err
    listed = catalogue()
    counts = None if isinstance(listening, HaReplError) else listening

    def wanted(entry: dict[str, Any]) -> bool:
        return (not integration or _owner(entry) in integration) and any(
            pattern.match(entry[name]) for name in ("event_type", "constant") if name in entry
        )

    matched = [entry for entry in listed["events"] if wanted(entry)]
    found = [_described(entry, listed, counts) for entry in matched if entry["kind"] == "event"]
    known = {entry["event_type"] for entry in listed["events"] if entry["kind"] == "event"}
    # Whose these are isn't known, so none is from an integration asked for.
    # "*" is a listener for every event.
    extra = [] if integration else sorted(name for name in counts or () if name not in known and name != "*")
    extra = [name for name in extra if pattern.match(name)]
    found += [_uncatalogued(name, (counts or {})[name], known) for name in extra]
    found.sort(key=lambda event: event["event_type"])

    notes = [_near_miss(entry) for entry in matched if entry["kind"] != "event"] if path != "/" or integration else []
    if len(notes) > _FEW:
        notes[_FEW:] = [f"{len(notes) - _FEW} more like these aren't events either"]
    notes += _mistakes(path, integration, listed["events"], known | set(counts or ()), nothing=not (found or notes))
    if extra:
        notes.append(
            "an event with `catalogued` false is listened for, but isn't one the catalogue has: it may be a custom "
            "integration's, or have a name made up as it runs, or be mistyped and never fire"
        )
    if isinstance(listening, HaReplError):
        notes.append(f"listeners not counted, as Home Assistant couldn't be asked: {listening}")
    return {
        "found": found[:limit],
        "total": len(found),
        "truncated": len(found) > limit,
        "notes": notes,
        "catalogue_release": listed["home_assistant"],
    }


def _owner(entry: dict[str, Any]) -> str:
    return entry.get("domain", CORE)


def _described(entry: dict[str, Any], listed: dict[str, Any], counts: dict[str, int] | None) -> dict[str, Any]:
    template = listed.get("dev_source_url" if entry.get("upcoming") else "source_url")
    return {
        "event_type": entry["event_type"],
        "integration": _owner(entry),
        "catalogued": True,
        "certain": entry["certain"],
        "constant": f"{entry['module']}.{entry['constant']}" if "constant" in entry else None,
        "source": template.format(path=entry["path"], line=entry["line"]) if template and "path" in entry else None,
        "release": "upcoming" if entry.get("upcoming") else "going" if entry.get("going") else "current",
        "note": entry.get("note"),
        "listeners": None if counts is None else counts.get(entry["event_type"], 0),
    }


def _uncatalogued(event_type: str, count: int, known: set[str]) -> dict[str, Any]:
    nothing = dict.fromkeys(("constant", "source", "release"))
    return {
        "event_type": event_type,
        "integration": None,
        "catalogued": False,
        "certain": False,
        **nothing,
        "note": did_you_mean(difflib.get_close_matches(event_type, known, n=1, cutoff=_MISSPELT)),
        "listeners": count,
    }


def _near_miss(entry: dict[str, Any]) -> str:
    return f"{entry['event_type']!r} ({_owner(entry)}) isn't known to be an event: it's {_OTHERWISE[entry['kind']]}"


def _mistakes(
    path: str, integration: list[str] | None, entries: list[dict[str, Any]], names: set[str], *, nothing: bool
) -> list[str]:
    """What nothing has, and what may have been meant. Not that there's no
    such event, as the catalogue is of Home Assistant's own code only."""
    owners = {_owner(entry) for entry in entries if entry["kind"] == "event"}
    problems = [
        (f"no event in the catalogue is from the integration {value!r}", did_you_mean(close(value, owners)))
        for value in integration or ()
        if value not in owners
    ]
    if nothing and not problems and re.fullmatch(r"[\w.]+", path):
        problems.append((f"no event is named {path!r}", did_you_mean(close(path, names))))
    elsewhere = "The catalogue doesn't cover custom integrations"
    return [". ".join([problem, hint or elsewhere]) for problem, hint in problems]


def as_text(result: dict[str, Any]) -> str:
    """A line for each event: its type, integration and constant, and what's
    to be known of it."""
    lines = []
    for event in result["found"]:
        count = event["listeners"]
        said = [
            None if event["catalogued"] else "not in the catalogue",
            None if event["certain"] or not event["catalogued"] else "probably",
            event["release"] if event["release"] not in {None, "current"} else None,
            None if count is None else f"{count} listener{'' if count == 1 else 's'}",
        ]
        about = ", ".join(each for each in said if each)
        parts = [event["event_type"], event["integration"], event["constant"], f"({about})" if about else None]
        lines.append("  ".join(part for part in parts if part))
        if event["note"]:
            lines.append(f"    {event['note']}")
    if result["truncated"]:
        lines.append(f"... {result['total'] - len(result['found'])} more, with a higher --limit")
    return "\n".join(lines) or "nothing found"
