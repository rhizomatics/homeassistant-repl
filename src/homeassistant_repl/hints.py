"""Hints for an error someone is about to read: what they may have meant, as
notes on the exception (`BaseException.add_note`).

A lookup that fails may be code testing whether something is there - `in` and
`.get()` on the object tree are exactly that - so what it raises only says how
to work out its hint, with hinted(), and add_hints() does so once the error is
going to be shown.

The same file is in the shell and in the Live Server, and a test keeps the two
copies identical. It knows nothing of Home Assistant.
"""

from __future__ import annotations

import contextlib
import difflib
import traceback
from collections.abc import Callable, Collection, Iterable, Iterator

_HINT = "_ha_repl_hint"


def hinted[E: BaseException](err: E, hint: Callable[[], str | None]) -> E:
    """`err`, with a hint that is only worked out if the error is shown."""
    setattr(err, _HINT, hint)
    return err


def chain(err: BaseException) -> Iterator[BaseException]:
    """`err`, then each exception a traceback shows as leading to it."""
    seen: set[int] = set()
    current: BaseException | None = err
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        yield current
        if current.__cause__ is not None:
            current = current.__cause__
        else:
            current = None if current.__suppress_context__ else current.__context__


def add_hints(err: BaseException) -> None:
    """Add the hints of `err`, and of what led to it, as notes on them."""
    for each in chain(err):
        hint = getattr(each, _HINT, None)
        if hint is None:
            continue
        setattr(each, _HINT, None)  # once only, however often it's shown
        # A hint that can't be worked out mustn't hide the error itself.
        with contextlib.suppress(Exception):
            if text := hint():
                each.add_note(text)


def python_hint(err: BaseException) -> str | None:
    """Python's own "Did you mean: 'states'?", which only its standard
    traceback has: it isn't in str(err), so nor in a traceback drawn from that."""
    if not isinstance(err, (AttributeError, ImportError, NameError)):
        return None
    try:
        message = str(err)
        shown = str(traceback.TracebackException(type(err), err, err.__traceback__, limit=0))
    except Exception:  # ruff: ignore[catch-exception-or-base-exception] - a broken __str__ or __dir__ can raise anything
        return None
    return (shown.removeprefix(message).lstrip(". ") or None) if shown.startswith(message) else None


def notes(err: BaseException) -> list[str]:
    """The notes to show with `err`, Python's own hint first."""
    hint = python_hint(err)
    return ([hint] if hint else []) + [str(note) for note in getattr(err, "__notes__", None) or ()]


def close(wanted: str, known: Iterable[str]) -> list[str]:
    """The few of `known` most like `wanted`, whatever their case: the best
    match, and any others about as good."""
    folded = wanted.casefold()
    by_folded = {name.casefold(): name for name in known}
    found = [
        (difflib.SequenceMatcher(None, match, folded).ratio(), by_folded[match])
        for match in difflib.get_close_matches(folded, by_folded)
    ]
    return [name for ratio, name in found if ratio >= found[0][0] - 0.1]


def did_you_mean(names: Iterable[str]) -> str | None:
    """Worded as Python words its own."""
    quoted = [repr(name) for name in names]
    return f"Did you mean: {' or '.join(quoted)}?" if quoted else None


def no_such(kind: str, wanted: str, names: Callable[[], Iterable[str]]) -> KeyError:
    """The KeyError for a name that isn't one of `names`, with the closest
    of them as its hint."""
    return hinted(KeyError(f"no such {kind}: {wanted!r}"), lambda: did_you_mean(close(wanted, names())))


def missing_path(
    full: tuple[str, ...],
    paths: Iterable[tuple[str, str, str]],
    *,
    scope: int = 0,
    entity_ids: Collection[str] | None = None,
    actions: str = "action",
) -> str | None:
    """What may have been meant by a path that isn't in the object tree.

    `full` is the path's parts from the root, the first `scope` of them those
    of the subtree it was looked up in: a suggestion is worded to be used in
    that same subtree. `paths` is everything in the tree. An entity id is a
    path of one part, and is answered with one of `entity_ids` or, if there
    are none given, a path.
    """
    paths = list(paths)
    by_id = {f"{domain}.{name}": f"/{owner}/{domain}/{name}" for owner, domain, name in paths if domain != actions}
    if len(full) == 1 and "." in full[0]:
        if entity_ids is not None and full[0] not in by_id:
            return did_you_mean(_like_id(full[0], entity_ids))
        return did_you_mean(by_id[entity_id] for entity_id in _like_id(full[0], by_id))
    if len(full) == 3 and (elsewhere := by_id.get(entity_id := f"{full[1]}.{full[2]}")):
        return f"{entity_id!r} is at {elsewhere!r}"
    for depth, part in enumerate(full):
        below = {path[depth] for path in paths if path[:depth] == full[:depth]}
        if part not in below:
            before = full[scope:depth]
            return did_you_mean("/" + "/".join((*before, name)) for name in close(part, below))
    # It's all there, so was only missing the "/"
    return did_you_mean(["/" + "/".join(full[scope:])])


def _like_id(wanted: str, entity_ids: Collection[str]) -> list[str]:
    if wanted in entity_ids:
        return [wanted]
    domain, _, name = wanted.partition(".")
    if same_name := sorted(e for e in entity_ids if e.partition(".")[2] == name):
        return same_name[:3]
    if names := [e.partition(".")[2] for e in entity_ids if e.partition(".")[0] == domain]:
        # By name alone, or a long domain makes everything in it look alike
        return [f"{domain}.{match}" for match in close(name, names)]
    return close(wanted, entity_ids)
