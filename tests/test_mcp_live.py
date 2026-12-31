"""Tests for `ha-repl mcp live`, through the MCP SDK's own client. Home
Assistant is a fake with the Live Server's real sessions in it, or for the
find tools the test harness's own: what the tools give, what the look-ups
never do, and what becomes of code that's running and of its session."""

from __future__ import annotations

import ast
import asyncio
import base64
import io
import json
import subprocess
import sys
import textwrap
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import nanoarrow as na
import nanoarrow.ipc
import pytest
from homeassistant.components.light import ColorMode, LightEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from mcp import Client as McpClient

from custom_components.ha_repl_server.complete import describe
from custom_components.ha_repl_server.objtree import ObjTree
from custom_components.ha_repl_server.session import SessionManager
from custom_components.ha_repl_server.shield import Shield, ShieldedHass
from homeassistant_repl import doctor, mcp_live, mcp_server
from homeassistant_repl.api_objtree import ApiObjTree, Cache
from homeassistant_repl.cli import main
from homeassistant_repl.client import HaReplError
from homeassistant_repl.config import Config, Server
from homeassistant_repl.find import find
from homeassistant_repl.mcp_live import LiveHome, build_live, find_code
from tests.ha_testing import MockEntity, setup_test_component_platform
from tests.test_api_objtree import FakeClient

LOOK_UPS = ["doctor", "find_entities", "find_actions", "find_events", "inspect", "sql"]


class Hass:
    """Something for code to run on, that says when it's waiting and stopped."""

    def __init__(self) -> None:
        self.waiting = asyncio.Event()
        self.stopped = False
        self.lamp = "off"

    async def wait(self) -> None:
        self.waiting.set()
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            self.stopped = True
            raise

    async def ignore(self) -> None:
        self.waiting.set()
        while not self.stopped:
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                pass


class HomeAssistantFake:
    def __init__(self) -> None:
        self.hass: Any = Hass()
        self.manager = SessionManager({"hass": self.hass})
        self.tokens: list[str] = []
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.open = 0
        self.sql_error: str | None = None

    def called(self, command: str) -> list[dict[str, Any]]:
        return [payload for name, payload in self.calls if name == f"ha_repl_server/{command}"]

    async def answer(self, type_: str, payload: dict[str, Any]) -> Any:
        self.calls.append((type_, payload))
        payload = dict(payload)
        match type_.removeprefix("ha_repl_server/"):
            case "info":
                return {"version": "1.6.0", "commands": ["complete"]}
            case "sessions":
                return {"sessions": self.manager.describe()}
            case "reset":
                return {"reset": self.manager.reset(payload["session"])}
            case "cancel":
                return {"stopped": self.manager.cancel(payload["session"], "Stopped by a test")}
            case "exec":
                result = await self.manager.get(payload.pop("session")).run(payload.pop("code"), **payload)
                return json.loads(json.dumps(result.as_dict()))
            case "complete" if payload["kind"] == "doc":
                found = describe(payload["source"], self.manager.namespace(payload["session"]))
                return {"doc": found.as_dict() if found else None}
            case "complete":
                return {"source": None}
            case "sql_tables":
                return {"tables": [{"name": "states", "columns": [{"name": "state", "type": "VARCHAR"}]}]}
            case "sql":
                if self.sql_error:
                    raise HaReplError("sql failed", code="sql_error", detail=self.sql_error)
                return {"arrow": _arrow(payload["max_rows"]), "truncated": True}
        raise AssertionError(type_)


def _arrow(rows: int) -> str:
    column = na.c_array(["on"] * rows, na.string())
    struct = na.c_array_from_buffers(na.struct({"state": na.string()}), rows, [None], children=[column])
    out = io.BytesIO()
    with nanoarrow.ipc.StreamWriter.from_writable(out) as writer:
        writer.write_array(struct)
    return base64.b64encode(out.getvalue()).decode()


class Api:
    """In place of the REST client a session has as `hass_api`."""

    def __init__(self, token: str) -> None:
        self.token = token

    async def __aexit__(self, *exc: object) -> None:
        pass


