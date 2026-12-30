"""Tests for shield.py - entities kept from shells, hidden or read-only -
through a real setup of the integration, with real entities and actions, so
that what's tested is what a session is given."""

from __future__ import annotations

from typing import Any

import nanoarrow as na
import pytest
from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant, ServiceCall, async_get_hass
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from homeassistant.helpers.template import Template
from homeassistant.setup import async_setup_component

from custom_components.ha_repl_server.const import DOMAIN
from custom_components.ha_repl_server.diagnostics import async_get_config_entry_diagnostics
from custom_components.ha_repl_server.objtree import Action, ApiEntity, ObjTree
from custom_components.ha_repl_server.session import SessionManager
from custom_components.ha_repl_server.shield import Shield, ShieldedError, ShieldedHass
from custom_components.ha_repl_server.sql import SqlError, _add_tables, _virtual_tables, sql
from tests.ha_testing import MockConfigEntry, async_wait_recording_done, setup_test_component_platform

# Built before any test's `hass`, as it has to be
pytestmark = pytest.mark.usefixtures("recorder_mock")

HIDDEN = "switch.vault"
READ_ONLY = "switch.firewall"
OPEN = "switch.lamp"


class _Switch(SwitchEntity):
    _attr_should_poll = False

    def __init__(self, name: str, unique_id: str | None) -> None:
        self._attr_name = name
        self._attr_unique_id = unique_id
        self._attr_is_on = True
        self.entity_id = f"switch.{name}"

    async def async_turn_on(self, **kwargs: Any) -> None:
        self._attr_is_on = True
        self.async_write_ha_state()

    async def async_turn_off(self, **kwargs: Any) -> None:
        self._attr_is_on = False
        self.async_write_ha_state()


@pytest.fixture
async def entry(recorder_mock, hass: HomeAssistant, enable_custom_integrations: None) -> MockConfigEntry:
    switches = [_Switch(name, name) for name in ("vault", "firewall", "lamp")]
    setup_test_component_platform(hass, "switch", [*switches, _Switch("yaml", None)])
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "switch", {"switch": [{"platform": "test"}]})
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={},
        options={"hidden_entities": [HIDDEN], "read_only_entities": [READ_ONLY, "switch.yaml"]},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
def manager(entry: MockConfigEntry) -> SessionManager:
    return entry.runtime_data


@pytest.fixture
def shell(manager: SessionManager) -> HomeAssistant:
    """The `hass` a session has."""
    return manager.get("default").globals_["hass"]


@pytest.fixture
def obj(manager: SessionManager) -> ObjTree:
    return manager.get("default").globals_["obj"]


def _state(hass: HomeAssistant, entity_id: str) -> str | None:
    state = hass.states.get(entity_id)
    return state.state if state else None


def _action(obj: ObjTree, path: str) -> Action:
    action = obj[path]
    assert isinstance(action, Action)
    return action


async def _refused(shell: HomeAssistant, domain: str, service: str, data: Any = None, target: Any = None) -> str:
    with pytest.raises(ShieldedError) as err:
        await shell.services.async_call(domain, service, data, blocking=True, target=target)
    for entity_id in (HIDDEN, READ_ONLY, OPEN):
        assert _state(async_get_hass(), entity_id) == "on"
    return str(err.value)


async def test_nothing_shielded_leaves_hass_alone(recorder_mock, hass: HomeAssistant, enable_custom_integrations):
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={"hidden_entities": []})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    globals_ = entry.runtime_data.get("default").globals_
    assert globals_["hass"] is hass
    assert globals_["obj"].hass is hass


async def test_shielded_hass_is_the_same_home_assistant(hass: HomeAssistant, shell: HomeAssistant):
    assert type(shell) is ShieldedHass
    assert isinstance(shell, HomeAssistant)
    assert shell.data is hass.data
    assert shell.bus is hass.bus
    shell.exit_code = 7
    assert hass.exit_code == 7
    # Made without becoming what everything else gets for `hass`
    assert async_get_hass() is hass
    assert type(hass.states).__name__ == "StateMachine"


