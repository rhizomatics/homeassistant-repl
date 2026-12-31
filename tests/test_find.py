"""Tests for `ha-repl find` and `ha-repl sql`, against fake servers."""

from __future__ import annotations

import base64
import copy
import io
import json
from typing import Any

import nanoarrow as na
import pytest
from nanoarrow.ipc import StreamWriter

from homeassistant_repl.api_objtree import ApiObjTree, Cache
from homeassistant_repl.cli import _find, _parser, _sql
from homeassistant_repl.client import HaReplError
from homeassistant_repl.find import as_text, find, notes_on, without_secrets
from tests.test_api_objtree import AREA_REGISTRY, DEVICE_REGISTRY, ENTITY_REGISTRY, LABEL_REGISTRY, STATES, FakeClient

RESPONSES = {
    "get_states": STATES,
    "config/entity_registry/list": ENTITY_REGISTRY,
    "config/device_registry/list": DEVICE_REGISTRY,
    "config/area_registry/list": AREA_REGISTRY,
    "config/label_registry/list": LABEL_REGISTRY,
}
SERVICES = {"hue": {"activate_scene": {"name": "Activate scene", "description": "Activates a Hue scene", "fields": {}}}}


def _client() -> FakeClient:
    return FakeClient({**copy.deepcopy(RESPONSES), "get_services": SERVICES, "get_config": {"language": "en"}})


async def _tree() -> ApiObjTree:
    cache = Cache(_client(), 30)
    await cache.refresh()
    return ApiObjTree(cache)


async def test_an_entity_is_described():
    result = find(await _tree(), "light.lounge_lamp")
    assert result == {
        "found": [
            {
                "entity_id": "light.lounge_lamp",
                "path": "/hue/light/lounge_lamp",
                "name": None,
                "state": "off",
                "unit": None,
                "area": "Lounge",
            }
        ],
        "total": 1,
        "truncated": False,
        "notes": [],
    }


async def test_attributes_come_when_asked_for():
    tree = await _tree()
    (lights,) = find(tree, "light.kitchen_lights", attributes=True)["found"]
    assert lights["attributes"] == {"brightness": 200}  # its name being there already
    assert "attributes" not in find(tree, "light.kitchen_lights")["found"][0]
    assert "attributes" not in find(tree, "hue.activate_scene", attributes=True)["found"][0]


@pytest.mark.parametrize(
    "secret",
    [
        {"access_token": "abc"},
        {"entity_picture": "/api/camera_proxy/camera.door?token=abc"},
        {"entity_picture_local": "/api/media_player_proxy/media_player.tv?token=abc&cache=1"},
        {"video_url": "https://example.com/recording.mp4"},
        {"vpn_url": "https://example.com/abc"},
        {"code": "1234"},
        {"wifi_password": "abc"},
        {"stream": "rtsp://user:abc@camera.example/1"},
        {"still": "/api/image?authSig=abc"},
        {"links": ["https://example.com/?access_token=abc"]},
    ],
)
def test_credentials_are_left_out_of_attributes(secret: dict[str, Any]):
    kept = {"brand": "Acme", "code_format": "number", "tokens": 3, "link": "https://example.com/?page=2"}
    cleaned = without_secrets({**kept, **secret, "nested": {**secret, "a": 1}})
    assert "abc" not in str(cleaned) and "1234" not in str(cleaned)
    assert {**cleaned, "links": None, "nested": None} == {**kept, "links": None, "nested": None}
    assert cleaned["nested"]["a"] == 1


async def test_actions_are_found_unless_only_entities_are_wanted():
    tree = await _tree()
    everything = find(tree, platform="hue")
    assert {"action": "hue.activate_scene", "path": "/hue/action/activate_scene"}.items() <= everything["found"][
        0
    ].items()
    entities = find(tree, platform="hue", object_type="entity")
    assert [thing["entity_id"] for thing in entities["found"]] == ["light.kitchen_lights", "light.lounge_lamp"]


async def test_a_limit_says_what_it_left_out():
    result = find(await _tree(), object_type="entity", limit=1)
    assert len(result["found"]) == 1
    assert result["total"] > 1
    assert result["truncated"] is True
    assert f"... {result['total'] - 1} more" in as_text(result)


@pytest.mark.parametrize(
    ("asked", "notes"),
    [
        ({"domain": "lihgt"}, ["no entity has the domain 'lihgt'. Did you mean: 'light'?"]),
        (
            {"domain": ["light", "vacuum"]},
            ["no entity has the domain 'vacuum'. There are only: light, media_player, sensor"],
        ),
        ({"platform": ["hue", "deom"]}, ["no entity is from the integration 'deom'. Did you mean: 'demo'?"]),
        ({"platform": "hue", "object_type": "action"}, []),
        (
            {"platform": "demo", "object_type": "action"},  # which has entities, but no actions
            ["no action is from the integration 'demo'. There are only: hue"],
        ),
        (
            {"platform": "zha", "object_type": None},
            ["no entity or action is from the integration 'zha'. There are only: alexa_devices, demo, hue"],
        ),
        ({"path": "/hue/lihgt"}, ["no entity is at '/hue/lihgt'. Did you mean: '/hue/light'?"]),
        (
            {"path": "light.kichen_lights"},
            ["no entity is at 'light.kichen_lights'. Did you mean: 'light.kitchen_lights'?"],
        ),
        (
            {"path": "/demo/light/lounge_lamp"},
            ["no entity is at '/demo/light/lounge_lamp'. 'light.lounge_lamp' is at '/hue/light/lounge_lamp'"],
        ),
        (
            {"path": "hue.activate_scenes", "object_type": "action"},
            ["no action is at 'hue.activate_scenes'. Did you mean: 'hue.activate_scene'?"],
        ),
        # True answers, with nothing mistyped
        ({"path": "light.x.*"}, []),
        ({"path": "light.kitchen_lights", "domain": "sensor"}, []),
        ({"domain": "sensor", "platform": "hue"}, []),
    ],
)
async def test_what_nothing_has_is_noted(asked: dict[str, Any], notes: list[str]):
    arguments: dict[str, Any] = {"object_type": "entity", **asked}
    result = find(await _tree(), **arguments)
    assert result["notes"] == notes
    if asked.get("domain") == ["light", "vacuum"]:
        assert result["total"] == 2  # which the other still finds


