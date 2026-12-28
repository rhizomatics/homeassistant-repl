"""The event catalogue page, its tables and its CSV and JSON downloads, all
from dev/events/events.json, which dev/events/scan.py writes - and its RSS
feed of what changed, from that file's earlier versions in git. The domain
catalogue's page, docs_hooks/domain_catalogue.py, shares its history and feed.

llms-full.txt gets a shorter form of the table - see
docs_hooks/llmstxt_preprocess.py.
"""

from __future__ import annotations

import csv
import io
import itertools
import json
import subprocess  # nosec B404 - git, for the catalogue's own history
import xml.etree.ElementTree as ET  # nosec B405 - only writes XML, never parses it
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from email.utils import format_datetime
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

ROOT = Path(__file__).parent.parent
MARKER = "<!-- event-catalogue -->"
CATALOGUE = ROOT / "dev" / "events" / "events.json"
DOWNLOADS = "events"
FEED = "rss.xml"
# The domain catalogue, whose page each entry's integration links to
DOMAINS = ROOT / "dev" / "domains" / "domains.json"
# Versions of the catalogue the feed goes back over, newest first
FEED_ITEMS = 30
# The kinds a feed reader is told about: the events themselves. A constant
# that isn't one, or isn't decided yet, coming or going is for whoever keeps
# the catalogue, not for its readers.
FEED_KINDS = ("event", "entity_event_type")
COLUMNS = [
    "event_type",
    "kind",
    "certain",
    "integration",
    "domain",
    "constant",
    "module",
    "line",
    "evidence",
    "note",
    "upcoming",
    "going",
    "url",
]
# Each kind, as the page names it, whether it's shown before any filter is
# changed, and what it means.
KINDS = [
    ("event", "Standard", True, "An event type fired on Home Assistant's event bus."),
    (
        "entity_event_type",
        "Entity event",
        True,
        (
            "The `event_type` of an event entity's state, not an event on the bus of its own: "
            "an event entity fires `state_changed` on itself, with this as its `event_type` attribute."
        ),
    ),
    (
        "unknown",
        "Not yet decided",
        False,
        (
            "A constant named `EVENT_*` whose use the scan couldn't decide. Each wants a look at "
            "the code, and an entry in `overrides.toml`."
        ),
    ),
    ("data_key", "Data key", False, "A key in the data of an event, named `EVENT_*`."),
    (
        "not_event",
        "Not an event",
        False,
        "A constant named `EVENT_*` that isn't an event type: a timeout, schema or field name.",
    ),
]
HEADINGS = [
    "Event type",
    "Kind",
    "Integration",
    "Constant",
    "How it was found",
    "Source",
]


def _load() -> dict[str, Any]:
    return json.loads(CATALOGUE.read_text(encoding="utf-8"))


def _url(catalogue: dict[str, Any], entry: dict[str, Any]) -> str:
    """Where an entry's source is, from the catalogue's one link template -
    "" for an entry from overrides.toml, which has none."""
    if not entry.get("path"):
        return ""
    # An upcoming one is only on the dev branch, at the commit scanned
    template = catalogue["dev_source_url" if entry.get("upcoming") else "source_url"]
    return str(template).format(path=entry["path"], line=entry["line"])