@pytest.fixture
def ha(monkeypatch) -> HomeAssistantFake:
    fake = HomeAssistantFake()

    class Client:
        def __init__(self, url: str, token: str) -> None:
            self.url, self.token, self.reconnects = url, token, 0
            fake.tokens.append(token)

        async def open(self) -> Client:
            fake.open += 1
            return self

        async def close(self) -> None:
            fake.open -= 1

        async def call(self, type_: str, **payload: Any) -> Any:
            return await fake.answer(type_, payload)

        async def send(self, type_: str, **payload: Any) -> None:
            await fake.answer(type_, payload)

    async def api(_url: str, token: str) -> Api:
        return Api(token)

    monkeypatch.setattr(mcp_server, "Client", Client)
    monkeypatch.setattr(doctor, "Client", Client)
    monkeypatch.setattr("homeassistant_repl.repl.hass_api", api)
    return fake


def _home(**options: Any) -> LiveHome:
    return LiveHome("http://ha.example:8123", "secret", Config(), **options)


async def _call(client: McpClient, tool: str, **arguments: Any) -> dict[str, Any]:
    result: Any = await client.call_tool(tool, arguments)
    assert not result.is_error, result.content
    return result.structured_content


async def _refused(client: McpClient, tool: str, **arguments: Any) -> str:
    result: Any = await client.call_tool(tool, arguments)
    assert result.is_error
    return result.content[0].text.removeprefix(f"Error executing tool {tool}: ")


async def test_only_exec_says_it_can_change_things(ha: HomeAssistantFake):
    async with McpClient(build_live(_home())) as client:
        tools = {tool.name: tool.annotations for tool in (await client.list_tools()).tools}
    assert list(tools) == [*LOOK_UPS, "exec"]
    for name, hints in tools.items():
        assert hints is not None
        assert hints.read_only_hint is (name != "exec")
        assert hints.destructive_hint is (name == "exec")
        assert hints.open_world_hint is (name == "exec")
    assert ha.tokens == []  # nor is anything connected to until it's needed


async def test_exec_gives_what_the_command_does(ha: HomeAssistantFake):
    async with McpClient(build_live(_home())) as client:
        result = await _call(client, "exec", code="print('hi')\nhass.lamp = 'on'\n{'lamp': hass.lamp}")
        assert result.pop("duration") >= 0
        assert result == {"stdout": "hi\n", "value": {"lamp": "on"}, "error": None, "truncated": False}
    assert ha.hass.lamp == "on"


async def test_code_that_raises_is_a_result(ha: HomeAssistantFake):
    async with McpClient(build_live(_home())) as client:
        for code in ("1 / 0", "hass.lamp / 0", "raise SystemExit", "import asyncio\nraise asyncio.CancelledError"):
            result = await _call(client, "exec", code=code)
            assert result["error"]["type"] in ("ZeroDivisionError", "TypeError", "SystemExit", "CancelledError")
        assert (await _call(client, "exec", code="1 + 1"))["value"] == 2


async def test_output_is_limited(ha: HomeAssistantFake):
    async with McpClient(build_live(_home())) as client:
        result = await _call(client, "exec", code="'x' * 30_000")
        assert result["value"].endswith("... [10000 more characters]")
        assert result["truncated"] is True
        assert (await _call(client, "exec", code="'x' * 30_000", max_output=30_000))["truncated"] is False


async def test_variables_last_on_both_sides(ha: HomeAssistantFake):
    async with McpClient(build_live(_home())) as client:
        await _call(client, "exec", code="here = object()\nthere = hass")
        assert (await _call(client, "exec", code="there.lamp"))["value"] == "off"
        assert (await _call(client, "exec", code="type(here).__name__"))["value"] == "object"


