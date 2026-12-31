"""Tests for `ha-repl mcp`, through the MCP SDK's own client, against a fake
Home Assistant: what its tools give, that none of them can change anything,
and how long it holds on to a connection and a token."""

from __future__ import annotations

import asyncio
import copy
import sys
from typing import Any

import pytest
from mcp import Client as McpClient

from homeassistant_repl import doctor, mcp_server
from homeassistant_repl.cli import main
from homeassistant_repl.client import HaReplError
from homeassistant_repl.config import Config, Server
from homeassistant_repl.mcp_server import Home, build
from tests.test_api_objtree import AREA_REGISTRY, DEVICE_REGISTRY, ENTITY_REGISTRY, LABEL_REGISTRY, STATES

RESPONSES: dict[str, Any] = {
    "get_states": STATES,
    "config/entity_registry/list": ENTITY_REGISTRY,
    "config/device_registry/list": DEVICE_REGISTRY,
    "config/area_registry/list": AREA_REGISTRY,
    "config/label_registry/list": LABEL_REGISTRY,
}
ACTIONS: dict[str, Any] = {
    "get_services": {
        "hue": {
            "activate_scene": {
                "name": "Activate scene",
                "description": "Activates a Hue scene",
                "fields": {"transition": {"required": True, "selector": {"number": {}}}},
                "target": {"entity": [{"domain": ["scene"]}]},
            }
        },
        "mqtt": {"dump": {"fields": {}, "response": {"optional": True}}, "reload": {"fields": {}, "target": None}},
    },
    "get_config": {"language": "en"},
    "frontend/get_translations": {"resources": {}},
}


class HomeAssistant:
    """Every connection made to it, and what each was asked."""

    def __init__(self) -> None:
        self.tokens: list[str] = []
        self.calls: list[str] = []
        self.open = 0
        self.failing: HaReplError | None = None


@pytest.fixture
def ha(monkeypatch) -> HomeAssistant:
    fake = HomeAssistant()

    class Client:
        def __init__(self, url: str, token: str) -> None:
            fake.tokens.append(token)
            self.url, self.token = url, token

        async def open(self) -> Client:
            fake.open += 1
            return self

        async def close(self) -> None:
            fake.open -= 1

        async def call(self, type_: str, **payload: Any) -> Any:
            fake.calls.append(type_)
            if fake.failing:
                raise fake.failing
            return copy.deepcopy({**RESPONSES, **ACTIONS}[type_])

    monkeypatch.setattr(mcp_server, "Client", Client)
    monkeypatch.setattr(doctor, "Client", Client)
    return fake


def _home() -> Home:
    return Home("http://ha.example:8123", "secret", Config())


async def _find(client: McpClient, **arguments: Any) -> dict[str, Any]:
    result: Any = await client.call_tool("find_entities", arguments)
    assert not result.is_error, result.content
    return result.structured_content


async def _find_actions(client: McpClient, **arguments: Any) -> dict[str, Any]:
    result: Any = await client.call_tool("find_actions", arguments)
    assert not result.is_error, result.content
    return result.structured_content


async def test_every_tool_only_looks(ha: HomeAssistant):
    async with McpClient(build(_home())) as client:
        tools = (await client.list_tools()).tools
        assert [tool.name for tool in tools] == ["doctor", "find_entities", "find_actions", "find_events"]
        for tool in tools:
            assert tool.annotations is not None
            assert tool.annotations.read_only_hint is True
            assert tool.annotations.destructive_hint is False
        await _find(client)
        await _find_actions(client)
    assert "call_service" not in ha.calls
    assert set(ha.calls) == {*RESPONSES, *ACTIONS}


async def test_entities_are_found(ha: HomeAssistant):
    async with McpClient(build(_home())) as client:
        found = await _find(client, integration=["hue"])
        assert [thing["entity_id"] for thing in found["found"]] == ["light.kitchen_lights", "light.lounge_lamp"]
        assert (await _find(client, area=["Kitchen"], domain=["light"]))["total"] == 1
        assert (await _find(client, limit=1))["truncated"] is True


async def test_attributes_are_given_when_asked_for(ha: HomeAssistant):
    async with McpClient(build(_home())) as client:
        (lights,) = (await _find(client, path="light.kitchen_lights", attributes=True))["found"]
        assert lights["attributes"] == {"brightness": 200}
        assert "attributes" not in (await _find(client, path="light.kitchen_lights"))["found"][0]


async def test_an_action_comes_with_what_it_takes(ha: HomeAssistant):
    async with McpClient(build(_home())) as client:
        found = await _find_actions(client, path="hue.activate_scene")
        assert found["found"] == [
            {
                "action": "hue.activate_scene",
                "path": "/hue/action/activate_scene",
                "name": "Activate scene",
                "description": "Activates a Hue scene",
                "fields": {"transition": {"required": True, "selector": {"number": {}}}},
                "target": {"entity": [{"domain": ["scene"]}]},
                "supports_response": "none",
            }
        ]
        dump, reload = (await _find_actions(client, integration=["mqtt"]))["found"]
        assert (dump["target"], dump["supports_response"]) == (None, "optional")
        assert reload["target"] == {}  # any


