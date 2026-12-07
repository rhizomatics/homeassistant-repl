"""The Live Server's sensors, binary sensor and switches: who is connected,
what ran last, what's running, and switching what live sessions are given."""

from __future__ import annotations

import asyncio
import json
import logging

import pytest
from homeassistant.auth.const import GROUP_ID_USER
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import Context, HomeAssistant, State
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.ha_repl_server.activity import PUBLISH_BYTES, activity
from custom_components.ha_repl_server.const import DOMAIN
from custom_components.ha_repl_server.session import SessionManager
from tests.ha_testing import MockConfigEntry, MockUser, async_fire_time_changed, mock_restore_cache_with_extra_data

ENTITIES = {
    "binary_sensor": ["running"],
    "button": ["stop"],
    "sensor": [
        "clients",
        "connected_since",
        "last_disconnected",
        "last_command",
        "commands",
        "data_received",
        "data_sent",
        "sessions",
    ],
    "switch": ["expose_hass", "expose_sql"],
}


async def _setup(hass: HomeAssistant, **options) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, data={}, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _id(hass: HomeAssistant, entry: MockConfigEntry, platform: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{key}")
    assert entity_id is not None, key
    return entity_id


def _state(hass: HomeAssistant, entry: MockConfigEntry, platform: str, key: str) -> State:
    state = hass.states.get(_id(hass, entry, platform, key))
    assert state is not None
    return state


async def _user(hass: HomeAssistant) -> MockUser:
    """A user who isn't an admin, but may control entities, as most are."""
    group = await hass.auth.async_get_group(GROUP_ID_USER)
    assert group is not None
    return MockUser(name="Not An Admin", groups=[group]).add_to_hass(hass)


def _loaded(hass: HomeAssistant) -> SessionManager:
    (entry,) = hass.config_entries.async_loaded_entries(DOMAIN)
    return entry.runtime_data


async def test_every_entity_is_on_the_integrations_device_quiet_at_first(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
):
    entry = await _setup(hass)
    for platform, keys in ENTITIES.items():
        for key in keys:
            _state(hass, entry, platform, key)
    assert _state(hass, entry, "sensor", "clients").state == "0"
    assert _state(hass, entry, "sensor", "connected_since").state == STATE_UNKNOWN
    assert _state(hass, entry, "sensor", "last_command").state == STATE_UNKNOWN
    assert _state(hass, entry, "sensor", "sessions").state == "0"
    assert _state(hass, entry, "sensor", "commands").state == "0"
    for key in ("data_received", "data_sent"):
        assert float(_state(hass, entry, "sensor", key).state) == pytest.approx(0)
    assert _state(hass, entry, "binary_sensor", "running").state == STATE_OFF
    assert _state(hass, entry, "switch", "expose_hass").state == STATE_ON
    assert _state(hass, entry, "switch", "expose_sql").state == STATE_ON


async def test_a_client_is_counted_from_its_first_command_until_it_closes(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client, hass_admin_user, caplog
):
    caplog.set_level(logging.INFO, logger="custom_components.ha_repl_server.commands")
    entry = await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ha_repl_server/exec", "code": "x = 1", "session": "work"})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()

    clients = _state(hass, entry, "sensor", "clients")
    assert clients.state == "1"
    assert clients.attributes["users"] == [hass_admin_user.name]
    (detail,) = clients.attributes["clients"]
    assert (detail["user"], detail["commands"], detail["sessions"]) == (hass_admin_user.name, 1, ["work"])
    assert _state(hass, entry, "sensor", "connected_since").state != STATE_UNKNOWN
    last = _state(hass, entry, "sensor", "last_command")
    assert last.state != STATE_UNKNOWN
    assert {k: last.attributes[k] for k in ("user", "command_type", "session")} == {
        "user": hass_admin_user.name,
        "command_type": "exec",
        "session": "work",
    }
    sessions = _state(hass, entry, "sensor", "sessions")
    assert (sessions.state, sessions.attributes["names"]) == ("1", ["work"])

    await client.close()
    await hass.async_block_till_done()
    assert _state(hass, entry, "sensor", "clients").state == "0"
    assert _state(hass, entry, "sensor", "connected_since").state == STATE_UNKNOWN
    left = _state(hass, entry, "sensor", "last_disconnected")
    assert left.state != STATE_UNKNOWN and left.attributes["user"] == hass_admin_user.name
    assert f"{hass_admin_user.name} connected" in caplog.text
    assert f"{hass_admin_user.name} disconnected after 0m00s, having run 1 commands" in caplog.text


async def test_completion_alone_connects_a_client_but_is_no_command(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    entry = await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ha_repl_server/complete", "source": "ha", "cursor": 2})
    assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    assert _state(hass, entry, "sensor", "clients").state == "1"
    assert _state(hass, entry, "sensor", "last_command").state == STATE_UNKNOWN


async def test_commands_and_bytes_are_counted_by_client_and_in_total(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    entry = await _setup(hass)
    client = await hass_ws_client(hass)
    sent = [
        {"id": 1, "type": "ha_repl_server/exec", "code": "x = 'a' * 1000\nx", "session": "work"},
        {"id": 2, "type": "ha_repl_server/complete", "source": "x.up", "cursor": 4, "session": "work"},
        {"id": 3, "type": "ha_repl_server/sessions"},
    ]
    replies = 0
    for message in sent:
        await client.send_json(message)
        reply = await client.receive_str()
        assert json.loads(reply)["success"]
        replies += len(reply.encode())
    await hass.async_block_till_done()

    act = activity(hass)
    (detail,) = act.clients.values()
    # What went out is counted exactly; what came in, encoded again with the
    # schema's defaults, at least what was sent
    assert (detail.commands, detail.bytes_out) == (1, replies)
    assert detail.bytes_in >= sum(len(json.dumps(m, separators=(",", ":"))) for m in sent)
    assert (act.commands, act.bytes_in, act.bytes_out) == (1, detail.bytes_in, detail.bytes_out)
    async_fire_time_changed(hass, dt_util.utcnow() + PUBLISH_BYTES)
    await hass.async_block_till_done()
    (shown,) = _state(hass, entry, "sensor", "clients").attributes["clients"]
    assert (shown["bytes_in"], shown["bytes_out"]) == (detail.bytes_in, detail.bytes_out)

    # The totals outlast the connection
    await client.close()
    await hass.async_block_till_done()
    assert _state(hass, entry, "sensor", "commands").state == "1"
    sent_state = _state(hass, entry, "sensor", "data_sent")
    assert sent_state.attributes["unit_of_measurement"] == "KiB"
    assert float(sent_state.state) == pytest.approx(replies / 1024)


async def test_bytes_alone_reach_the_sensors_at_most_every_ten_seconds(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    entry = await _setup(hass)
    client = await hass_ws_client(hass)
    for n in (1, 2, 3):
        await client.send_json({"id": n, "type": "ha_repl_server/complete", "source": "ha", "cursor": 2})
        assert (await client.receive_json())["success"]
    await hass.async_block_till_done()
    # The first completion connected the client, shown at once with what it sent
    first = float(_state(hass, entry, "sensor", "data_received").state)
    assert first > 0

    async_fire_time_changed(hass, dt_util.utcnow() + PUBLISH_BYTES)
    await hass.async_block_till_done()
    assert float(_state(hass, entry, "sensor", "data_received").state) == pytest.approx(activity(hass).bytes_in / 1024)
    assert float(_state(hass, entry, "sensor", "data_received").state) > first
    assert _state(hass, entry, "sensor", "commands").state == "0"


async def test_running_is_on_while_code_runs(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    entry = await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ha_repl_server/exec", "code": "import asyncio\nawait asyncio.sleep(30)"})
    await asyncio.sleep(0.05)
    running = _state(hass, entry, "binary_sensor", "running")
    assert (running.state, running.attributes["sessions"]) == (STATE_ON, ["default"])

    await client.send_json({"id": 2, "type": "ha_repl_server/cancel"})
    for _ in range(2):
        await client.receive_json()
    await hass.async_block_till_done()
    assert _state(hass, entry, "binary_sensor", "running").state == STATE_OFF
    assert _state(hass, entry, "sensor", "last_command").attributes["command_type"] == "cancel"


async def test_reset_and_the_stop_button_are_commands_too(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    entry = await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ha_repl_server/exec", "code": "1"})
    await client.receive_json()
    await client.send_json({"id": 2, "type": "ha_repl_server/reset"})
    await client.receive_json()
    await hass.async_block_till_done()
    assert _state(hass, entry, "sensor", "sessions").state == "0"
    assert _state(hass, entry, "sensor", "last_command").attributes["command_type"] == "reset"

    stop = _id(hass, entry, "button", "stop")
    await hass.services.async_call("button", "press", {"entity_id": stop}, blocking=True)
    assert _state(hass, entry, "sensor", "last_command").attributes["command_type"] == "stop"


@pytest.mark.parametrize("saved_as", ["command_type", "command"])  # `command` as 1.2.0 saved it
async def test_the_last_command_and_disconnection_survive_a_restart(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, saved_as: str
):
    when = "2026-12-01T10:00:00+00:00"
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(f"sensor.{DOMAIN}_last_command", when, {"user": "ann", saved_as: "sql", "session": None}),
                {
                    "native_value": {"__type": "<class 'datetime.datetime'>", "isoformat": when},
                    "native_unit_of_measurement": None,
                },
            ),
            (
                State(f"sensor.{DOMAIN}_last_disconnected", when, {"user": "bob"}),
                {
                    "native_value": {"__type": "<class 'datetime.datetime'>", "isoformat": when},
                    "native_unit_of_measurement": None,
                },
            ),
        ],
    )
    registry = er.async_get(hass)
    entry = MockConfigEntry(domain=DOMAIN, data={}, options={})
    entry.add_to_hass(hass)
    for key in ("last_command", "last_disconnected"):
        registry.async_get_or_create(
            "sensor", DOMAIN, f"{entry.entry_id}_{key}", config_entry=entry, suggested_object_id=f"{DOMAIN}_{key}"
        )
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    last = _state(hass, entry, "sensor", "last_command")
    assert last.state == when
    assert (last.attributes["user"], last.attributes["command_type"]) == ("ann", "sql")
    left = _state(hass, entry, "sensor", "last_disconnected")
    assert (left.state, left.attributes["user"]) == (when, "bob")


async def test_switching_off_reloads_without_it_and_drops_a_time_limit(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None
):
    entry = await _setup(hass, expose_hass=True, expose_sql=True, expose_sql_until="2099-01-01T00:00:00+00:00")
    switch = _id(hass, entry, "switch", "expose_sql")
    assert _state(hass, entry, "switch", "expose_sql").attributes["until"] == "2099-01-01T00:00:00+00:00"

    # anyone may take something away
    user = await _user(hass)
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": switch}, blocking=True, context=Context(user_id=user.id)
    )
    await hass.async_block_till_done()
    assert entry.options["expose_sql"] is False
    assert "expose_sql_until" not in entry.options
    assert not _loaded(hass).has_feature("sql")
    assert _state(hass, entry, "switch", "expose_sql").state == STATE_OFF


async def test_only_an_admin_or_an_automation_can_switch_on(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_admin_user
):
    entry = await _setup(hass, expose_hass=False, expose_sql=False)
    switch = _id(hass, entry, "switch", "expose_hass")

    user = await _user(hass)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            "switch", "turn_on", {"entity_id": switch}, blocking=True, context=Context(user_id=user.id)
        )
    assert entry.options["expose_hass"] is False

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": switch}, blocking=True, context=Context(user_id=hass_admin_user.id)
    )
    await hass.async_block_till_done()
    assert entry.options["expose_hass"] is True
    assert "hass" in _loaded(hass).get("default").globals_

    # an automation, with no user
    sql = _id(hass, entry, "switch", "expose_sql")
    await hass.services.async_call("switch", "turn_on", {"entity_id": sql}, blocking=True)
    await hass.async_block_till_done()
    assert entry.options["expose_sql"] is True