async def test_a_session_outlasts_an_idle_connection_but_not_the_server(ha: HomeAssistantFake, monkeypatch):
    tokens = iter(["first", "second", "third"])
    monkeypatch.setattr(Server, "resolve_token", lambda self: next(tokens))
    config = Config(servers={"dev": Server("dev", "http://ha.example:8123", token_command="lease")})
    home = LiveHome("dev", None, config, idle=0.02)
    async with McpClient(build_live(home)) as client:
        await _call(client, "exec", code="there = hass\nhere = [hass_api, sql]\nSERVER")
        assert home.runner._live is not None
        api, sql = home.runner._live.local.globals_["here"]
        assert api.token == "first"
        await asyncio.sleep(0.1)
        assert ha.open == 0
        assert (api.token, sql.client) == ("", None)

        assert (await _call(client, "exec", code="there.lamp"))["value"] == "off"
        assert api.token == "second"
        assert sql.client is not None
        assert ha.manager.names == [home.runner.session]
        await asyncio.sleep(0.1)
        assert ha.manager.names == [home.runner.session]
    # Connected to once more, to do it
    assert ha.tokens == ["first", "second", "third"]
    assert ha.manager.names == []
    assert ha.open == 0


async def test_each_server_has_its_own_session_and_leaves_a_named_one(ha: HomeAssistantFake):
    assert _home().runner.session != _home().runner.session
    async with McpClient(build_live(_home(session="mine"))) as client:
        await _call(client, "exec", code="there = hass")
    assert ha.manager.names == ["mine"]


async def test_nothing_is_connected_to_only_to_stop(ha: HomeAssistantFake):
    async with McpClient(build_live(_home())) as client:
        await _call(client, "sql", query="select state from states")
    assert ha.called("reset") == []
    assert len(ha.tokens) == 1


@pytest.fixture
def plugins(tmp_path: Path) -> list[Path]:
    plugin = tmp_path / "10-mine.py"
    plugin.write_text("print('from a plugin')\nruns = globals().get('runs', 0) + 1\nthere = hass\n")
    return [plugin]


async def test_plugins_run_once_and_only_for_exec(ha: HomeAssistantFake, plugins: list[Path], capsys):
    async with McpClient(build_live(_home(plugins=plugins))) as client:
        await _call(client, "inspect", expression="hass.wait")
        await _call(client, "sql", query="select state from states")
        await _call(client, "doctor")
        assert ha.called("exec") == []
        for _ in range(2):
            result = await _call(client, "exec", code="runs")
            assert (result["value"], result["stdout"]) == (1, "")
        assert capsys.readouterr().out == ""


async def test_plugins_run_again_once_what_they_left_is_gone(ha: HomeAssistantFake, plugins: list[Path]):
    home = _home(plugins=plugins, idle=0.02)
    async with McpClient(build_live(home)) as client:
        await _call(client, "exec", code="runs")
        await asyncio.sleep(0.1)
        ha.manager.reset(home.runner.session)  # as Home Assistant restarting does
        assert (await _call(client, "exec", code="there.lamp"))["value"] == "off"
        assert (await _call(client, "exec", code="runs"))["value"] == 2


async def test_cancelling_stops_the_code_in_home_assistant(ha: HomeAssistantFake):
    async with McpClient(build_live(_home())) as client:
        await _call(client, "exec", code="there = hass")
        call = asyncio.create_task(client.call_tool("exec", {"code": "await hass.wait()\nhass.lamp = 'on'"}))
        await ha.hass.waiting.wait()

        # The look-ups aren't held up meanwhile
        assert (await _call(client, "inspect", expression="hass.wait"))["doc"]["name"] == "hass.wait"

        call.cancel()
        with pytest.raises(asyncio.CancelledError):
            await call
        async with asyncio.timeout(2):
            while not ha.hass.stopped:
                await asyncio.sleep(0.01)
        # The session is still there, and what came next never ran
        assert (await _call(client, "exec", code="there.lamp"))["value"] == "off"