async def test_only_a_few_are_listed_in_a_note():
    known = [f"/owner{n}/light/x" for n in range(11)]
    assert notes_on("/", known, "entity", lost=False, platform="zzz") == ["no entity is from the integration 'zzz'"]
    assert notes_on("/", [], "action", lost=False, platform="zzz") == ["no action is from the integration 'zzz'"]


async def test_notes_go_to_standard_error(capsys):
    assert await _find(_client(), _args("find", "--domain", "lihgt")) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    out, err = capsys.readouterr()
    assert out == "nothing found\n"
    assert err == "ha-repl: no entity or action has the domain 'lihgt'. Did you mean: 'light'?\n"
    assert await _find(_client(), _args("--json", "find", "--domain", "lihgt")) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    out, err = capsys.readouterr()
    assert len(json.loads(out)["notes"]) == 1
    assert err == ""


async def test_a_filter_that_cannot_be_right_is_explained():
    tree = await _tree()
    with pytest.raises(HaReplError, match=r"Kitchn.*Kitchen"):
        find(tree, area="Kitchn")
    with pytest.raises(HaReplError, match="not a regular expression"):
        find(tree, "light.(")


async def test_nothing_found_is_said():
    assert as_text(find(await _tree(), domain="vacuum")) == "nothing found"


def _args(*argv: str) -> Any:
    args = _parser().parse_args(argv)
    args.ttl = 30.0
    return args


async def test_find_prints_a_line_each(capsys):
    assert await _find(_client(), _args("find", "--platform", "hue")) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    assert capsys.readouterr().out.splitlines() == [
        "hue.activate_scene  (action)  Activate scene",
        "light.kitchen_lights  on  Kitchen Lights",
        "light.lounge_lamp  off",
    ]


async def test_find_prints_attributes_under_their_entity(capsys):
    args = _args("find", "light.kitchen_lights", "--attributes")
    assert await _find(_client(), args) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    assert capsys.readouterr().out.splitlines() == [
        "light.kitchen_lights  on  Kitchen Lights",
        "    brightness: 200",
    ]


async def test_find_takes_a_filter_more_than_once(capsys):
    args = _args("--json", "find", "--domain", "sensor", "--domain", "media_player")
    assert await _find(_client(), args) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    found = json.loads(capsys.readouterr().out)["found"]
    assert [thing["entity_id"] for thing in found] == ["media_player.kitchen_show", "sensor.outside_temp"]


def _arrow() -> str:
    """Two rows of one column, as the Live Server sends them."""
    numbers = na.c_array([1, 2], na.int64())
    batch = na.c_array_from_buffers(na.struct({"n": na.int64()}), length=2, buffers=[], children=[numbers])
    data = io.BytesIO()
    with StreamWriter.from_writable(data) as writer:
        writer.write_stream(na.Array(batch))
    return base64.b64encode(data.getvalue()).decode()


class SqlClient:
    def __init__(self, error: HaReplError | None = None) -> None:
        self.error = error
        self.sent: list[tuple[str, dict[str, Any]]] = []

    async def call(self, type_: str, **payload: Any) -> Any:
        self.sent.append((type_, payload))
        if type_ == "ha_repl_server/sql_tables":
            return {"tables": [{"name": "states", "columns": [{"name": "state", "type": "TEXT"}]}]}
        if self.error:
            raise self.error
        return {"arrow": _arrow(), "truncated": True}


async def test_actions_are_not_asked_for_if_only_entities_are_wanted(capsys):
    client = _client()
    assert await _find(client, _args("find", "--type", "entity")) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    assert "get_services" not in client.calls


async def test_sql_runs_the_query_and_nothing_else(capsys):
    client = SqlClient()
    assert await _sql(client, _args("--json", "sql", "--max-rows", "2", "select n")) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    assert json.loads(capsys.readouterr().out) == {
        "columns": ["n"],
        "rows": [[1], [2]],
        "rowcount": 2,
        "truncated": True,
    }
    assert client.sent == [
        ("ha_repl_server/sql_tables", {}),
        ("ha_repl_server/sql", {"query": "select n", "max_rows": 2}),
    ]


async def test_sql_shows_a_table_and_reads_a_query_from_stdin(capsys, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO("select n"))
    client = SqlClient()
    assert await _sql(client, _args("sql", "-")) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    assert client.sent[1][1]["query"] == "select n"
    assert "2rows(truncated)" in "".join(capsys.readouterr().out.split())  # wrapped to a narrow table


@pytest.mark.parametrize("as_json", [True, False])
async def test_a_failed_query_exits_1_with_its_hint(capsys, as_json: bool):
    client = SqlClient(HaReplError("sql failed", code="sql_error", detail="no such table: stats"))
    args = _args(*(["--json"] if as_json else []), "sql", "select * from stats")
    assert await _sql(client, args) == 1  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    captured = capsys.readouterr()
    if as_json:
        error = json.loads(captured.out)["error"]
        assert (error["type"], error["message"]) == ("SqlError", "no such table: stats")
        assert "states" in error["notes"][0]
    else:
        assert "no such table: stats" in captured.err
        assert "states" in captured.err