async def test_hidden_states_are_not_there(hass: HomeAssistant, shell: HomeAssistant):
    assert hass.states.get(HIDDEN) is not None
    assert shell.states.get(HIDDEN) is None
    assert shell.states.get(HIDDEN.upper()) is None
    assert not shell.states.is_state(HIDDEN, "on")
    everything = set(hass.states.async_entity_ids("switch")) - {HIDDEN}
    assert {OPEN, READ_ONLY, "switch.yaml"} < everything
    assert set(shell.states.async_entity_ids("switch")) == everything
    assert shell.states.async_entity_ids_count("switch") == len(everything)
    assert {s.entity_id for s in shell.states.async_all("switch")} == everything
    assert HIDDEN not in {s.entity_id for s in shell.states.async_all()}
    assert set(await hass.async_add_executor_job(shell.states.entity_ids, "switch")) == everything
    assert Template(f"{{{{ states('{HIDDEN}') }}}}", shell).async_render() == "unknown"


async def test_states_of_a_shielded_entity_cannot_be_written(hass: HomeAssistant, shell: HomeAssistant):
    for entity_id in (HIDDEN, READ_ONLY, READ_ONLY.upper()):
        with pytest.raises(ShieldedError):
            shell.states.async_set(entity_id, "off")
        with pytest.raises(ShieldedError):
            shell.states.async_remove(entity_id)
        assert _state(hass, entity_id) == "on"
    shell.states.async_set("sensor.mine", "1")
    assert _state(hass, "sensor.mine") == "1"
    assert shell.states.async_remove("sensor.mine")


async def test_action_on_an_open_entity_runs(hass: HomeAssistant, shell: HomeAssistant, obj: ObjTree):
    await shell.services.async_call("switch", "turn_off", {"entity_id": OPEN}, blocking=True)
    assert _state(hass, OPEN) == "off"
    await _action(obj, "/switch/action/turn_on")(target={"entity_id": OPEN})
    assert _state(hass, OPEN) == "on"


@pytest.mark.parametrize(
    "named",
    [READ_ONLY, [OPEN, READ_ONLY], f"{OPEN}, {READ_ONLY}", READ_ONLY.upper()],
)
async def test_action_naming_a_read_only_entity_is_refused(shell: HomeAssistant, named: Any):
    assert READ_ONLY in await _refused(shell, "switch", "turn_off", {"entity_id": named})
    assert READ_ONLY in await _refused(shell, "switch", "turn_off", target={"entity_id": named})


async def test_action_is_refused_from_a_thread_and_from_obj(hass: HomeAssistant, shell: HomeAssistant, obj: ObjTree):
    with pytest.raises(ShieldedError):
        await hass.async_add_executor_job(shell.services.call, "switch", "turn_off", {"entity_id": READ_ONLY}, True)
    with pytest.raises(ShieldedError):
        await _action(obj, "/switch/action/turn_off")(entity_id=READ_ONLY)
    assert _state(hass, READ_ONLY) == "on"


async def test_action_reaching_a_shielded_entity_by_area_label_or_all_is_refused(
    hass: HomeAssistant, shell: HomeAssistant
):
    area = ar.async_get(hass).async_create("Cupboard")
    label = lr.async_get(hass).async_create("Network")
    registry = er.async_get(hass)
    registry.async_update_entity(HIDDEN, area_id=area.id)
    registry.async_update_entity(READ_ONLY, labels={label.label_id})

    by_area = await _refused(shell, "switch", "turn_off", target={"area_id": area.id})
    # Not given away by a caller who didn't name it
    assert HIDDEN not in by_area
    assert "an entity it can't see" in by_area
    assert READ_ONLY in await _refused(shell, "switch", "turn_off", target={"label_id": [label.label_id]})
    await _refused(shell, "switch", "turn_off", {"entity_id": "all"})
    await _refused(shell, "homeassistant", "turn_off", target={"area_id": area.id})


async def test_action_passes_over_shielded_entities_of_another_domain(hass: HomeAssistant, shell: HomeAssistant):
    calls: list[ServiceCall] = []
    hass.services.async_register("light", "turn_off", calls.append)
    hass.data["domain_entities"]["light"] = {}
    area = ar.async_get(hass).async_create("Cupboard")
    er.async_get(hass).async_update_entity(READ_ONLY, area_id=area.id)

    await shell.services.async_call("light", "turn_off", target={"area_id": area.id}, blocking=True)
    await shell.services.async_call("light", "turn_off", {"entity_id": "all"}, blocking=True)
    assert len(calls) == 2


async def test_all_can_leave_out_the_shielded(hass: HomeAssistant, shell: HomeAssistant):
    calls: list[ServiceCall] = []
    hass.services.async_register("test", "sweep", calls.append)
    everything = [HIDDEN, READ_ONLY, "switch.yaml"]
    await shell.services.async_call(
        "test", "sweep", {"entity_id": "all", "exclude": {"entity_id": everything}}, blocking=True
    )
    assert len(calls) == 1
    await _refused(shell, "test", "sweep", {"entity_id": "all", "exclude": {"entity_id": [READ_ONLY]}})