async def test_taking_too_long_stops_it_too(ha: HomeAssistantFake):
    async with McpClient(build_live(_home())) as client:
        result = await _call(client, "exec", code="print('before')\nawait hass.wait()\nhass.lamp = 'on'", timeout=0.1)
        assert result["error"]["type"] == "TimeoutError"
        assert result["stdout"] == "before\n"
        assert ha.hass.stopped
        assert ha.hass.lamp == "off"
        local = await _call(client, "exec", code="import asyncio\nawait asyncio.sleep(60)", timeout=0.1)
        assert local["error"]["message"] == "timed out after 0.1s"


async def test_code_that_wont_stop_is_owned_up_to(ha: HomeAssistantFake, monkeypatch):
    monkeypatch.setattr(mcp_live, "STOP_WAIT", 0.1)
    monkeypatch.setattr(mcp_live, "STOP_AGAIN", 0.02)
    home = _home()
    runner = home.runner
    call = asyncio.create_task(runner.run("await hass.ignore()", 0.1, 1000))
    await ha.hass.waiting.wait()
    result = await call
    assert "may still be running" in result["error"]["message"]
    assert len(ha.called("cancel")) > 1
    ha.hass.stopped = True
    ha.manager.cancel(None, "the test is over")
    await home.close()


async def test_stopping_the_server_stops_the_code(ha: HomeAssistantFake):
    home = _home()
    call = asyncio.create_task(home.runner.run("await hass.wait()", 30, 1000))
    await ha.hass.waiting.wait()
    await home.close()
    assert ha.hass.stopped
    assert (await call)["error"]["type"] == "CancelledError"
    assert ha.manager.names == []


async def test_a_refused_exec_never_reaches_home_assistant(ha: HomeAssistantFake):
    # What an agent does when its user says no: nothing is sent. Nor is
    # anything by the arguments being wrong.
    async with McpClient(build_live(_home())) as client:
        await client.list_tools()
        assert "timeout" in await _refused(client, "exec", code="hass.lamp = 'on'", timeout=0)
    assert ha.calls == []


async def test_inspect_and_sql_give_what_the_commands_do(ha: HomeAssistantFake):
    async with McpClient(build_live(_home())) as client:
        found = await _call(client, "inspect", expression="hass.wait")
        assert found["doc"]["signature"] == "() -> None"
        assert await _call(client, "inspect", expression="hass.wait()") == {
            "doc": None,
            "source": None,
            "notes": [
                "Can't be told without running it. Names, attributes and [...] are followed, but calls aren't made."
            ],
        }
        assert not ha.hass.waiting.is_set()

        rows = await _call(client, "sql", query="select state from states")
        assert (rows["columns"], rows["rowcount"], rows["truncated"]) == (["state"], 100, True)
        assert (await _call(client, "sql", query="select state from states", limit=2))["rows"] == [["on"], ["on"]]
        assert ha.called("exec") == []

        ha.sql_error = "no such column: stat"
        assert await _refused(client, "sql", query="select stat from states") == (
            "no such column: stat. Did you mean: 'state'?"
        )
    assert len(ha.tokens) == 1  # a failed query is no reason to connect again


async def test_doctor_looks_at_the_live_server(ha: HomeAssistantFake):
    async with McpClient(build_live(_home())) as client:
        report = await _call(client, "doctor")
    assert {"live server", "hass", "sql"} <= {check["name"] for check in report["checks"]}


@pytest.fixture
async def real(ha: HomeAssistantFake, hass: HomeAssistant) -> HomeAssistant:
    """The harness's Home Assistant behind the fake connection, with one
    entity hidden and one read-only."""
    names = ("vault", "firewall", "lamp")
    switches = [MockEntity(name=name.title(), unique_id=name, entity_id=f"switch.{name}") for name in names]
    setup_test_component_platform(hass, "switch", switches)
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "switch", {"switch": [{"platform": "test"}]})
    await hass.async_block_till_done()
    shed = ar.async_get(hass).async_create("Shed")
    er.async_get(hass).async_update_entity("switch.lamp", area_id=shed.id)
    shown = ShieldedHass(hass, Shield(["switch.vault"], ["switch.firewall"]))
    ha.manager = SessionManager({"obj": ObjTree(shown)})  # with `hass` not exposed
    return hass


