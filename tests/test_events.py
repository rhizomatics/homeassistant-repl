"""Tests for finding events: against a small made-up catalogue, that the one in
the package is the one in dev/events, and by command."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

import pytest

from dev import catalogues
from homeassistant_repl import events
from homeassistant_repl.cli import main
from homeassistant_repl.client import HaReplError
from homeassistant_repl.events import as_text, find_events

CATALOGUE: dict[str, Any] = {
    "home_assistant": "2026.12.3",
    "source_url": "https://example.com/{path}#L{line}",
    "dev_source_url": "https://example.com/dev/{path}#L{line}",
    "events": [
        {
            "event_type": "state_changed",
            "kind": "event",
            "certain": True,
            "integration": "Home Assistant core",
            "module": "homeassistant.const",
            "constant": "EVENT_STATE_CHANGED",
            "path": "const.py",
            "line": 9,
        },
        {"event_type": "timer.finished", "kind": "event", "certain": False, "domain": "timer", "module": "", "line": 0},
        {
            "event_type": "timer.new",
            "kind": "event",
            "certain": True,
            "domain": "timer",
            "module": "timer",
            "path": "timer.py",
            "line": 3,
            "upcoming": True,
            "note": "Soon",
        },
        {"event_type": "camera_motion", "kind": "entity_event_type", "certain": True, "domain": "nest", "module": ""},
    ],
}


@pytest.fixture(autouse=True)
def small(monkeypatch) -> None:
    monkeypatch.setattr(events, "catalogue", lambda: CATALOGUE)


def _names(result: dict[str, Any]) -> list[str]:
    return [event["event_type"] for event in result["found"]]


def test_the_package_has_the_catalogue_as_it_is():
    """If not, run dev/catalogues.py."""
    full = json.loads((Path(catalogues.HERE) / "events" / "events.json").read_text(encoding="utf-8"))
    assert catalogues.PACKAGED.read_text(encoding="utf-8") == catalogues.packaged(full)


def test_the_package_has_the_events_most_listened_for():
    known = {e["event_type"] for e in json.loads(catalogues.PACKAGED.read_text())["events"] if e["kind"] == "event"}
    assert {"state_changed", "hue_event", "zha_event", "zwave_js_value_notification", "knx_event"} <= known


def test_an_event_is_found_by_name_constant_or_integration():
    assert _names(find_events("timer", listening={})) == ["timer.finished", "timer.new"]
    assert _names(find_events(integration=["homeassistant"], listening={})) == ["state_changed"]
    (found,) = find_events("EVENT_STATE", listening={"state_changed": 3})["found"]
    assert found == {
        "event_type": "state_changed",
        "integration": "homeassistant",
        "catalogued": True,
        "certain": True,
        "constant": "homeassistant.const.EVENT_STATE_CHANGED",
        "source": "https://example.com/const.py#L9",
        "release": "current",
        "note": None,
        "listeners": 3,
    }


def test_the_limit_is_kept_to():
    result = find_events(limit=1, listening={})
    assert (len(result["found"]), result["total"], result["truncated"]) == (1, 3, True)
    assert result["catalogue_release"] == "2026.12.3"
    assert as_text(result).splitlines()[-1] == "... 2 more, with a higher --limit"


def test_a_misspelt_listener_is_shown_with_what_was_meant():
    result = find_events("timer.fin", listening={"timer_finished": 1, "timer.finished": 0, "*": 1})
    assert _names(result) == ["timer.finished", "timer_finished"]
    assert result["found"][1]["catalogued"] is False
    assert result["found"][1]["note"] == "Did you mean: 'timer.finished'?"
    assert "custom integration" in result["notes"][0]
    assert as_text(result).splitlines() == [
        "timer.finished  timer  (probably, 0 listeners)",
        "timer_finished  (not in the catalogue, 1 listener)",
        "    Did you mean: 'timer.finished'?",
    ]


def test_a_custom_event_is_not_called_a_mistake():
    result = find_events(listening={"my_widget_pressed": 2, "*": 1})
    assert _names(result) == ["my_widget_pressed", "state_changed", "timer.finished", "timer.new"]
    assert result["found"][0]["note"] is None


def test_a_name_that_is_something_else_is_explained():
    result = find_events("camera_motion", listening={})
    assert result["found"] == []
    assert len(result["notes"]) == 1
    assert "'camera_motion' (nest) isn't known to be an event" in result["notes"][0]
    # but not with everything asked for
    assert find_events(listening={})["notes"] == []


def test_explanations_are_few(monkeypatch):
    many = [{**CATALOGUE["events"][-1], "event_type": f"camera_{n}"} for n in range(13)]
    monkeypatch.setattr(events, "catalogue", lambda: {**CATALOGUE, "events": many})
    notes = find_events("camera", listening={})["notes"]
    assert len(notes) == 11
    assert notes[-1] == "3 more like these aren't events either"


def test_what_nothing_has_is_noted():
    def notes(*args: Any, **kwargs: Any) -> list[str]:
        return find_events(*args, **kwargs, listening={})["notes"]

    assert notes("state_chnged") == ["no event is named 'state_chnged'. Did you mean: 'state_changed'?"]
    assert notes("zzz") == ["no event is named 'zzz'. The catalogue doesn't cover custom integrations"]
    assert notes(integration=["timr"]) == [
        "no event in the catalogue is from the integration 'timr'. Did you mean: 'timer'?"
    ]
    assert notes("z.*") == []
    with pytest.raises(HaReplError, match="not a regular expression"):
        notes("timer.(")


def test_an_upcoming_event_links_to_the_dev_branch():
    result = find_events("timer.new", listening=HaReplError("it's off"))
    (found,) = result["found"]
    assert (found["release"], found["listeners"]) == ("upcoming", None)
    assert found["source"] == "https://example.com/dev/timer.py#L3"
    assert result["notes"] == ["listeners not counted, as Home Assistant couldn't be asked: it's off"]
    assert as_text(result) == "timer.new  timer  (upcoming)\n    Soon"


def _run(monkeypatch, *argv: str) -> int:
    monkeypatch.setattr(sys, "argv", ["ha-repl", *argv])
    with pytest.raises(SystemExit) as exited:
        main()
    assert isinstance(exited.value.code, int)
    return exited.value.code


@pytest.fixture
def server(monkeypatch, tmp_path) -> str:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    return "http://ha.example:8123"


def test_the_command_asks_home_assistant_for_its_listeners(server: str, niquests_mock, monkeypatch, capsys):
    niquests_mock.get(f"{server}/api/").respond(json={"message": "API running."})
    niquests_mock.get(f"{server}/api/events").respond(json=[{"event": "state_changed", "listener_count": 4}])
    connection = ["--server", server, "--token", "secret"]
    assert _run(monkeypatch, *connection, "find", "--type", "event", "state_changed") == 0
    assert capsys.readouterr().out == (
        "state_changed  homeassistant  homeassistant.const.EVENT_STATE_CHANGED  (4 listeners)\n"
    )


def test_the_command_does_without_home_assistant(server: str, niquests_mock, monkeypatch, capsys):
    niquests_mock.get(f"{server}/api/").respond(status_code=502)
    connection = ["--server", server, "--token", "secret"]
    assert _run(monkeypatch, *connection, "find", "--type", "event", "--platform", "timer") == 0
    out, err = capsys.readouterr()
    assert out.startswith("timer.finished  timer  (probably)\n")
    assert "listeners not counted" in err
    assert _run(monkeypatch, *connection, "--json", "find", "--type", "event", "--platform", "timer") == 0
    out, err = capsys.readouterr()
    assert (json.loads(out)["total"], err) == (2, "")


async def test_a_home_assistant_that_does_not_answer_is_given_up_on(monkeypatch):
    async def never(*_: Any) -> None:
        await events.asyncio.Event().wait()

    monkeypatch.setattr(events, "hass_api", never)
    monkeypatch.setattr(events, "LISTENERS_WAIT", 0.01)
    with pytest.raises(HaReplError, match="no answer"):
        await events.listeners("http://ha.example", "secret")


def test_filters_of_entities_are_refused(server: str, monkeypatch, capsys):
    assert _run(monkeypatch, "find", "--type", "event", "--area", "Shed", "--attributes") == 2
    assert "--area, --attributes can't be used with --type event" in capsys.readouterr().err