async def test_action_on_a_group_of_a_shielded_entity_is_refused(hass: HomeAssistant, shell: HomeAssistant):
    assert await async_setup_component(
        hass, "group", {"group": {"inner": {"entities": [READ_ONLY]}, "outer": {"entities": ["group.inner", OPEN]}}}
    )
    # How a group helper, or a scene, says what it's made of
    hass.states.async_set("switch.helper", "on", {"entity_id": [READ_ONLY]})
    for entity_id in ("group.inner", "group.outer", "switch.helper"):
        assert READ_ONLY in await _refused(shell, "homeassistant", "turn_off", {"entity_id": entity_id})


async def test_scene_naming_a_shielded_entity_is_refused(hass: HomeAssistant, shell: HomeAssistant):
    assert await async_setup_component(hass, "scene", {})
    assert HIDDEN in await _refused(shell, "scene", "apply", {"entities": {HIDDEN: "off"}})


def test_obj_leaves_out_the_hidden(obj: ObjTree):
    for path in (HIDDEN, "/test/switch/vault"):
        with pytest.raises(KeyError) as err:
            obj[path]
        assert "vault" not in "".join(getattr(err.value, "__notes__", []))
        assert path not in obj
    with pytest.raises(KeyError):
        obj.show("/test/switch/vault")
    subtree = obj["/test/switch"]
    assert isinstance(subtree, ObjTree)
    assert set(subtree) == {"firewall", "lamp"}
    assert set(obj.find_names(object_type="entity", platform="test")) == {OPEN, READ_ONLY}
    assert not any("vault" in key for key in obj._ipython_key_completions_())
    # A near miss isn't told of it either
    with pytest.raises(KeyError) as err:
        obj["switch.vaultt"]
    assert HIDDEN not in "".join(getattr(err.value, "__notes__", []))


def test_obj_gives_a_read_only_entity_with_nothing_to_call(obj: ObjTree):
    for found in (obj[READ_ONLY], obj["/test/switch/firewall"], next(obj.find("/test/switch/firewall"))):
        assert isinstance(found, ApiEntity)
        assert (found.entity_id, found.state, found.platform) == (READ_ONLY, "on", "test")
        assert not hasattr(found, "async_turn_off")
    assert isinstance(obj[OPEN], _Switch)
    assert obj.show("/test/switch/firewall")["state"] == "on"
    # one with no registry entry
    yaml = obj["switch.yaml"]
    assert isinstance(yaml, ApiEntity)
    assert (yaml.platform, yaml.state, yaml.area_id, yaml.registry_entry) == ("test", "on", None, {})


async def test_a_renamed_entity_stays_shielded(
    hass: HomeAssistant, entry: MockConfigEntry, manager: SessionManager, shell: HomeAssistant
):
    registry = er.async_get(hass)
    registry.async_update_entity(HIDDEN, new_entity_id="switch.safe")
    registry.async_update_entity(READ_ONLY, new_entity_id="switch.router")
    registry.async_update_entity(OPEN, new_entity_id="switch.lantern")
    registry.async_update_entity("switch.lantern", name="Lantern")
    await hass.async_block_till_done()

    assert entry.options["hidden_entities"] == ["switch.safe"]
    assert entry.options["read_only_entities"] == ["switch.router", "switch.yaml"]
    # the same session, not one from a reload
    assert entry.runtime_data is manager
    assert shell.states.get("switch.safe") is None
    with pytest.raises(ShieldedError):
        await shell.services.async_call("switch", "turn_off", {"entity_id": "switch.router"})


async def test_completion_leaves_out_the_hidden(manager: SessionManager, hass_ws_client, hass: HomeAssistant):
    client = await hass_ws_client(hass)

    async def labels(msg_id: int, source: str) -> list[str]:
        await client.send_json({
            "id": msg_id,
            "type": "ha_repl_server/complete",
            "source": source,
            "cursor": len(source),
        })
        return [i["label"] for i in (await client.receive_json())["result"]["items"]]

    offered = await labels(1, 'hass.states.get("switch.')
    assert any(READ_ONLY in label for label in offered)
    assert not any(HIDDEN in label for label in offered)
    # The views complete as what they stand in for does
    assert {"async_all", "get"} <= set(await labels(2, "hass.states."))
    assert "async_call" in await labels(3, "hass.services.")
    assert any("turn_off" in label for label in await labels(4, 'hass.services.async_call("switch", "'))

    await client.send_json({"id": 5, "type": "ha_repl_server/complete", "kind": "strings", "name": "entity_id"})
    assert HIDDEN not in {i["label"] for i in (await client.receive_json())["result"]["strings"]}