async def test_live_entities_are_found_less_the_hidden(ha: HomeAssistantFake, real: HomeAssistant):
    async with McpClient(build_live(_home())) as client:
        found = await _call(client, "find_entities", domain=["switch"])
        assert [thing["entity_id"] for thing in found["found"]] == ["switch.firewall", "switch.lamp"]
        assert (found["total"], found["truncated"]) == (2, False)
        lamp = (await _call(client, "find_entities", area=["Shed"]))["found"]
        state = real.states.get("switch.lamp")
        assert state is not None
        assert lamp == [
            {
                "entity_id": "switch.lamp",
                "path": "/test/switch/lamp",
                "name": "Lamp",
                "state": state.state,
                "unit": None,
                "area": "Shed",
            }
        ]
        assert (await _call(client, "find_entities", path="switch.vault"))["total"] == 0
        assert (await _call(client, "find_entities", limit=1, domain=["switch"]))["truncated"] is True
    assert ha.manager.names == []


async def test_a_change_is_seen_at_once(ha: HomeAssistantFake, real: HomeAssistant):
    async with McpClient(build_live(_home())) as client:
        for state in ("on", "off"):
            real.states.async_set("switch.lamp", state)
            assert (await _call(client, "find_entities", path="switch.lamp"))["found"][0]["state"] == state


async def test_attributes_are_those_api_mode_gives(ha: HomeAssistantFake, real: HomeAssistant):
    # From the state, as a live entity's own are split between several
    # properties, and what it supports isn't in `state_attributes`.
    attributes = {
        "friendly_name": "Lamp",
        "supported_color_modes": [ColorMode.RGBW],
        "supported_features": LightEntityFeature.EFFECT,
        "since": datetime(2026, 12, 31, tzinfo=UTC),
        "effects": {"rainbow"},
        "rgb_color": (1, 2, 3),
        "access_token": "abc",
        "entity_picture": "/api/camera_proxy/camera.door?token=abc",
    }
    real.states.async_set("switch.lamp", "on", attributes)
    async with McpClient(build_live(_home())) as client:
        (lamp,) = (await _call(client, "find_entities", path="switch.lamp", attributes=True))["found"]
        assert "attributes" not in (await _call(client, "find_entities", path="switch.lamp"))["found"][0]
    assert lamp["name"] == "Lamp"
    assert lamp["attributes"] == {
        "supported_color_modes": ["rgbw"],
        "supported_features": 4,
        "since": "2026-12-31T00:00:00+00:00",
        "effects": ["rainbow"],
        "rgb_color": [1, 2, 3],
    }

    # What Home Assistant's API would send for the same state
    state = real.states.get("switch.lamp")
    assert state is not None
    sent = json.loads(state.as_dict_json)
    entry = {"entity_id": "switch.lamp", "platform": "test", "area_id": "shed"}
    answers: dict[str, Any] = {"get_states": [sent], "config/entity_registry/list": [entry]}
    answers |= {f"config/{kind}_registry/list": [] for kind in ("device", "area", "label")}
    cache = Cache(FakeClient(answers), 0, with_actions=False)
    await cache.refresh()
    (as_api,) = find(ApiObjTree(cache), "switch.lamp", attributes=True)["found"]
    assert {**as_api, "area": "Shed"} == lamp


async def test_live_actions_are_found_as_api_mode_does(ha: HomeAssistantFake, real: HomeAssistant):
    async with McpClient(build_live(_home())) as client:
        found = await _call(client, "find_actions", path="switch.turn_on")
        (action,) = found["found"]
        assert (action["action"], action["path"]) == ("switch.turn_on", "/switch/action/turn_on")
        assert action["target"] == {"entity": [{"domain": ["switch"]}]}
        assert action["supports_response"] == "none"
        assert set(action) == {"action", "path", "name", "description", "fields", "target", "supports_response"}
        assert (await _call(client, "find_actions", path=r".*reload_core_config"))["found"][0]["target"] is None


