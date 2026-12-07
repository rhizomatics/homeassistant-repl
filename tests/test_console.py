"""Tests for console.py: what `from custom_components.ha_repl_server.console
import *` gives Home Assistant's Debug console. Its code runs as these do,
on the event loop, in a namespace of its own with `hass` and its own
`print` in it."""

from __future__ import annotations

from typing import Any

import pytest
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from custom_components.ha_repl_server import console
from custom_components.ha_repl_server.const import DOMAIN
from custom_components.ha_repl_server.objtree import ObjTree
from tests.ha_testing import MockConfigEntry

IMPORT = "from custom_components.ha_repl_server.console import *"


def _console(hass: HomeAssistant) -> tuple[dict[str, Any], list[str]]:
    """A namespace as the console starts one, and what its print printed."""
    printed: list[str] = []

    def console_print(*values: Any, **_: Any) -> None:
        printed.append(" ".join(str(v) for v in values))

    return {"__name__": "__console__", "hass": hass, "print": console_print}, printed


async def test_one_import_brings_in_everything(hass: HomeAssistant) -> None:
    namespace, _ = _console(hass)
    exec(IMPORT, namespace)

    assert isinstance(namespace["obj"], ObjTree)
    assert namespace["ent_reg"] is er.async_get(hass)
    assert namespace["dev_reg"] is dr.async_get(hass)
    assert {"help", "summary", "source"} <= set(namespace)


async def test_each_import_gets_an_obj_of_its_own(hass: HomeAssistant) -> None:
    first, _ = _console(hass)
    second, _ = _console(hass)
    exec(IMPORT, first)
    exec(IMPORT, second)

    first["obj"].mode("api")
    assert second["obj"].mode() == "live"


async def test_help_prints_in_the_console_not_the_log(hass: HomeAssistant, capsys: pytest.CaptureFixture[str]) -> None:
    namespace, printed = _console(hass)
    exec(IMPORT, namespace)
    exec("help(hass)", namespace)

    [page] = printed
    assert "Help on HomeAssistant object" in page
    assert "  states: StateMachine" in page.split("Attributes:")[1]
    assert capsys.readouterr().out == ""

    exec("help()", namespace)
    assert "help(thing, full=True)" in printed[-1]


async def test_summary_is_the_same_as_a_string(hass: HomeAssistant) -> None:
    state = State("sun.sun", "above_horizon")
    text = console.summary(state)
    assert text.startswith("Help on State object")
    assert "  entity_id: str" in text
    assert "Methods defined here" in console.summary(state, full=True)


async def test_source_links_home_assistant_at_the_version_running(hass: HomeAssistant) -> None:
    found = console.source(hass.states)
    assert found is not None
    assert found.name == "homeassistant.core.StateMachine"
    assert found.url.startswith("https://github.com/home-assistant/core/blob/")
    assert console.source(42) is not None  # its class, int, is found too
    assert console.source(None) is not None


async def test_source_links_this_integration_once_it_is_loaded(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
) -> None:
    before = console.source(ObjTree)
    assert before is not None
    assert before.url == ""  # not loaded: no version to link to

    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    found = console.source(ObjTree)
    assert found is not None
    assert found.url.startswith("https://github.com/rhizomatics/homeassistant-repl/blob/v")


async def test_anything_else_is_not_there(hass: HomeAssistant) -> None:
    with pytest.raises(AttributeError):
        _ = console.nothing_like_this