async def test_entities_and_actions_are_fetched_apart(ha: HomeAssistant):
    async with McpClient(build(_home())) as client:
        await _find_actions(client)
        await _find_actions(client)
        assert ha.calls == [*ACTIONS, *ACTIONS]
        ha.calls.clear()
        await _find(client)
        assert set(ha.calls) == set(RESPONSES)
        assert len(ha.tokens) == 1


async def test_events_are_found_with_their_listeners(ha: HomeAssistant, monkeypatch):
    asked = []

    async def listeners(url: str, token: str) -> dict[str, int]:
        asked.append((url, token))
        return {"hue_event": 2}

    monkeypatch.setattr(mcp_server, "listeners", listeners)
    async with McpClient(build(_home())) as client:
        result: Any = await client.call_tool("find_events", {"integration": ["hue"]})
        (event,) = result.structured_content["found"]
        assert (event["event_type"], event["listeners"]) == ("hue_event", 2)
        assert asked == [("ws://ha.example:8123/api/websocket", "secret")]

        async def failing(url: str, token: str) -> dict[str, int]:
            raise HaReplError("it's off")

        monkeypatch.setattr(mcp_server, "listeners", failing)
        result = await client.call_tool("find_events", {"integration": ["hue"]})
        assert result.structured_content["found"][0]["listeners"] is None
        assert "it's off" in result.structured_content["notes"][0]
        assert ha.open == 0


async def test_what_nothing_has_is_noted(ha: HomeAssistant):
    async with McpClient(build(_home())) as client:
        found = await _find(client, domain=["lihgt"])
        assert (found["total"], found["notes"]) == (0, ["no entity has the domain 'lihgt'. Did you mean: 'light'?"])
        assert (await _find(client, domain=["light"]))["notes"] == []
        assert (await _find_actions(client, integration=["mqqt"]))["notes"] == [
            "no action is from the integration 'mqqt'. Did you mean: 'mqtt'?"
        ]


async def test_a_mistake_is_explained_to_the_agent(ha: HomeAssistant):
    async with McpClient(build(_home())) as client:
        result: Any = await client.call_tool("find_entities", {"area": ["Kitchn"]})
        assert result.is_error
        assert "Kitchen" in result.content[0].text


async def test_nothing_connects_until_it_is_asked_something(ha: HomeAssistant):
    async with McpClient(build(_home())) as client:
        await client.list_tools()
        assert ha.tokens == []
        await _find(client)
        await _find(client)
        assert len(ha.tokens) == 1
    assert ha.open == 0


async def test_a_change_is_seen_at_once(ha: HomeAssistant, monkeypatch):
    states = copy.deepcopy(STATES)
    actions = copy.deepcopy(ACTIONS["get_services"])
    monkeypatch.setitem(RESPONSES, "get_states", states)
    monkeypatch.setitem(ACTIONS, "get_services", actions)
    async with McpClient(build(_home())) as client:
        assert (await _find(client, path="light.lounge_lamp"))["found"][0]["state"] == "off"
        states[1]["state"] = "on"
        assert (await _find(client, path="light.lounge_lamp"))["found"][0]["state"] == "on"

        assert (await _find_actions(client, integration=["mqtt"]))["total"] == 2
        del actions["mqtt"]["dump"]
        assert (await _find_actions(client, integration=["mqtt"]))["total"] == 1
    assert len(ha.tokens) == 1


async def test_an_idle_connection_is_closed_and_the_token_asked_for_again(ha: HomeAssistant, monkeypatch):
    tokens = iter(["first", "second"])

    def lease(self: Server) -> str:
        if (token := next(tokens, None)) is None:
            raise HaReplError("Server 'dev': token_command gave no token (exit status 1)")
        return token

    monkeypatch.setattr(Server, "resolve_token", lease)
    config = Config(servers={"dev": Server("dev", "http://ha.example:8123", token_command="lease")})
    home = Home("dev", None, config, idle=0.02)
    for expected in (["first"], ["first", "second"]):
        await home.tree()
        assert ha.tokens == expected
        assert ha.open == 1
        await asyncio.sleep(0.1)
        assert ha.open == 0
    with pytest.raises(HaReplError, match="gave no token"):  # the lease has ended
        await home.tree()


async def test_a_failure_starts_again_with_a_new_connection(ha: HomeAssistant):
    home = _home()
    ha.failing = HaReplError("Connection closed")
    with pytest.raises(HaReplError):
        await home.tree()
    assert ha.open == 0
    ha.failing = None
    await home.tree()
    assert len(ha.tokens) == 2
    await home.close()


async def test_doctor_leaves_out_the_live_server(ha: HomeAssistant):
    async with McpClient(build(_home())) as client:
        result: Any = await client.call_tool("doctor")
    report = result.structured_content
    assert report["ok"] is True
    assert [check["name"] for check in report["checks"]] == ["configuration", "server", "connection", "token"]
    assert "secret" not in result.content[0].text


def test_without_the_extra_it_says_what_to_install(monkeypatch, capsys, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.delitem(sys.modules, "homeassistant_repl.mcp_server")
    monkeypatch.setitem(sys.modules, "mcp.server", None)
    monkeypatch.setattr("sys.argv", ["ha-repl", "mcp"])
    with pytest.raises(SystemExit) as exited:
        main()
    assert exited.value.code == 2
    assert "homeassistant-repl[mcp]" in capsys.readouterr().err