async def test_what_nothing_has_is_noted_without_giving_away_the_hidden(ha: HomeAssistantFake, real: HomeAssistant):
    async with McpClient(build_live(_home())) as client:

        async def notes(tool: str, **arguments: Any) -> list[str]:
            result = await _call(client, tool, **arguments)
            assert set(result) == {"found", "total", "truncated", "notes"}
            return result["notes"]

        assert await notes("find_entities", domain=["switchh", "switch"]) == [
            "no entity has the domain 'switchh'. Did you mean: 'switch'?"
        ]
        assert await notes("find_entities", integration=["test"], domain=["switch"]) == []
        assert (await notes("find_actions", integration=["switchh"]))[0].endswith("Did you mean: 'switch'?")
        assert await notes("find_entities", path="/test/switchh") == [
            "no entity is at '/test/switchh'. Did you mean: '/test/switch'?"
        ]
        assert await notes("find_entities", path="switch.lmap") == [
            "no entity is at 'switch.lmap'. Did you mean: 'switch.lamp'?"
        ]
        # The hidden one is said to be no more there than one that never was
        for path in ("switch.vault", "switch.vualt", "/test/switch/vault", "/test/switch/vualt"):
            assert await notes("find_entities", path=path) == [f"no entity is at {path!r}"]


async def test_mistakes_in_live_mode_are_explained(ha: HomeAssistantFake, real: HomeAssistant):
    async with McpClient(build_live(_home())) as client:
        assert await _refused(client, "find_entities", area=["Shedd"]) == (
            "no such area: 'Shedd'. Did you mean: 'Shed'?"
        )
        assert "not a regular expression" in await _refused(client, "find_entities", path="switch.(")


@pytest.mark.parametrize(
    "text",
    ["'", '"', "'''", '"""', "\\", "\\'", "\n", "\r\n\u2028", "'))\nhass.lamp = 'on'\n((r'", "{hass}", "\x00\ud800"],
)
async def test_arguments_never_become_code(text: str):
    # The code is the same whatever the argument is, but for one string.
    plain, given = (ast.parse(find_code(path=path, limit=1)) for path in ("x", text))
    # look(**json.loads("..."))
    calls: list[Any] = [tree.body[-1] for tree in (plain, given)]
    literals = [call.value.value.keywords[0].value.args[0] for call in calls]
    assert json.loads(literals[1].value) == {"path": text, "limit": 1}
    literals[1].value = literals[0].value
    assert ast.dump(plain) == ast.dump(given)


async def test_arguments_with_quotes_and_newlines_are_looked_for(ha: HomeAssistantFake, real: HomeAssistant):
    nasty = "x'))\nobj.hass.states.async_set('switch.lamp', 'pwned')\n#\"\"\""
    async with McpClient(build_live(_home())) as client:
        assert (await _call(client, "find_entities", domain=[nasty], integration=[nasty]))["total"] == 0
        assert await _refused(client, "find_entities", area=[nasty]) == f"no such area: {nasty!r}"
    state = real.states.get("switch.lamp")
    assert state is not None and state.state != "pwned"


# A server in a process of its own, as an agent starts it, whose Home
# Assistant is only ever asked about sessions.
SERVER = """
import asyncio, sys
from pathlib import Path
from homeassistant_repl import mcp_server, repl
from homeassistant_repl.config import Config
from homeassistant_repl.mcp_live import LiveHome, serve_live

class Client:
    reconnects = 0
    def __init__(self, url, token):
        self.url, self.token = url, token
    async def open(self):
        return self
    async def close(self):
        pass
    async def call(self, type_, **payload):
        print(type_, file=sys.stderr, flush=True)
        return {"sessions": [], "tables": [], "reset": True}

async def no_api(url, token):
    return None

mcp_server.Client = Client
repl.hass_api = no_api
asyncio.run(serve_live(LiveHome("http://ha.example", "t", Config(), plugins=[Path(sys.argv[1])])))
"""


