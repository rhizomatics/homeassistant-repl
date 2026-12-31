"""Tests for print_result() - how an exec result from the server is shown -
and `ha-repl inspect`, against a fake server."""

from __future__ import annotations

import argparse
import json
from typing import Any

import pytest

from homeassistant_repl.cli import _exec, _format_sessions, _inspect, _parser, limit_output, main, print_result


def _base_result(**overrides) -> dict:
    base = {
        "stdout": "",
        "value": None,
        "error": None,
        "duration": 0.0,
        "truncated": False,
    }
    base.update(overrides)
    return base


def test_print_result_prints_value(capsys):
    print_result(_base_result(value="42"))

    assert capsys.readouterr().out == "42\n"


def test_print_result_shows_a_sql_result_as_its_repr_not_a_table(capsys):
    result = _base_result(value="<SqlResult 2 rows x 2 cols [a, b]>")

    print_result(result)

    assert capsys.readouterr().out == "<SqlResult 2 rows x 2 cols [a, b]>\n"


def test_print_result_pretty_prints_a_value_sent_as_a_tree(capsys):
    tree = {"t": "dict", "v": [["a", {"t": "repr", "r": "<state sun.sun=above>"}]]}

    print_result(_base_result(value="ignored", value_tree=tree))

    assert capsys.readouterr().out == "{'a': <state sun.sun=above>}\n"


def test_print_result_draws_a_traceback_from_the_frames_sent(capsys):
    error = {
        "type": "ZeroDivisionError",
        "message": "division by zero",
        "traceback": "plain text, unused\n",
        "stacks": [
            {
                "type": "ZeroDivisionError",
                "message": "division by zero",
                "is_cause": False,
                "notes": [],
                "hidden": 0,
                "frames": [
                    {
                        "file": "/usr/src/homeassistant/homeassistant/core.py",
                        "line": 12,
                        "name": "boom",
                        "first": 11,
                        "source": ["def boom():\n", "    return 1 / 0\n"],
                        "position": [12, 11, 12, 16],
                    }
                ],
            }
        ],
    }

    print_result(_base_result(error=error))

    err = capsys.readouterr().err
    assert "core.py:12 in boom" in err
    assert "12 " in err and "return 1 / 0" in err
    assert "ZeroDivisionError: division by zero" in err
    assert "plain text" not in err


def test_print_result_falls_back_to_the_plain_traceback(capsys):
    error = {"type": "SyntaxError", "message": "m", "traceback": "SyntaxError: m\n"}

    print_result(_base_result(error=error))

    assert capsys.readouterr().err == "SyntaxError: m\n"


class _InspectClient:
    """Enough of a live server for `ha-repl inspect`."""

    url = "ws://example/api/websocket"
    token = "token"

    async def call(self, type_: str, **payload: Any) -> Any:
        if type_ == "ha_repl_server/sessions":
            return {"sessions": []}
        if type_ == "ha_repl_server/info":
            return {"version": "0.14.0", "commands": ["complete"]}
        if type_ == "ha_repl_server/sql_tables":
            return {"tables": []}
        assert type_ == "ha_repl_server/complete"
        if payload["kind"] == "doc":
            return {
                "doc": {
                    "name": payload["source"],
                    "kind": "function",
                    "type": "homeassistant.core.StateMachine.async_set",
                    "signature": "(entity_id: str) -> None",
                    "doc": "Set the state of an entity.",
                }
            }
        return {
            "source": {
                "name": "homeassistant.core.StateMachine.async_set",
                "file": "/usr/src/homeassistant/homeassistant/core.py",
                "line": 1,
                "url": "https://github.com/home-assistant/core/blob/2026.11.0b0/homeassistant/core.py#L1",
            }
        }


@pytest.fixture(autouse=True)
def _no_rest_client(monkeypatch):
    """A live session's `hass_api` is a REST client, never needed here."""

    async def no_client(url: str, token: str) -> None:
        return None

    monkeypatch.setattr("homeassistant_repl.repl.hass_api", no_client)


def _inspect_args(**overrides) -> argparse.Namespace:
    return argparse.Namespace(**{
        "session": "default",
        "auto_await": True,
        "server_name": None,
        "plugins": [],
        "json": False,
        "expression": "hass.states.async_set",
        "source": False,
        **overrides,
    })


