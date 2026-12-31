"""Tests for the ha_repl_server/* websocket commands - via the test
harness's real `hass_ws_client`, so this exercises actual command
registration/schema validation, not just the handler functions directly."""

from __future__ import annotations

import asyncio
import base64
import logging
import re
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from custom_components.ha_repl_server.const import DOMAIN
from homeassistant_repl.sql import SqlResult as ClientSqlResult
from tests.ha_testing import MockConfigEntry


async def test_ws_info_returns_manifest_version(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    integration = await async_get_integration(hass, DOMAIN)

    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ha_repl_server/info"})
    response = await client.receive_json()

    assert response["success"]
    assert response["result"]["version"] == integration.version
    assert {"exec", "cancel", "complete"} <= set(response["result"]["commands"])


async def _until_running(hass: HomeAssistant) -> None:
    """Wait for the code just sent to have started, which a busy machine can
    take a while over. Until then there's nothing to stop."""
    (entry,) = hass.config_entries.async_loaded_entries(DOMAIN)
    async with asyncio.timeout(10):
        while not entry.runtime_data.running:
            await asyncio.sleep(0.01)
    await asyncio.sleep(0)  # it's been scheduled: let it get as far as its own first wait


async def _setup(hass: HomeAssistant, **options) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={}, options=options)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_ws_exec_show_looks_inside_a_home_assistant_object(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    hass.states.async_set("sensor.test", "42", {"unit_of_measurement": "W"})
    client = await hass_ws_client(hass)

    ids = iter(range(1, 10))

    async def show(code: str) -> dict:
        await client.send_json({
            "id": next(ids),
            "type": "ha_repl_server/exec",
            "code": code,
        })
        result = (await client.receive_json())["result"]
        assert result["error"] is None
        assert result["value_tree"]["t"] == "obj"
        return {"": result["value_tree"]["n"], **dict(result["value_tree"]["f"])}

    state = await show("show(hass.states.get('sensor.test'))")
    assert state[""] == "State"
    assert (state["entity_id"], state["state"]) == ("sensor.test", "42")
    assert state["attributes"] == {"t": "dict", "v": [["unit_of_measurement", "W"]]}
    assert not any(name.startswith("_") for name in state)

    # the biggest object there is comes back, and comes back small
    root = await show("show(hass)")
    assert root[""] == "HomeAssistant"
    assert {"config", "states", "data"} <= set(root)
    assert len(str(root)) < 100_000


async def test_ws_sql_returns_arrow_the_client_can_read(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)

    await client.send_json({
        "id": 1,
        "type": "ha_repl_server/sql",
        "query": "select 1 as a, 'x' as b union all select 2, 'y'",
        "max_rows": 1,
    })
    response = await client.receive_json()

    assert response["success"]
    assert response["result"]["truncated"] is True
    result = ClientSqlResult.from_arrow(base64.b64decode(response["result"]["arrow"]))
    assert result.to_dicts() == [{"a": 1, "b": "x"}]


async def test_ws_sql_reports_a_rejected_query_as_sql_error(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)

    for msg_id, query in enumerate(("delete from states", "select * from nope"), 1):
        await client.send_json({
            "id": msg_id,
            "type": "ha_repl_server/sql",
            "query": query,
        })
        response = await client.receive_json()
        assert not response["success"]
        assert response["error"]["code"] == "sql_error"


async def test_ws_sql_tables_lists_recorder_tables_and_columns(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)

    await client.send_json({"id": 1, "type": "ha_repl_server/sql_tables"})
    response = await client.receive_json()

    tables = {t["name"]: t["columns"] for t in response["result"]["tables"]}
    assert "states" in tables
    assert {
        "name": "entity_id",
        "type": "VARCHAR(255)",
        "legacy": False,
    } in tables["states_meta"]


async def test_ws_sql_commands_honour_expose_sql_off(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass, expose_sql=False)
    client = await hass_ws_client(hass)

    for msg_id, msg in enumerate(
        (
            {"type": "ha_repl_server/sql", "query": "select 1"},
            {"type": "ha_repl_server/sql_tables"},
        ),
        1,
    ):
        await client.send_json({"id": msg_id, **msg})
        response = await client.receive_json()
        assert not response["success"]
        assert response["error"]["code"] == "sql_disabled"


async def test_ws_cancel_stops_a_running_exec_and_both_are_logged(
    recorder_mock,
    hass: HomeAssistant,
    enable_custom_integrations: None,
    hass_ws_client,
    caplog,
):
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({
        "id": 1,
        "type": "ha_repl_server/exec",
        "code": "import asyncio\nawait asyncio.sleep(30)",
    })
    await _until_running(hass)
    await client.send_json({
        "id": 2,
        "type": "ha_repl_server/cancel",
        "session": "default",
    })
    replies: dict[int, dict] = {}
    while len(replies) < 2:
        reply = await client.receive_json()
        replies[reply["id"]] = reply
    assert replies[2]["result"] == {"stopped": ["default"]}
    error = replies[1]["result"]["error"]
    assert error["type"] == "CancelledError"
    assert error["message"].startswith("Stopped by ")

    logged = caplog.text
    assert "runs in session 'default':\nimport asyncio\nawait asyncio.sleep(30)" in logged
    assert "run in session 'default' raised CancelledError: Stopped by" in logged
    assert "stopped session 'default'" in logged


async def test_ws_exec_logs_the_outcome_with_its_timing(
    recorder_mock,
    hass: HomeAssistant,
    enable_custom_integrations: None,
    hass_ws_client,
    caplog,
):
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ha_repl_server/exec", "code": "6 * 7"})
    assert (await client.receive_json())["success"]
    assert re.search(r"run in session 'default' returned 42 in \d+\.\d{3}s", caplog.text)


async def test_ws_sql_logs_the_query_and_its_rows(
    recorder_mock,
    hass: HomeAssistant,
    enable_custom_integrations: None,
    hass_ws_client,
    caplog,
):
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({
        "id": 1,
        "type": "ha_repl_server/sql",
        "query": "select 1 as n",
    })
    assert (await client.receive_json())["success"]
    assert "queries:\nselect 1 as n" in caplog.text
    assert re.search(r"query returned 1 rows in \d+\.\d{3}s", caplog.text)


async def test_stop_button_stops_every_session(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({
        "id": 1,
        "type": "ha_repl_server/exec",
        "code": "import asyncio\nawait asyncio.sleep(30)",
    })
    await _until_running(hass)
    (entity_id,) = hass.states.async_entity_ids("button")
    await hass.services.async_call("button", "press", {"entity_id": entity_id}, blocking=True)
    error = (await client.receive_json())["result"]["error"]
    assert error["type"] == "CancelledError"
    assert error["message"].endswith("from the Stop button")


async def test_ws_complete_follows_real_home_assistant_objects(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    hass.states.async_set("sensor.test", "42")
    hass.services.async_register("demo", "ping", lambda call: None)
    client = await hass_ws_client(hass)
    ids = iter(range(1, 20))

    async def labels(source: str) -> list[str]:
        await client.send_json({
            "id": next(ids),
            "type": "ha_repl_server/complete",
            "source": source,
            "cursor": len(source),
        })
        result = (await client.receive_json())["result"]
        return [item["label"] for item in result["items"]]

    assert {"states", "services", "bus", "config"} <= set(await labels("hass."))
    assert "async_set" in await labels("hass.states.async_s")
    # Through get()'s return annotation, State | None, without calling it.
    assert {"entity_id", "attributes", "domain"} <= set(await labels('hass.states.get("sensor.test").'))
    assert await labels('obj["/dem') == ["/demo", "/demo/action", "/demo/action/ping"]
    assert await labels('obj.find("/demo/a') == ["/demo/action", "/demo/action/ping"]
    assert await labels('obj["/nothing') == []


async def test_ws_complete_offers_what_home_assistant_has_inside_strings(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    hass.states.async_set("sensor.test", "42", {"friendly_name": "Test sensor"})
    hass.services.async_register("demo", "ping", lambda call: None)
    hass.services.async_register("demo", "pong", lambda call: None)
    client = await hass_ws_client(hass)
    ids = iter(range(1, 20))

    async def items(source: str) -> dict[str, str]:
        await client.send_json({
            "id": next(ids),
            "type": "ha_repl_server/complete",
            "source": source,
            "cursor": len(source),
        })
        result = (await client.receive_json())["result"]
        return {item["label"]: item["detail"] for item in result["items"]}

    # By parameter name, read from the real signatures.
    assert await items('hass.states.get("sensor.t') == {"sensor.test": "Test sensor"}
    assert "demo" in await items('hass.services.async_call("de')
    assert await items('hass.services.async_call("demo", "') == {
        "ping": "demo",
        "pong": "demo",
    }
    # By keyword and by dict key, whatever the call.
    assert "sensor.test" in await items('hass.services.async_call("demo", "ping", target={"entity_id": "')
    assert "sensor.test" in await items('anything(entity_id="sens')
    # Config entries, with their integration and title.
    entries = await items('hass.config_entries.async_get_entry("')
    assert any(detail.startswith(f"{DOMAIN}: ") for detail in entries.values())


async def test_ws_complete_gives_strings_by_name_for_a_statement_run_locally(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    # For live mode's local statements: no source to follow, just the name
    # a string is given to and what's given alongside it.
    await _setup(hass)
    hass.states.async_set("sensor.test", "42", {"friendly_name": "Test sensor"})
    hass.services.async_register("demo", "ping", lambda call: None)
    client = await hass_ws_client(hass)
    ids = iter(range(1, 20))

    async def strings(name: str, given: dict[str, str] | None = None) -> Any:
        message: dict[str, Any] = {"id": next(ids), "type": "ha_repl_server/complete", "kind": "strings", "name": name}
        if given is not None:
            message["given"] = given
        await client.send_json(message)
        return (await client.receive_json())["result"]["strings"]

    assert {"label": "sensor.test", "kind": "entity", "detail": "Test sensor"} in await strings("entity_id")
    assert await strings("service", {"domain": "demo"}) == [{"label": "ping", "kind": "action", "detail": "demo"}]
    assert await strings("service") is None  # which domain's isn't known
    assert await strings("path") is None


async def test_ws_complete_gives_what_an_import_can_have(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)

    async def answer(msg_id: int, source: str) -> Any:
        await client.send_json({
            "id": msg_id,
            "type": "ha_repl_server/complete",
            "source": source,
            "cursor": len(source),
        })
        return (await client.receive_json())["result"]

    found = await answer(1, "from homeassistant.helpers import entity_reg")
    assert found["resolved"]
    assert [item["label"] for item in found["items"]] == ["entity_registry"]
    # Anything not Home Assistant's own is left to the shell's own Python.
    assert not (await answer(2, "from json import du"))["resolved"]


async def test_ws_complete_answers_while_code_runs_and_sees_its_variables(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({
        "id": 1,
        "type": "ha_repl_server/exec",
        "code": "import asyncio\nmy_states = hass.states\nawait asyncio.sleep(30)",
    })
    await _until_running(hass)
    await client.send_json({
        "id": 2,
        "type": "ha_repl_server/complete",
        "source": "my_states.async_",
        "cursor": 16,
    })
    reply = await client.receive_json()
    assert reply["id"] == 2
    assert reply["result"]["resolved"]
    assert "async_set" in [item["label"] for item in reply["result"]["items"]]
    await client.send_json({"id": 3, "type": "ha_repl_server/cancel"})


@pytest.mark.parametrize(
    ("chosen", "level", "problem"),
    [
        (None, logging.INFO, logging.WARNING),  # unless changed
        ("debug", logging.DEBUG, logging.WARNING),
        ("info", logging.INFO, logging.WARNING),
        ("warning", logging.WARNING, logging.ERROR),
    ],
)
async def test_commands_are_logged_at_the_level_chosen_and_problems_higher(
    recorder_mock,
    hass: HomeAssistant,
    enable_custom_integrations: None,
    hass_ws_client,
    caplog,
    chosen,
    level,
    problem,
):
    caplog.set_level(logging.DEBUG, logger="custom_components.ha_repl_server.commands")
    await _setup(hass, **({} if chosen is None else {"command_log_level": chosen}))
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ha_repl_server/exec", "code": "1"})
    assert (await client.receive_json())["success"]
    await client.send_json({"id": 2, "type": "ha_repl_server/exec", "code": "1/0"})
    assert (await client.receive_json())["success"]
    logged = [
        (r.getMessage(), r.levelno) for r in caplog.records if r.name == "custom_components.ha_repl_server.commands"
    ]
    expected = [
        (" connected", level),
        (" runs in session 'default':\n1", level),
        ("run in session 'default' returned 1 in", level),
        (" runs in session 'default':\n1/0", level),
        ("run in session 'default' raised ZeroDivisionError", problem),
    ]
    assert len(logged) == len(expected)
    for (message, levelno), (part, want) in zip(logged, expected, strict=True):
        assert part in message and levelno == want, (message, levelno)


async def test_ws_complete_gives_the_signature_of_the_call_being_typed(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)

    async def signature_at(msg_id: int, source: str) -> dict | None:
        await client.send_json({
            "id": msg_id,
            "type": "ha_repl_server/complete",
            "kind": "signature",
            "source": source,
            "cursor": len(source),
        })
        return (await client.receive_json())["result"]["signature"]

    found = await signature_at(1, "hass.states.async_set(")
    assert found is not None
    assert found["name"] == "async_set"
    assert [p["name"] for p in found["params"]][:2] == ["entity_id", "new_state"]
    assert await signature_at(2, "hass.states") is None


async def test_ws_complete_finds_the_source_of_a_home_assistant_object(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({
        "id": 1,
        "type": "ha_repl_server/complete",
        "kind": "source",
        "source": "hass.states.async_set",
        "cursor": 21,
    })
    found = (await client.receive_json())["result"]["source"]
    assert found["name"] == "homeassistant.core.StateMachine.async_set"
    assert found["file"].endswith("homeassistant/core.py")
    assert "github.com/home-assistant/core/blob/" in found["url"]
    assert found["url"].endswith(f"/homeassistant/core.py#L{found['line']}")


async def test_ws_complete_describes_without_running(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({
        "id": 1,
        "type": "ha_repl_server/complete",
        "kind": "doc",
        "source": "hass.states.async_set",
        "cursor": 21,
    })
    found = (await client.receive_json())["result"]["doc"]
    assert found["kind"] == "function"
    assert found["type"] == "homeassistant.core.StateMachine.async_set"
    assert found["signature"].startswith("(entity_id: str, new_state: str")
    assert found["doc"]


async def test_every_command_says_when_the_integration_isnt_loaded(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    entry = MockConfigEntry(domain=DOMAIN, data={})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    client = await hass_ws_client(hass)
    commands: list[dict[str, Any]] = [
        {"type": "ha_repl_server/exec", "code": "1"},
        {"type": "ha_repl_server/cancel"},
        {"type": "ha_repl_server/complete", "source": "x", "cursor": 1},
        {"type": "ha_repl_server/reset"},
        {"type": "ha_repl_server/sessions"},
        {"type": "ha_repl_server/sql", "query": "select 1"},
    ]
    for number, command in enumerate(commands, start=1):
        await client.send_json({"id": number, **command})
        response = await client.receive_json()
        assert response["error"]["code"] == "not_loaded", command["type"]


async def test_sessions_are_listed_and_reset(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({"id": 1, "type": "ha_repl_server/exec", "code": "kept = 1"})
    assert (await client.receive_json())["success"]

    await client.send_json({"id": 2, "type": "ha_repl_server/sessions"})
    (session,) = (await client.receive_json())["result"]["sessions"]
    assert session["name"] == "default"
    assert "kept" in session["variables"]
    assert session["types"]["kept"] == "int"
    assert list(session["types"]) and set(session["types"]) == set(session["variables"])

    await client.send_json({"id": 3, "type": "ha_repl_server/reset"})
    assert (await client.receive_json())["result"] == {"reset": True}
    await client.send_json({"id": 4, "type": "ha_repl_server/sessions"})
    assert (await client.receive_json())["result"]["sessions"] == []


async def test_complete_says_when_it_cant_follow_the_expression(
    recorder_mock, hass: HomeAssistant, enable_custom_integrations: None, hass_ws_client
):
    await _setup(hass)
    client = await hass_ws_client(hass)
    await client.send_json({
        "id": 1,
        "type": "ha_repl_server/complete",
        "source": "nothing_here().",
        "cursor": 15,
    })
    assert (await client.receive_json())["result"] == {
        "items": [],
        "replace": 0,
        "incomplete": False,
        "resolved": False,
    }
    # A string given to a name Home Assistant has nothing for
    source = 'anything(colour="'
    await client.send_json({
        "id": 2,
        "type": "ha_repl_server/complete",
        "source": source,
        "cursor": len(source),
    })
    assert (await client.receive_json())["result"]["items"] == []


async def test_a_run_cut_off_by_its_connection_closing_is_logged(
    recorder_mock,
    hass: HomeAssistant,
    enable_custom_integrations: None,
    hass_ws_client,
    caplog,
):
    await _setup(hass)
    client = await hass_ws_client(hass)
    with patch(
        "custom_components.ha_repl_server.session.Session.run",
        side_effect=asyncio.CancelledError,
    ):
        await client.send_json({"id": 1, "type": "ha_repl_server/exec", "code": "1"})
        # Handled off the websocket, which async_block_till_done doesn't wait for
        for _ in range(50):
            if "stopped: connection closed" in caplog.text:
                break
            await asyncio.sleep(0.01)
    assert "stopped: connection closed" in caplog.text


async def test_stop_button_names_who_pressed_it(
    recorder_mock,
    hass: HomeAssistant,
    enable_custom_integrations: None,
    hass_admin_user,
    caplog,
):
    from homeassistant.core import Context

    await _setup(hass)
    (entity_id,) = hass.states.async_entity_ids("button")
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": entity_id},
        blocking=True,
        context=Context(user_id=hass_admin_user.id),
    )
    assert f"{hass_admin_user.name} stopped nothing (none running)" in caplog.text
