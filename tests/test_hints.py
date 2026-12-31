"""Tests for hints.py, shared by the shell and the Live Server."""

from __future__ import annotations

from pathlib import Path

import pytest

from homeassistant_repl.hints import add_hints, chain, close, did_you_mean, hinted, missing_path, notes, python_hint

ROOT = Path(__file__).parent.parent

PATHS = [
    ("mqtt", "sensor", "kitchen_temp"),
    ("mqtt", "sensor", "shed_temp"),
    ("mqtt", "light", "porch"),
    ("mqtt", "action", "publish"),
    ("hue", "light", "kitchen"),
]
IDS = {f"{domain}.{name}" for _, domain, name in PATHS if domain != "action"} | {"sensor.unregistered"}


def raised(code: str, **names: object) -> BaseException:
    try:
        exec(code, names)
    except Exception as err:  # ruff: ignore[catch-exception-or-base-exception] - whatever it is, is what's tested
        return err
    raise AssertionError("nothing raised")


def test_shell_and_server_copies_are_the_same():
    shell = ROOT / "src" / "homeassistant_repl" / "hints.py"
    server = ROOT / "custom_components" / "ha_repl_server" / "hints.py"
    assert shell.read_text() == server.read_text()


def test_a_hint_is_worked_out_only_when_shown_and_once():
    asked = []

    def hint() -> str:
        asked.append(1)
        return "careful"

    err = hinted(KeyError("x"), hint)
    assert not asked
    assert err.args == ("x",)
    add_hints(err)
    add_hints(err)
    assert notes(err) == ["careful"]
    assert len(asked) == 1


def test_a_hint_with_nothing_to_say_or_that_fails_adds_no_note():
    for hint in (lambda: None, lambda: 1 / 0):
        err = hinted(KeyError("x"), hint)  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
        add_hints(err)
        assert notes(err) == []


def test_what_led_to_an_error_gets_its_hint_too():
    first = hinted(KeyError("x"), lambda: "careful")
    second, third = ValueError("y"), TypeError("z")
    second.__cause__ = first
    third.__context__ = second
    add_hints(third)
    assert list(chain(third)) == [third, second, first]
    assert notes(first) == ["careful"]
    third.__suppress_context__ = True
    assert list(chain(third)) == [third]
    first.__cause__ = second  # a loop
    assert list(chain(second)) == [second, first]


def test_pythons_own_hints():
    class Hass:
        states = 1

    assert python_hint(raised("hass.sttes", hass=Hass())) == "Did you mean: 'states'?"
    assert python_hint(raised("staets", states=1)) == "Did you mean: 'states'?"
    assert python_hint(raised("json.loads('1')")) == "Did you forget to import 'json'?"
    assert python_hint(raised("hass.zzzzzz", hass=Hass())) is None
    assert python_hint(ValueError("x")) is None

    err = raised("hass.sttes", hass=Hass())
    err.add_note("careful")
    assert notes(err) == ["Did you mean: 'states'?", "careful"]


def test_an_error_that_cant_be_printed_has_no_python_hint():
    class Broken(AttributeError):
        def __str__(self) -> str:
            raise RuntimeError

    assert python_hint(Broken()) is None


def test_close_ignores_case():
    assert close("kitchin", ["Kitchen", "Shed"]) == ["Kitchen"]
    assert close("last_update", ["state", "last_updated"]) == ["last_updated"]
    assert sorted(close("temp_3", ["temp_1", "temp_2", "tent"])) == ["temp_1", "temp_2"]
    assert did_you_mean(["a", "b"]) == "Did you mean: 'a' or 'b'?"
    assert did_you_mean([]) is None


@pytest.mark.parametrize(
    ("full", "scope", "hint"),
    [
        # entity ids
        (("sensor.kitchn_temp",), 0, "Did you mean: 'sensor.kitchen_temp'?"),
        (("sensor.unregist",), 0, "Did you mean: 'sensor.unregistered'?"),
        (("switch.porch",), 0, "Did you mean: 'light.porch'?"),
        (("sensr.shed_tmp",), 0, "Did you mean: 'sensor.shed_temp'?"),
        (("sensor.zzz",), 0, None),
        # paths, with the first part of them that isn't there
        (("mqt",), 0, "Did you mean: '/mqtt'?"),
        (("mqtt", "sensors"), 0, "Did you mean: '/mqtt/sensor'?"),
        (("mqtt", "sensor", "shd_temp"), 0, "Did you mean: '/mqtt/sensor/shed_temp'?"),
        (("mqtt", "action", "publis"), 0, "Did you mean: '/mqtt/action/publish'?"),
        (("mqtt", "sensor", "zzz"), 0, None),
        # as it would be put in the subtree it was looked up in
        (("mqtt", "sensor", "shd_temp"), 1, "Did you mean: '/sensor/shed_temp'?"),
        (("mqtt", "sensor", "shd_temp"), 2, "Did you mean: '/shed_temp'?"),
        # right entity, wrong integration
        (("hue", "sensor", "shed_temp"), 1, "'sensor.shed_temp' is at '/mqtt/sensor/shed_temp'"),
        # only the "/" was missing
        (("mqtt",), 0, "Did you mean: '/mqtt'?"),
    ],
)
def test_missing_path(full: tuple[str, ...], scope: int, hint: str | None):
    assert missing_path(full, PATHS, scope=scope, entity_ids=IDS) == hint


def test_an_entity_id_where_only_a_path_will_do():
    assert missing_path(("light.porch",), PATHS) == "Did you mean: '/mqtt/light/porch'?"
    assert missing_path(("light.prch",), PATHS) == "Did you mean: '/mqtt/light/porch'?"
