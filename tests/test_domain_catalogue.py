"""Tests for the domain catalogue: dev/domains/scan.py against a small made-up
Home Assistant source tree, dev/catalogues.py, which builds it with the event
catalogue, and its page and feed in docs_hooks/domain_catalogue.py."""

from __future__ import annotations

import csv
import io
import json
import shutil
import textwrap
import xml.etree.ElementTree as ET
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from dev import catalogues
from dev.domains import scan
from dev.events.scan import Scan
from docs_hooks import domain_catalogue as dc

SOURCE = {
    "config_entries.py": """
        class ConfigFlow:
            VERSION = 1
            MINOR_VERSION = 1
    """,
    "generated/entity_platforms.py": """
        class EntityPlatforms(StrEnum):
            LIGHT = "light"
            SENSOR = "sensor"
    """,
    "components/__init__.py": "",
    "components/light/manifest.json": '{"domain": "light", "name": "Light", "integration_type": "entity"}',
    "components/light/__init__.py": "",
    "components/light/services.yaml": """
        # turn_off: not an action, only a comment
        turn_on:
          fields:
            brightness:
        .shared: &shared
    """,
    "components/person/manifest.json": '{"domain": "person", "name": "Person", "integration_type": "system"}',
    "components/person/const.py": 'DOMAIN = "person"',
    "components/person/__init__.py": """
        from homeassistant.helpers.entity_component import EntityComponent
        from .const import DOMAIN

        def setup(hass):
            EntityComponent[Person](LOGGER, DOMAIN, hass)
    """,
    "components/widget/manifest.json": '{"domain": "widget", "name": "Widget", "config_flow": true}',
    "components/widget/__init__.py": """
        def turned(hass):
            hass.bus.async_fire("widget_turned", {})
    """,
    "components/widget/services.yaml": "",
    "components/widget/light.py": "",
    "components/widget/sensor/__init__.py": "",
    "components/widget/const.py": """
        DOMAIN = "widget"
        CONFIG_VERSION = 3
    """,
    "components/widget/config_flow.py": """
        from homeassistant.config_entries import ConfigFlow
        from .const import CONFIG_VERSION, DOMAIN

        class Base(ConfigFlow):
            MINOR_VERSION = 2

        class WidgetFlow(Base, domain=DOMAIN):
            VERSION = CONFIG_VERSION
    """,
    "components/found/manifest.json": '{"domain": "found", "name": "Found", "config_flow": true}',
    "components/found/config_flow.py": "register_discovery_flow('found', 'Found', None)",
    "components/brand/manifest.json": (
        '{"domain": "brand", "name": "Brand", "integration_type": "virtual", "supported_by": "widget"}'
    ),
}


@pytest.fixture
def source(tmp_path: Path) -> Path:
    root = tmp_path / "homeassistant"
    for name, text in SOURCE.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text), encoding="utf-8")
    return root


@pytest.fixture
def dev(source: Path, tmp_path: Path) -> Path:
    """The dev branch: one integration more, and one gone."""
    root = tmp_path / "dev" / "homeassistant"
    shutil.copytree(source, root)
    shutil.rmtree(root / "components" / "found")
    gadget = root / "components" / "gadget"
    gadget.mkdir()
    (gadget / "manifest.json").write_text('{"domain": "gadget", "name": "Gadget", "integration_type": "hub"}')
    (gadget / "__init__.py").write_text("def go(hass):\n    hass.bus.async_fire('gadget_went', {})\n")
    return root


def _scan(source: Path, overrides: dict[str, Any] | None = None, **kwargs: Any) -> dict[str, dict[str, Any]]:
    result = scan.catalogue(Scan(source), "2026.12.0", overrides or {}, kwargs.pop("events", []), **kwargs)
    return {e["domain"]: e for e in result["domains"]}


def test_what_each_domain_is_for(source: Path):
    found = _scan(source)

    assert list(found) == ["brand", "found", "light", "person", "widget"]
    # listed by core as an entity platform, and with an action
    assert found["light"]["roles"] == ["entity", "action"]
    assert found["light"]["actions"] == ["turn_on"]
    # entities of its own, from its EntityComponent
    assert found["person"]["roles"] == ["entity"]
    # provides entities for others, from a module and a package, and an
    # empty services.yaml is no actions
    assert found["widget"]["platforms"] == ["light", "sensor"]
    assert "roles" not in found["widget"]
    assert found["widget"]["type"] == "not_set"
    assert found["brand"]["supported_by"] == "widget"


def test_config_entry_version_is_found_through_constants_and_base_classes(source: Path):
    found = _scan(source)

    assert found["widget"]["config_version"] == "3.2"
    # a flow made by a helper has no class of its own
    assert found["found"]["config_version"] == "1.1"
    assert "config_version" not in found["person"]


def test_the_dev_branch_gives_upcoming_and_going_domains(source: Path, dev: Path):
    result = scan.catalogue(Scan(source), "2026.12.0", {}, [], Scan(dev), "a" * 40)
    found = {e["domain"]: e for e in result["domains"]}

    assert found["gadget"]["upcoming"] is True
    assert found["found"]["going"] is True
    assert result["dev_counts"] == {"upcoming": 1, "going": 1}
    # an upcoming domain isn't counted among the release's
    assert result["counts"]["domains"] == 5
    assert "hub" not in result["counts"]["types"]
    assert dc._url(result, found["gadget"]) == (
        f"https://github.com/home-assistant/core/tree/{'a' * 40}/homeassistant/components/gadget"
    )
    assert dc._url(result, found["light"]).endswith("/tree/2026.12.0/homeassistant/components/light")