def _start(tmp_path: Path) -> subprocess.Popen[str]:
    plugin = tmp_path / "plugin.py"
    plugin.write_text("import os, sys\nprint('plugin')\nos.write(1, b'raw plugin\\n')\nsys.__stdout__.write('x\\n')\n")
    return subprocess.Popen(
        [sys.executable, "-c", SERVER, str(plugin)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _ask(server: subprocess.Popen[str], id_: int, method: str, **params: Any) -> dict[str, Any]:
    assert server.stdin is not None and server.stdout is not None
    server.stdin.write(json.dumps({"jsonrpc": "2.0", "id": id_, "method": method, "params": params}) + "\n")
    server.stdin.flush()
    answer = json.loads(server.stdout.readline())  # which anything else written there would break
    assert answer["id"] == id_
    return answer["result"]


HELLO = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}


def test_code_cant_break_into_the_protocol(tmp_path: Path):
    code = textwrap.dedent("""\
        import os, subprocess, sys
        print("captured")
        os.write(1, b"raw\\n")
        sys.__stdout__.write("around the capture\\n")
        sys.__stdout__.flush()
        subprocess.run([sys.executable, "-c", "print('child')"])
        [sys.stdin.read(), subprocess.run(["cat"], capture_output=True).stdout.decode()]
        """)
    server = _start(tmp_path)
    with server:
        _ask(server, 1, "initialize", **HELLO)
        result = _ask(server, 2, "tools/call", name="exec", arguments={"code": code})["structuredContent"]
        assert (result["stdout"], result["value"], result["error"]) == ("captured\n", ["", ""], None)
        result = _ask(server, 3, "tools/call", name="exec", arguments={"code": "input('name? ')"})["structuredContent"]
        assert result["error"]["type"] == "EOFError"
        out, _ = server.communicate(timeout=20)
        assert out == ""


@pytest.mark.skipif(sys.platform == "win32", reason="no such signals")
def test_a_signal_resets_the_session_before_leaving(tmp_path: Path):
    server = _start(tmp_path)
    with server:
        _ask(server, 1, "initialize", **HELLO)
        _ask(server, 2, "tools/call", name="exec", arguments={"code": "1"})
        server.terminate()
        assert server.wait(timeout=20) == 0
        assert server.stderr is not None
        assert "ha_repl_server/reset" in server.stderr.read()


@pytest.mark.parametrize(
    ("arguments", "environment", "expected"),
    [
        (["mcp"], None, "api"),
        (["mcp", "api"], None, "api"),
        (["mcp", "live"], None, None),
        (["-s", "mine", "--no-plugins", "mcp", "live"], "theirs", "mine"),
        (["mcp", "live"], "theirs", "theirs"),
    ],
)
def test_the_command_chooses_the_server(monkeypatch, tmp_path, arguments, environment, expected):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "ha-repl").mkdir()
    # Not a session asked for: every agent would have the same one
    (tmp_path / "ha-repl" / "config.toml").write_text('session = "configured"\n')
    (tmp_path / "ha-repl" / "plugins").mkdir()
    (tmp_path / "ha-repl" / "plugins" / "a.py").write_text("")
    if environment:
        monkeypatch.setenv("HASS_SESSION", environment)
    else:
        monkeypatch.delenv("HASS_SESSION", raising=False)
    served: list[Any] = []

    async def serve(home: Any) -> None:
        served.append(home)

    monkeypatch.setattr(mcp_server, "serve", serve)
    monkeypatch.setattr(mcp_live, "serve_live", serve)
    monkeypatch.setattr("sys.argv", ["ha-repl", *arguments])
    with pytest.raises(SystemExit) as exited:
        main()
    assert exited.value.code == 0
    (home,) = served
    if expected == "api":
        assert not isinstance(home, LiveHome)
    else:
        assert home.runner._own is (expected is None)
        assert home.runner.session == expected or home.runner.session.startswith("mcp-")
        assert len(home.runner._plugins) == ("--no-plugins" not in arguments)
