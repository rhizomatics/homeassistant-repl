"""Tests for the event catalogue's RSS feed, built in docs_hooks/event_catalogue.py
from the catalogue's versions in git."""

from __future__ import annotations

import json
import subprocess
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from docs_hooks import event_catalogue as ec

SITE = "https://example.org/"


def _entry(event_type: str | None, **fields: Any) -> dict[str, Any]:
    return {
        "event_type": event_type,
        "kind": "event",
        "certain": True,
        "evidence": ["fired"],
        "domain": "widget",
        "integration": "Widget",
        "module": "homeassistant.components.widget.const",
        "line": 1,
        "constant": f"EVENT_{(event_type or 'x').upper()}",
        "path": "homeassistant/components/widget/const.py",
        **fields,
    }


def _catalogue(
    *entries: dict[str, Any], release: str = "2026.11.0", dev: str = "a"
) -> dict:
    return {"home_assistant": release, "dev": dev, "events": list(entries)}


def _said(found: dict[str, list]) -> dict[str, list[str]]:
    return {
        key: [e.event_type + (f": {detail}" if detail else "") for e, detail in items]
        for key, items in found.items()
        if items
    }


def test_new_removed_and_moved_line_by_line():
    before = _catalogue(_entry("widget_turned"), _entry("widget_gone"))
    after = _catalogue(_entry("widget_turned", line=99), _entry("widget_added"))

    assert _said(ec.changes(before, after)) == {
        "new": ["widget_added"],
        "removed": ["widget_gone"],
    }


def test_the_dev_branch_upcoming_and_going_and_an_upcoming_one_released():
    before = _catalogue(
        _entry("widget_turned"),
        _entry("widget_soon", upcoming=True),
        _entry("widget_dropped", upcoming=True),
    )
    after = _catalogue(
        _entry("widget_turned", going=True),
        _entry("widget_soon"),  # in the release now
        _entry("widget_next", upcoming=True),
    )

    assert _said(ec.changes(before, after)) == {
        "new": ["widget_soon"],
        "upcoming": ["widget_next"],
        "going": ["widget_turned"],
        "withdrawn": ["widget_dropped"],
    }


def test_changed_kind_certainty_and_constant():
    before = _catalogue(
        _entry("pressed", kind="entity_event_type"),
        _entry("widget_maybe", certain=False),
        _entry("widget_renamed"),
    )
    after = _catalogue(
        _entry("pressed"),
        _entry("widget_maybe"),
        _entry("widget_renamed", constant="EVENT_NEW_NAME"),
    )

    assert _said(ec.changes(before, after)) == {
        "changed": [
            "pressed: entity event → standard",
            "widget_maybe: now certain",
            "widget_renamed: constant EVENT_WIDGET_RENAMED → EVENT_NEW_NAME",
        ]
    }


def test_constants_that_are_not_events_are_left_out():
    before = _catalogue(_entry("widget_maybe", kind="unknown"))
    after = _catalogue(
        _entry("widget_maybe"),  # decided: an event, so new to a reader
        _entry("angle", kind="data_key"),
        _entry(None, kind="not_event", constant="EVENT_TIMEOUT"),
    )

    assert _said(ec.changes(before, after)) == {"new": ["widget_maybe"]}


def test_one_event_type_under_two_constants_is_one_event():
    one = _entry("detected", kind="entity_event_type", constant="EVENT_A")
    two = _entry("detected", kind="entity_event_type", constant="EVENT_B")
    elsewhere = _entry("detected", kind="entity_event_type", domain="other")

    found = ec.changes(_catalogue(one), _catalogue(one, two, elsewhere))

    assert _said(found) == {
        "new": ["detected"],
        "changed": ["detected: constant EVENT_A → EVENT_A, EVENT_B"],
    }
    assert found["new"][0][0].integration == "Widget"


def _version(n: int, catalogue: dict[str, Any]) -> ec.Version:
    return ec.Version(f"{n:040x}", datetime(2026, 11, n, 5, 17, tzinfo=UTC), catalogue)


