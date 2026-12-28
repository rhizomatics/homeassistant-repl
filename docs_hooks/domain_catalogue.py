"""The domain catalogue page, its table and its CSV and JSON downloads, all
from dev/domains/domains.json, which dev/domains/scan.py writes - and its RSS
feed of what changed. Made as the event catalogue's are, and sharing its
history, feed and page script - see docs_hooks/event_catalogue.py.

llms-full.txt has no table, only where to find the JSON - see
docs_hooks/llmstxt_preprocess.py.
"""

from __future__ import annotations

import csv
import io
import itertools
import json
import sys
from html import escape
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

ROOT = Path(__file__).parent.parent
# The docs build loads each hook by its path, with only docs_hooks/ to import from
sys.path.insert(0, str(ROOT))

from docs_hooks import event_catalogue as shared

MARKER = "<!-- domain-catalogue -->"
CATALOGUE = ROOT / "dev" / "domains" / "domains.json"
FEED = shared.FEED
FEED_TITLE = "Home Assistant Domain Catalogue"
COLUMNS = [
    "domain",
    "name",
    "type",
    "roles",
    "platforms",
    "actions",
    "events",
    "config_version",
    "supported_by",
    "iot_standards",
    "note",
    "upcoming",
    "going",
    "url",
]
# Each integration type, as the page names it, and what it means
TYPES = [
    ("device", "Device", "A single device for each config entry."),
    ("hub", "Hub", "A gateway to several devices or services."),
    ("service", "Service", "A single service for each config entry."),
    ("helper", "Helper", "An entity that helps with automations, such as a group or a timer."),
    ("entity", "Entity", "A kind of entity, such as `light`, that other integrations provide."),
    ("system", "System", "Part of Home Assistant itself."),
    ("hardware", "Hardware", "The hardware Home Assistant runs on, or is plugged into it."),
    ("virtual", "Virtual", "No code of its own, only a pointer to the integration that supports the product."),
    ("not_set", "Not set", "Its manifest doesn't say. Home Assistant treats it as a hub."),
]
HEADINGS = [
    "Domain",
    "Integration",
    "Type",
    "Also the domain of",
    "Provides entities for",
    "Events",
    "Config entry version",
]


def _load() -> dict[str, Any]:
    return json.loads(CATALOGUE.read_text(encoding="utf-8"))


def _url(catalogue: dict[str, Any], entry: dict[str, Any]) -> str:
    # An upcoming one is only on the dev branch, at the commit scanned
    template = catalogue["dev_source_url" if entry.get("upcoming") else "source_url"]
    return str(template).format(path=entry["path"])