def test_overrides_add_a_role_and_report_a_stale_one(source: Path, capsys):
    found = _scan(
        source,
        {"fix": [{"domain": "widget", "roles": ["entity"], "note": "By hand"}, {"domain": "gone"}]},
    )

    assert (found["widget"]["roles"], found["widget"]["note"]) == (["entity"], "By hand")
    assert "nothing matches gone" in capsys.readouterr().err


def test_both_catalogues_are_built_from_one_scan(source: Path, dev: Path, tmp_path: Path, capsys, monkeypatch):
    out = tmp_path / "out"
    scanned: list[Path] = []
    original = Scan.__init__

    def counted(self: Scan, path: Path) -> None:
        scanned.append(path)
        original(self, path)

    monkeypatch.setattr(Scan, "__init__", counted)
    args = [str(source), "--dev", str(dev), "--out", str(out)]

    assert catalogues.main([*args, "--version", "2026.12.0", "--dev-ref", "a" * 40]) == 0

    assert scanned == [source, dev]
    events, domains = out / "events" / "events.json", out / "domains" / "domains.json"
    written = events.read_text(encoding="utf-8"), domains.read_text(encoding="utf-8")
    catalogue = json.loads(written[1])
    found = {e["domain"]: e for e in catalogue["domains"]}
    assert (catalogue["dev"], json.loads(written[0])["dev"]) == ("a" * 40, "a" * 40)
    assert found["widget"]["events"] == ["widget_turned"]
    assert found["gadget"]["events"] == ["gadget_went"]
    # a line each, for a readable diff
    assert sum(line.startswith('  {"domain"') for line in written[1].splitlines()) == len(found)
    capsys.readouterr()

    # Only the release and dev commit moved: both left as they were
    again = [*args, "--version", "2026.12.1", "--dev-ref", "b" * 40, "--keep-if-same"]
    assert catalogues.main(again) == 0
    assert (events.read_text(encoding="utf-8"), domains.read_text(encoding="utf-8")) == written
    assert capsys.readouterr().out == "events unchanged; domains unchanged\n"

    # A change to one leaves the other alone
    (source / "components" / "person" / "sensor.py").write_text("")
    assert catalogues.main(again) == 0
    assert events.read_text(encoding="utf-8") == written[0]
    assert json.loads(domains.read_text(encoding="utf-8"))["home_assistant"] == "2026.12.1"


def test_page_and_csv(source: Path, dev: Path):
    result = scan.catalogue(Scan(source), "2026.12.0", {}, [], Scan(dev), "a" * 40)
    page = dc.render(result)

    assert "5 domains, 2 of them with entities of their own, and 1 with actions" in page
    assert "1 upcoming, and 1 going" in page
    assert '<tr id="domain-gadget" data-kind="hub" data-change="upcoming">' in page
    # a released one links to its documentation, an upcoming one has none yet
    assert "https://www.home-assistant.io/integrations/widget" in page
    assert "https://www.home-assistant.io/integrations/gadget" not in page
    assert 'supported by <a href="#domain-widget">' in page
    rows = {row["domain"]: row for row in csv.DictReader(io.StringIO(dc._csv(result)))}
    assert rows["widget"]["platforms"] == "light; sensor"
    assert rows["light"]["url"].endswith("/components/light")


def test_every_type_core_uses_has_a_name():
    assert dc._load()["counts"]["types"].keys() <= {key for key, _, _ in dc.TYPES}


def _entry(domain: str, **fields: Any) -> dict[str, Any]:
    return {"domain": domain, "name": domain.title(), "type": "hub", "path": f"components/{domain}", **fields}


def _catalogue(*entries: dict[str, Any], release: str = "2026.12.0", dev: str = "a") -> dict[str, Any]:
    return {"home_assistant": release, "dev": dev, "domains": list(entries)}


def test_changes_a_reader_is_told_about():
    before = _catalogue(
        _entry("soon", upcoming=True),
        _entry("dropped", upcoming=True),
        _entry("old"),
        _entry("leaving"),
        _entry("same", platforms=["light"], config_version="1.1"),
        _entry("moved", config_version="1.4"),
    )
    after = _catalogue(
        _entry("soon"),
        _entry("next", upcoming=True),
        _entry("leaving", going=True),
        # neither a platform nor a minor version is news
        _entry("same", platforms=["light", "sensor"], config_version="1.2"),
        _entry("moved", config_version="2.1", type="device", roles=["action"]),
    )

    found = dc.changes(before, after)

    assert {key: [(e["domain"], detail) for e, detail in items] for key, items in found.items() if items} == {
        "new": [("soon", "")],
        "removed": [("old", "")],
        "upcoming": [("next", "")],
        "going": [("leaving", "")],
        "withdrawn": [("dropped", "")],
        "changed": [("moved", "type hub → device; config entry version 1 → 2; now has actions")],
    }


def test_feed_has_its_own_page_and_ids():
    versions = [
        dc.shared.Version(f"{n:040x}", datetime(2026, 12, n, tzinfo=UTC), catalogue)
        for n, catalogue in (
            (1, _catalogue(_entry("a"))),
            (2, _catalogue(_entry("a"), _entry("b", upcoming=True), dev="b")),
            (3, _catalogue(_entry("a"), _entry("b"), release="2027.1.0", dev="b")),
        )
    ]

    channel = ET.fromstring(dc.feed(versions, "https://example.org/")).find("channel")

    assert channel is not None
    assert channel.findtext("link") == "https://example.org/domains/"
    items = channel.findall("item")
    assert [i.findtext("title") for i in items] == [
        "Home Assistant 2027.1.0: 1 new",
        "Home Assistant dev branch: 1 upcoming",
    ]
    assert items[0].findtext("guid") == f"domain-catalogue-{3:040x}"
    assert "<li><code>b</code> - B</li>" in (items[0].findtext("description") or "")