def test_feed_has_an_item_per_version_that_changed_newest_first():
    base = _entry("widget_turned")
    versions = [
        _version(1, _catalogue(base)),
        _version(2, _catalogue(base, _entry("widget_added"), release="2026.11.1")),
        # only moved a line: nothing to tell
        _version(
            3,
            _catalogue(
                _entry("widget_turned", line=5),
                _entry("widget_added"),
                release="2026.11.1",
            ),
        ),
        _version(
            4,
            _catalogue(
                base,
                _entry("widget_added"),
                _entry("widget_<soon>", upcoming=True),
                release="2026.11.1",
                dev="b",
            ),
        ),
        _version(5, _catalogue(base, release="2026.11.1", dev="b")),
    ]

    rss = ET.fromstring(ec.feed(versions, SITE))
    channel = rss.find("channel")
    assert channel is not None
    items = channel.findall("item")

    assert [i.findtext("title") for i in items] == [
        "Corrections, at Home Assistant 2026.11.1: 1 removed, 1 no longer upcoming",
        "Home Assistant dev branch: 1 upcoming",
        "Home Assistant 2026.11.1: 1 new",
    ]
    assert [i.findtext("guid") for i in items] == [
        f"event-catalogue-{n:040x}" for n in (5, 4, 2)
    ]
    assert items[0].findtext("pubDate") == "Thu, 05 Nov 2026 05:17:00 +0000"
    assert channel.findtext("lastBuildDate") == items[0].findtext("pubDate")
    assert channel.findtext("link") == "https://example.org/events/"
    # The description is HTML, carried as text: escaped once in the XML, and
    # the event type escaped within the HTML
    assert (
        "<li><code>widget_&lt;soon&gt;</code> - Widget (EVENT_WIDGET_&lt;SOON&gt;)</li>"
        in (items[1].findtext("description") or "")
    )
    self_link = channel.find("{http://www.w3.org/2005/Atom}link")
    assert (
        self_link is not None
        and self_link.get("href") == "https://example.org/events/rss.xml"
    )


def test_feed_with_no_history_has_no_items():
    rss = ET.fromstring(ec.feed([], SITE))
    assert rss.findall("channel/item") == []
    assert rss.find("channel/lastBuildDate") is None


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.org", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path, monkeypatch):
    catalogue = tmp_path / "dev" / "events" / "events.json"
    catalogue.parent.mkdir(parents=True)
    monkeypatch.setattr(ec, "ROOT", tmp_path)
    monkeypatch.setattr(ec, "CATALOGUE", catalogue)
    _git(tmp_path, "init", "-q", "-b", "main")

    def commit(release: str) -> None:
        catalogue.write_text(json.dumps(_catalogue(release=release)))
        _git(tmp_path, "add", ".")
        _git(tmp_path, "commit", "-q", "-m", release)

    return tmp_path, commit


def test_history_reads_each_version_oldest_first(repo):
    root, commit = repo
    for release in ("2026.11.0", "2026.11.1", "2026.11.2"):
        commit(release)
    (root / "other.txt").write_text("not the catalogue")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "other")

    versions = ec.history(limit=1)

    # The last change, and the one before to compare it with
    assert [v.catalogue["home_assistant"] for v in versions] == [
        "2026.11.1",
        "2026.11.2",
    ]
    assert all(len(v.commit) == 40 and v.date.tzinfo for v in versions)


def test_history_follows_main_not_the_branches_merged_into_it(repo):
    root, commit = repo
    commit("2026.11.0")
    _git(root, "switch", "-q", "-c", "update")
    commit("2026.11.1")
    commit("2026.11.2")
    _git(root, "switch", "-q", "main")
    _git(root, "merge", "-q", "--no-ff", "-m", "merge", "update")

    assert [v.catalogue["home_assistant"] for v in ec.history()] == [
        "2026.11.0",
        "2026.11.2",
    ]


def test_history_without_git_is_empty(tmp_path, monkeypatch):
    monkeypatch.setattr(ec, "ROOT", tmp_path)
    monkeypatch.setattr(ec, "CATALOGUE", tmp_path / "events.json")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))

    assert ec.history() == []