def _csv(catalogue: dict[str, Any]) -> str:
    out = io.StringIO()
    writer = csv.DictWriter(out, COLUMNS, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for entry in catalogue["domains"]:
        lists = {key: "; ".join(value) for key, value in entry.items() if isinstance(value, list)}
        writer.writerow({**entry, **lists, "url": _url(catalogue, entry)})
    return out.getvalue()


def _name(entry: dict[str, Any], domains: frozenset[str]) -> str:
    name = escape(entry["name"])
    # Its documentation is published with the release
    if not entry.get("upcoming"):
        name = f'<a href="https://www.home-assistant.io/integrations/{entry["domain"]}">{name}</a>'
    if target := entry.get("supported_by"):
        by = shared._code(target)
        name += " - supported by " + (f'<a href="#domain-{target}">{by}</a>' if target in domains else by)
    elif standards := entry.get("iot_standards"):
        name += f" - uses {escape(', '.join(standards))}"
    if entry.get("note"):
        name += f". {escape(entry['note'])}"
    return name


def _roles(entry: dict[str, Any]) -> str:
    said = []
    if "entity" in entry.get("roles", []):
        said.append("entities")
    if actions := entry.get("actions"):
        names = escape(", ".join(f"{entry['domain']}.{action}" for action in actions))
        said.append(f'<span title="{names}">{len(actions)} action{"s" if len(actions) > 1 else ""}</span>')
    return ", ".join(said)


def _row(entry: dict[str, Any], names: dict[str, str], url: str, domains: frozenset[str]) -> str:
    change = next((tag for tag in ("upcoming", "going") if entry.get(tag)), "")
    tag = f' <span class="ec-tag ec-{change}">{change}</span>' if change else ""
    cells = [
        f'<a href="{escape(url)}">{shared._code(entry["domain"])}</a>{tag}',
        _name(entry, domains),
        names[entry["type"]],
        _roles(entry),
        ", ".join(entry.get("platforms", [])),
        ", ".join(shared._code(event) for event in entry.get("events", [])),
        entry.get("config_version", ""),
    ]
    return (
        f'<tr id="domain-{entry["domain"]}" data-kind="{entry["type"]}" data-change="{change}">'
        + "".join(f"<td>{cell}</td>" for cell in cells)
        + "</tr>"
    )


def _controls(types: dict[str, int], dev_counts: dict[str, int] | None) -> str:
    """Hidden until the page's script shows them, as the event catalogue's are."""
    boxes = "".join(
        f'<label><input type="checkbox" data-kind="{key}" checked> {name} ({types.get(key, 0)})</label>'
        for key, name, _ in TYPES
    )
    return (
        '<div class="ec-controls" hidden>'
        '<input type="search" placeholder="Filter by domain, integration, entity, event…" '
        'aria-label="Filter the catalogue">'
        f"<fieldset><legend>Type</legend>{boxes}</fieldset>"
        f"{shared._changes(dev_counts)}"
        '<span class="ec-count" aria-live="polite"></span>'
        "</div>"
    )


def render(catalogue: dict[str, Any]) -> str:
    counts = catalogue["counts"]
    names = {key: name for key, name, _ in TYPES}
    domains = frozenset(e["domain"] for e in catalogue["domains"])
    heads = "".join(f'<th><button type="button">{h}</button></th>' for h in HEADINGS)
    rows = "".join(_row(e, names, _url(catalogue, e), domains) for e in catalogue["domains"])
    types = "\n".join(f"- **{name}**: {about}" for _, name, about in TYPES)
    return "\n\n".join([
        (
            f"As of Home Assistant **{catalogue['home_assistant']}**, the latest release that changed it: "
            f"{counts['domains']} domains, {counts['entity']} of them with entities of their own, "
            f"and {counts['action']} with actions." + shared._dev_summary(catalogue)
        ),
        (
            "Download: [CSV, for a spreadsheet](domains.csv) · [JSON](domains.json) · "
            f"Follow: [RSS feed]({FEED}) of domains new, removed, upcoming, going and changed, "
            "each time the catalogue is updated"
        ),
        "## Types",
        types,
        "## Catalogue",
        "Click a column's heading to sort by it. Each domain links to its source, and each integration to its documentation.",
        (
            f'<div class="event-catalogue domain-catalogue">{_controls(counts["types"], catalogue.get("dev_counts"))}'
            f"<table><thead><tr>{heads}</tr></thead><tbody>{rows}</tbody></table></div>"
        ),
    ])


def _differences(was: dict[str, Any], now: dict[str, Any]) -> str:
    """What a reader is told changed about a domain: what it's called, what
    it is, and when its saved config entries have to be migrated. Its
    platforms, actions and events change too often to be news."""
    names = {key: name.lower() for key, name, _ in TYPES}

    def major(entry: dict[str, Any]) -> str:
        return entry.get("config_version", "none").partition(".")[0]

    said = [
        f"{what} {a} → {b}"
        for what, a, b in (
            ("name", was["name"], now["name"]),
            ("type", names[was["type"]], names[now["type"]]),
            ("config entry version", major(was), major(now)),
        )
        if a != b
    ]
    for role, about in (("entity", "entities of its own"), ("action", "actions")):
        had, has = role in was.get("roles", []), role in now.get("roles", [])
        if had != has:
            said.append(f"{'now has' if has else 'no longer has'} {about}")
    return "; ".join(said)


def changes(before: dict[str, Any], after: dict[str, Any]) -> dict[str, list[tuple[dict[str, Any], str]]]:
    """What a reader is told changed between two versions of the catalogue,
    by the event catalogue's sections: each domain, with what changed about
    it ("" but for "changed")."""
    old, new = ({e["domain"]: e for e in catalogue["domains"]} for catalogue in (before, after))
    found: dict[str, list[tuple[dict[str, Any], str]]] = {key: [] for key, _ in shared.SECTIONS}
    for domain in sorted(old.keys() | new.keys()):
        was, now = old.get(domain), new.get(domain)
        if now is None:
            if was is not None:
                found["withdrawn" if was.get("upcoming") else "removed"].append((was, ""))
        elif now.get("upcoming"):
            if was is None:
                found["upcoming"].append((now, ""))
        elif was is None or was.get("upcoming"):
            found["new"].append((now, ""))
        else:
            if now.get("going") and not was.get("going"):
                found["going"].append((now, ""))
            if detail := _differences(was, now):
                found["changed"].append((now, detail))
    return found


def _description(found: dict[str, list[tuple[dict[str, Any], str]]]) -> str:
    return "".join(
        f"<h3>{escape(heading)}</h3><ul>"
        + "".join(
            f"<li><code>{escape(entry['domain'])}</code> - {escape(entry['name'])}"
            + (f": {escape(detail)}" if detail else "")
            + "</li>"
            for entry, detail in found[key]
        )
        + "</ul>"
        for key, heading in shared.SECTIONS
        if found[key]
    )


def feed(versions: list[shared.Version], site_url: str) -> str:
    items = []
    for before, after in itertools.pairwise(versions):
        found = changes(before.catalogue, after.catalogue)
        if any(found.values()):
            items.append((after, shared._title(before.catalogue, after.catalogue, found), _description(found)))
    return shared.rss(
        items,
        title=FEED_TITLE,
        description=(
            "The domains of Home Assistant core's integrations, as they're added, removed and "
            "changed in its releases and on its dev branch."
        ),
        page=urljoin(site_url, "domains/"),
        guid="domain-catalogue",
    )


def on_files(files, config):
    # Here rather than at the top, as in the event catalogue's
    from properdocs.structure.files import File

    catalogue = _load()
    for name, content in (
        ("domains/domains.csv", _csv(catalogue)),
        ("domains/domains.json", CATALOGUE.read_text(encoding="utf-8")),
        (f"domains/{FEED}", feed(shared.history(file=CATALOGUE), config.site_url or "/")),
    ):
        files.append(File.generated(config, name, content=content))
    return files


def on_page_markdown(markdown, page, config, files):
    if MARKER not in markdown:
        return markdown
    page.meta["feed_url"] = urljoin(config.site_url or "/", f"domains/{FEED}")
    page.meta["feed_title"] = FEED_TITLE
    return markdown.replace(MARKER, render(_load()))


def on_nav(nav, config, files):
    """Name the catalogue's tab after the page, as the event catalogue's is."""
    for item in nav.items:
        if item.is_section and any(
            getattr(child, "file", None) and child.file.src_uri == "domains/index.md" for child in item.children
        ):
            item.title = "Domain Catalogue"
    return nav