async def test_exec_says_why_it_was_refused(manager: SessionManager):
    result = await manager.get("default").run(
        f"await hass.services.async_call('switch', 'turn_off', {{'entity_id': '{READ_ONLY}'}})"
    )
    assert result.error is not None
    assert result.error["type"] == "ShieldedError"
    assert "switch.turn_off not run" in result.error["message"]


async def test_diagnostics_only_count_the_shielded(hass: HomeAssistant, entry: MockConfigEntry):
    diagnostics = await async_get_config_entry_diagnostics(hass, entry)  # type: ignore[arg-type]
    assert diagnostics["shielded"] == {"hidden": 1, "read_only": 2}
    assert HIDDEN not in str(diagnostics)
    assert READ_ONLY not in str(diagnostics)


@pytest.mark.parametrize(
    "query",
    [
        "select entity_id as id from states_meta",
        'select entity_id as id from "states_meta"',
        "SELECT m.entity_id as id FROM states s JOIN STATES_META m ON m.metadata_id = s.metadata_id",
        "select entity_id as id from state_history",
        "with recent as (select * from state_history) select entity_id as id from recent",
        "with recursive n(i) as (select 1 union all select i + 1 from n where i < 2) select entity_id as id from states_meta, n",
        "select id from (select entity_id as id from states_meta) where id like 'switch%'",
    ],
)
async def test_sql_leaves_out_the_hidden(hass: HomeAssistant, entry: MockConfigEntry, query: str):
    await async_wait_recording_done(hass)
    hidden = entry.runtime_data.shield.hidden

    async def ids(**kwargs: Any) -> set[str]:
        result = await sql(hass, query, **kwargs)
        return {row["id"] for row in na.ArrayStream.from_readable(result.data).read_all().to_pylist()}

    assert {HIDDEN, READ_ONLY} <= await ids()
    assert await ids() - await ids(hidden=hidden) == {HIDDEN}


async def test_sql_leaves_out_the_hidden_ones_states_too(hass: HomeAssistant, entry: MockConfigEntry):
    await async_wait_recording_done(hass)

    async def count(table: str, **kwargs: Any) -> int:
        result = await sql(hass, f"select count(*) as n from {table}", **kwargs)
        return na.ArrayStream.from_readable(result.data).read_all().to_pylist()[0]["n"]

    assert await count("states") - await count("states", hidden={HIDDEN}) == 1
    for table in ("statistics", "statistics_short_term", "statistics_meta", *(v.name for v in _virtual_tables())):
        await count(table, hidden={HIDDEN})


@pytest.mark.parametrize(
    "table", ["main.states_meta", 'main."states_meta"', "main . /* */ [states]", "`main`.`states`"]
)
async def test_sql_cannot_go_past_the_shield_by_schema(hass: HomeAssistant, entry: MockConfigEntry, table: str):
    with pytest.raises(SqlError, match="without its schema"):
        await sql(hass, f"select * from {table}", hidden={HIDDEN})
    # Only refused with something hidden, and only for the tables affected
    await sql(hass, "select * from main.states_meta")
    await sql(hass, "select * from main.event_types", hidden={HIDDEN})


def test_sql_shadows_before_their_names_elsewhere():
    """Off SQLite, a shadow's own select means the real tables only while
    no shadow of them has been defined."""
    query = _add_tables("select * from state_history", "mysql", {HIDDEN})
    assert "main." not in query
    assert query.index("states as (") < query.index("states_meta as (") < query.index("state_history as (")


async def test_ws_sql_is_shielded(hass: HomeAssistant, entry: MockConfigEntry, hass_ws_client):
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ha_repl_server/sql", "query": "select * from main.states"})
    response = await client.receive_json()
    assert response["error"]["code"] == "sql_error"


def test_hidden_wins_over_read_only_and_bad_ids_are_dropped():
    shield = Shield([HIDDEN, "not an id'"], [HIDDEN, READ_ONLY])
    assert shield.hidden == {HIDDEN}
    assert shield.read_only == {READ_ONLY}
    assert shield
    assert not Shield()