def _csv(catalogue: dict[str, Any]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for entry in catalogue["events"]:
        writer.writerow({
            **entry,
            "evidence": "; ".join(entry.get("evidence", [])),
            "url": _url(catalogue, entry),
        })
    return out.getvalue()


def _dev_summary(catalogue: dict[str, Any]) -> str:
    """What the dev branch has that the release hasn't, and the other way."""
    changes = catalogue.get("dev_counts")
    if not changes:
        return ""
    return f" On the dev branch, for an upcoming release: {changes['upcoming']} upcoming, and {changes['going']} going."


def _code(text: Any) -> str:
    """Breakable only after a `_` or `.`, so a long event type or constant
    wraps between its words, not inside one."""
    if not text:
        return ""
    breakable = escape(str(text)).replace("_", "_<wbr>").replace(".", ".<wbr>")
    return f"<code>{breakable}</code>"


def _integration(entry: dict[str, Any], domains: frozenset[str]) -> str:
    """Its name, linked to its row in the domain catalogue if it has one."""
    name = escape(entry.get("integration") or "")
    domain = entry.get("domain")
    return f'<a href="../domains/#domain-{domain}">{name}</a>' if domain in domains else name


def _row(entry: dict[str, Any], names: dict[str, str], url: str, domains: frozenset[str] = frozenset()) -> str:
    found = escape(", ".join(entry.get("evidence", [])))
    if not entry["certain"]:
        found = f"<em>probably</em>: {found}" if found else ""
    if entry.get("note"):
        note = escape(entry["note"])
        found = f"{found}. {note}" if found else note
    source = f'<a href="{escape(url)}">{escape(entry["module"].removeprefix("homeassistant."))}</a>' if url else ""
    # Words, not just a colour, so the filter box finds them too
    tags = "".join(f' <span class="ec-tag ec-{tag}">{tag}</span>' for tag in ("upcoming", "going") if entry.get(tag))
    cells = [
        _code(entry.get("event_type")) + tags,
        names[entry["kind"]],
        _integration(entry, domains),
        _code(entry.get("constant")),
        found,
        source,
    ]
    change = next((tag for tag in ("upcoming", "going") if entry.get(tag)), "")
    return (
        f'<tr data-kind="{entry["kind"]}" data-certain="{str(entry["certain"]).lower()}"'
        f' data-change="{change}">' + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>"
    )


def _changes(dev_counts: dict[str, int] | None) -> str:
    """Upcoming or going on the dev branch, or either - only for a
    catalogue that has a dev branch scan. Radios, as no entry is both."""
    if not dev_counts:
        return ""
    choices = [
        ("", "Any", None),
        ("upcoming", "Upcoming", "upcoming"),
        ("going", "Going", "going"),
    ]
    radios = "".join(
        f'<label><input type="radio" name="ec-change" value="{value}"'
        f"{' checked' if not value else ''}> {name}" + (f" ({dev_counts.get(key, 0)})" if key else "") + "</label>"
        for value, name, key in choices
    )
    return f"<fieldset><legend>On the dev branch</legend>{radios}</fieldset>"


def _controls(counts: dict[str, int], dev_counts: dict[str, int] | None = None) -> str:
    """Hidden until the page's script shows them, so a reader without
    JavaScript sees the whole table and no controls that do nothing."""
    boxes = "".join(
        f'<label><input type="checkbox" data-kind="{kind}"{" checked" if shown else ""}> '
        f"{name} ({counts.get(kind, 0)})</label>"
        for kind, name, shown, _ in KINDS
    )
    return (
        '<div class="ec-controls" hidden>'
        '<input type="search" placeholder="Filter by event type, integration, constant…" '
        'aria-label="Filter the catalogue">'
        f"<fieldset><legend>Show</legend>{boxes}"
        '<label><input type="checkbox" data-certain> Certain only</label></fieldset>'
        f"{_changes(dev_counts)}"
        '<span class="ec-count" aria-live="polite"></span>'
        "</div>"
    )


def render(catalogue: dict[str, Any], domains: frozenset[str] = frozenset()) -> str:
    counts = catalogue["counts"]
    names = {kind: name for kind, name, _, _ in KINDS}
    heads = "".join(f'<th><button type="button">{h}</button></th>' for h in HEADINGS)
    rows = "".join(_row(entry, names, _url(catalogue, entry), domains) for entry in catalogue["events"])
    kinds = "\n".join(f"- **{name}**: {about}" for _, name, _, about in KINDS)
    return "\n\n".join([
        (
            # The catalogue is only rewritten when its entries change, not
            # for each release (dev/events/scan.py --keep-if-same)
            f"As of Home Assistant **{catalogue['home_assistant']}**, the latest release "
            "that changed it: "
            f"{counts['event']} events, {counts['entity_event_type']} event entity types, "
            f"and {counts['unknown']} constants not yet decided." + _dev_summary(catalogue)
        ),
        (
            f"Download: [CSV, for a spreadsheet]({DOWNLOADS}.csv) · [JSON]({DOWNLOADS}.json) · "
            f"Follow: [RSS feed]({FEED}) of events new, removed, upcoming, going and changed, "
            "each time the catalogue is updated"
        ),
        "## Kinds",
        kinds,
        "## Catalogue",
        (
            "Click a column's heading to sort by it. Constants that aren't events are hidden "
            "to begin with: tick them under *Show* to review them."
        ),
        # One block of HTML, which the page's script sorts and filters -
        # docs/assets/javascripts/event_catalogue.js
        (
            f'<div class="event-catalogue">{_controls(counts, catalogue.get("dev_counts"))}'
            f"<table><thead><tr>{heads}</tr></thead><tbody>{rows}</tbody></table></div>"
        ),
    ])


@dataclass(frozen=True)
class Version:
    """The catalogue as one commit to main left it."""

    commit: str
    date: datetime
    catalogue: dict[str, Any]


@dataclass(frozen=True)
class _Event:
    """One event type, as a feed reader sees it - however many constants
    the catalogue has it under."""

    event_type: str
    kind: str
    certain: bool
    integration: str
    constants: tuple[str, ...]
    upcoming: bool
    going: bool


def _git(*args: str) -> str:
    return subprocess.run(  # nosec B603 B607 - git, with fixed arguments
        ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout


def history(limit: int = FEED_ITEMS, file: Path | None = None) -> list[Version]:
    """A catalogue's versions on this branch, oldest first: the last `limit`
    changes, and the one before them to compare the first with. This
    catalogue's, unless given another's `file`.
    By first parent, so on main each is the merge that published it.
    Empty without git, or with only one version in a shallow clone."""
    path = (file or CATALOGUE).relative_to(ROOT).as_posix()
    try:
        log = _git("log", "--first-parent", f"-n{limit + 1}", "--format=%H %cI", "--", path)
        versions = []
        for line in reversed(log.splitlines()):
            commit, date = line.split()
            catalogue = json.loads(_git("show", f"{commit}:{path}"))
            versions.append(Version(commit, datetime.fromisoformat(date), catalogue))
    except OSError, subprocess.CalledProcessError, ValueError:
        return []
    return versions


def _events(catalogue: dict[str, Any]) -> dict[tuple[str, str], _Event]:
    """The catalogue's events, by event type and domain: an event type is
    only unique within an integration, and may be declared more than once
    there - two event entity types sharing a value."""
    groups: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for entry in catalogue["events"]:
        if entry["kind"] in FEED_KINDS and entry.get("event_type"):
            groups[entry["event_type"], entry.get("domain") or ""].append(entry)
    return {
        key: _Event(
            event_type=key[0],
            kind=group[0]["kind"],
            certain=any(e["certain"] for e in group),
            integration=group[0].get("integration") or key[1],
            constants=tuple(sorted({e["constant"] for e in group if e.get("constant")})),
            upcoming=all(e.get("upcoming") for e in group),
            going=all(e.get("going") for e in group),
        )
        for key, group in groups.items()
    }


# Each section of a feed item: its key, and its heading
SECTIONS = [
    ("new", "New"),
    ("removed", "Removed"),
    ("upcoming", "Upcoming, on the dev branch"),
    ("going", "Going, on the dev branch"),
    ("withdrawn", "No longer upcoming"),
    ("changed", "Changed"),
]


def changes(before: dict[str, Any], after: dict[str, Any]) -> dict[str, list[tuple[_Event, str]]]:
    """What a reader is told changed between two versions of the catalogue,
    by section: each event, with what changed about it ("" but for
    "changed"). A release's events and the dev branch's upcoming ones are
    told apart: an upcoming event is new when a release first has it."""
    old, new = _events(before), _events(after)
    found: dict[str, list[tuple[_Event, str]]] = {key: [] for key, _ in SECTIONS}
    for key in sorted(old.keys() | new.keys()):
        was, now = old.get(key), new.get(key)
        if now is None:
            if was is not None:
                found["withdrawn" if was.upcoming else "removed"].append((was, ""))
        elif now.upcoming:
            if was is None:
                found["upcoming"].append((now, ""))
        elif was is None or was.upcoming:
            found["new"].append((now, ""))
        else:
            if now.going and not was.going:
                found["going"].append((now, ""))
            if detail := _differences(was, now):
                found["changed"].append((now, detail))
    return found


_KIND_NAMES = {kind: name.lower() for kind, name, _, _ in KINDS}


def _differences(was: _Event, now: _Event) -> str:
    said = []
    if was.kind != now.kind:
        said.append(f"{_KIND_NAMES[was.kind]} → {_KIND_NAMES[now.kind]}")
    if was.certain != now.certain:
        said.append("now certain" if now.certain else "now only probable")
    if was.constants != now.constants:
        said.append(f"constant {', '.join(was.constants) or 'none'} → {', '.join(now.constants) or 'none'}")
    return "; ".join(said)


def _title(before: dict[str, Any], after: dict[str, Any], found: dict[str, list]) -> str:
    counts = ", ".join(f"{len(found[key])} {name.split(',')[0].lower()}" for key, name in SECTIONS if found[key])
    # What moved on: a release, or the dev branch at the next weekly scan -
    # or neither, when the catalogue itself was corrected
    release = after["home_assistant"]
    if release != before["home_assistant"]:
        what = f"Home Assistant {release}"
    elif after.get("dev") != before.get("dev"):
        what = "Home Assistant dev branch"
    else:
        what = f"Corrections, at Home Assistant {release}"
    return f"{what}: {counts}"


def _description(found: dict[str, list[tuple[_Event, str]]]) -> str:
    parts = []
    for key, heading in SECTIONS:
        if not found[key]:
            continue
        items = "".join(
            f"<li><code>{escape(event.event_type)}</code> - {escape(event.integration)}"
            + (f" ({escape(', '.join(event.constants))})" if event.constants else "")
            + ("" if event.certain else ", <em>probably</em>")
            + (f": {escape(detail)}" if detail else "")
            + "</li>"
            for event, detail in found[key]
        )
        parts.append(f"<h3>{escape(heading)}</h3><ul>{items}</ul>")
    return "".join(parts)


_ATOM = "http://www.w3.org/2005/Atom"


def feed(versions: list[Version], site_url: str) -> str:
    """The event catalogue's feed: an item for each version that changed what
    a reader is told about."""
    items = []
    for before, after in itertools.pairwise(versions):
        found = changes(before.catalogue, after.catalogue)
        if any(found.values()):
            items.append((after, _title(before.catalogue, after.catalogue, found), _description(found)))
    return rss(
        items,
        title="Home Assistant Event Catalogue",
        description=(
            "Event types Home Assistant core fires, as they're added, removed and "
            "changed in its releases and on its dev branch."
        ),
        page=urljoin(site_url, "events/"),
        guid="event-catalogue",
    )


def rss(items: list[tuple[Version, str, str]], *, title: str, description: str, page: str, guid: str) -> str:
    """An RSS 2.0 feed of `items`, each a version with its title and
    description, given oldest first and written newest first. Dated by
    commit, not when built, so building the site again doesn't change it."""
    ET.register_namespace("atom", _ATOM)
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    for tag, text in (("title", title), ("link", page), ("description", description), ("language", "en")):
        ET.SubElement(channel, tag).text = text
    ET.SubElement(
        channel,
        f"{{{_ATOM}}}link",
        href=urljoin(page, FEED),
        rel="self",
        type="application/rss+xml",
    )
    if items:
        ET.SubElement(channel, "lastBuildDate").text = format_datetime(items[-1][0].date)
    for version, heading, body in reversed(items):
        item = ET.SubElement(channel, "item")
        ET.SubElement(item, "title").text = heading
        ET.SubElement(item, "link").text = page
        ET.SubElement(item, "description").text = body
        ET.SubElement(item, "pubDate").text = format_datetime(version.date)
        ET.SubElement(item, "guid", isPermaLink="false").text = f"{guid}-{version.commit}"
    ET.indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def on_files(files, config):
    # Here rather than at the top, so the tests can import this module
    # without the docs' own dependencies installed
    from properdocs.structure.files import File

    catalogue = _load()
    for name, content in (
        (f"events/{DOWNLOADS}.csv", _csv(catalogue)),
        (
            f"events/{DOWNLOADS}.json",
            json.dumps(catalogue, indent=1, ensure_ascii=False),
        ),
        (f"events/{FEED}", feed(history(), config.site_url or "/")),
    ):
        files.append(File.generated(config, name, content=content))
    return files


def on_page_markdown(markdown, page, config, files):
    if MARKER not in markdown:
        return markdown
    # For the <link rel="alternate"> in overrides/main.html, so a browser or
    # feed reader finds the feed from the page
    page.meta["feed_url"] = urljoin(config.site_url or "/", f"events/{FEED}")
    page.meta["feed_title"] = "Home Assistant Event Catalogue"
    domains = json.loads(DOMAINS.read_text(encoding="utf-8"))["domains"]
    return markdown.replace(MARKER, render(_load(), frozenset(e["domain"] for e in domains)))


def on_nav(nav, config, files):
    """Name the catalogue's tab after the page, not after its folder - which
    would make it "Events" - keeping its URL, /events/, as it is."""
    for item in nav.items:
        if item.is_section and any(
            getattr(child, "file", None) and child.file.src_uri == "events/index.md" for child in item.children
        ):
            item.title = "Event Catalogue"
    return nav