async def test_inspect_describes_and_with_source_says_where(capsys):
    assert await _inspect(_InspectClient(), _inspect_args(source=True)) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    out = capsys.readouterr().out
    assert "hass.states.async_set(entity_id: str) -> None" in out
    assert "Set the state of an entity." in out
    assert "blob/2026.11.0b0/homeassistant/core.py#L1" in out


async def test_inspect_json_has_both(capsys):
    assert await _inspect(_InspectClient(), _inspect_args(json=True)) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    result = json.loads(capsys.readouterr().out)
    assert result["doc"]["signature"] == "(entity_id: str) -> None"
    assert result["source"]["line"] == 1


async def test_inspect_something_unknown_fails(capsys):
    args = _inspect_args(expression="nothing_here")
    assert await _inspect(_InspectClient(), args) == 1  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    assert "can't tell" in capsys.readouterr().err


def _exec_result(**overrides) -> dict[str, Any]:
    return {"stdout": "", "value": None, "error": None, "duration": 0.0, "truncated": False, **overrides}


def test_output_within_the_limit_is_untouched():
    result = _exec_result(stdout="abc", value={"a": [1, 2]}, error={"type": "E", "message": "m", "traceback": "t"})
    assert limit_output(result, 20) == result
    truncated = _exec_result(truncated=True)  # by the server
    assert limit_output(truncated, 20)["truncated"] is True


def test_output_over_the_limit_is_cut_and_says_so():
    result = _exec_result(stdout="abcdef", value="uvwxyz")
    limited = limit_output(result, 4)
    assert limited["stdout"] == "abcd... [2 more characters]"
    assert limited["value"] == "uvwx... [2 more characters]"
    assert limited["truncated"] is True
    assert result["stdout"] == "abcdef"


def test_data_over_the_limit_becomes_the_start_of_its_json():
    limited = limit_output(_exec_result(value={"rows": list(range(100))}), 12)
    assert limited["value"].startswith('{"rows": [0,... [')
    assert limited["truncated"] is True


def test_a_traceback_over_the_limit_keeps_its_end():
    error = {"type": "KeyError", "message": "'x'", "traceback": "Traceback...\nKeyError: 'x'"}
    limited = limit_output(_exec_result(error=error), 13)
    assert limited["error"]["traceback"] == "[13 characters left out] ...KeyError: 'x'"
    assert limited["error"]["type"] == "KeyError"
    assert limited["truncated"] is True


def test_each_note_over_the_limit_is_cut():
    error = {"type": "E", "message": "m", "notes": ["abcdef", "abc"], "traceback": "t"}
    limited = limit_output(_exec_result(error=error), 4)
    assert limited["error"]["notes"] == ["abcd... [2 more characters]", "abc"]
    assert limited["truncated"] is True


def test_max_output_has_to_be_a_positive_number(capsys):
    assert _parser().parse_args(["exec", "--max-output", "10", "1"]).max_output == 10
    for wrong in ("0", "-1", "many"):
        with pytest.raises(SystemExit):
            _parser().parse_args(["exec", f"--max-output={wrong}", "1"])
        assert "must be a whole number, 1 or more" in capsys.readouterr().err


def test_max_output_needs_json(monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["ha-repl", "exec", "--max-output", "10", "1"])
    with pytest.raises(SystemExit) as exited:
        main()
    assert exited.value.code == 2
    assert "--max-output needs --json" in capsys.readouterr().err


async def test_exec_limits_its_json(capsys):
    args = _parser().parse_args(["--json", "exec", "--max-output", "3", "print('abcdef'); 'x' * 5"])
    args.session, args.auto_await, args.plugins, args.server_name = "default", True, [], None
    assert await _exec(_InspectClient(), args) == 0  # type: ignore[arg-type]  # ty: ignore[invalid-argument-type]
    result = json.loads(capsys.readouterr().out)
    assert result["stdout"].startswith("abc... [")
    assert result["value"] == "xxx... [2 more characters]"
    assert result["truncated"] is True


def test_sessions_give_the_types_a_server_knows():
    session = {"name": "s", "executions": 2, "variables": ["a", "b"]}
    assert _format_sessions([session]) == "s: 2 runs, vars: a, b"
    assert _format_sessions([{**session, "types": {"a": "int", "b": "State"}}]) == "s: 2 runs, vars: a (int), b (State)"
