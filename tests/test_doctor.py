"""Tests for `ha-repl doctor`, against a fake server: what it makes of each
thing that can be wrong, and that it never shows a token."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import pytest

from homeassistant_repl import doctor
from homeassistant_repl.cli import main
from homeassistant_repl.client import AUTH_FAILED, HaReplError, _dotenv

SECRET = "very-secret-token"
URL = "http://ha.example:8123"


class Server:
    """What each command answers, or the error it gives."""

    def __init__(self) -> None:
        self.opening: HaReplError | None = None
        self.silent = False
        self.closed = False
        self.asked: list[tuple[str, dict[str, Any]]] = []
        self.answers: dict[str, Any] = {
            "info": {"version": "1.5.0", "commands": []},
            "complete": {"doc": {"name": "hass"}},
            "sql_tables": {"tables": [{}, {}]},
        }


@pytest.fixture(autouse=True)
def server(tmp_path, monkeypatch):
    """A server with nothing wrong, and none of the developer's own setup."""
    fake = Server()

    class Client:
        def __init__(self, url: str, token: str) -> None:
            assert token == SECRET

        async def open(self) -> None:
            if fake.silent:
                await asyncio.sleep(60)
            if fake.opening:
                raise fake.opening

        async def close(self) -> None:
            fake.closed = True

        async def call(self, type_: str, **payload: Any) -> Any:
            command = type_.removeprefix("ha_repl_server/")
            fake.asked.append((command, payload))
            if isinstance(answer := fake.answers[command], HaReplError):
                raise answer
            return answer

    monkeypatch.setattr(doctor, "Client", Client)
    monkeypatch.setattr(doctor, "client_version", lambda: "1.5.0")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    for name in ("HASS_SERVER", "HASS_TOKEN", "SUPERVISOR_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    repo = tmp_path / "repo"
    (repo / ".git").mkdir(parents=True)
    monkeypatch.chdir(repo)
    _dotenv.cache_clear()
    yield fake
    _dotenv.cache_clear()


def found(server: str | None = URL, token: str | None = SECRET) -> dict[str, doctor.Check]:
    checks = doctor.examine(server, token)
    assert SECRET not in json.dumps(doctor.as_dict(checks))
    assert SECRET not in doctor.as_text(checks).plain
    return {check.name: check for check in checks}


def statuses(checks: dict[str, doctor.Check]) -> dict[str, str]:
    return {name: check.status for name, check in checks.items()}


def test_nothing_wrong(server):
    checks = found()
    assert list(checks) == [
        "configuration", "server", "connection", "token", "live server", "versions", "hass", "sql",
    ]  # fmt: skip
    assert set(statuses(checks).values()) == {"ok"}
    assert checks["sql"].message == "switched on, 2 tables"
    assert server.closed


def test_runs_no_code_and_uses_no_session_of_anyones(server):
    found()
    assert [command for command, _ in server.asked] == ["info", "complete", "sql_tables"]
    assert server.asked[1][1] == {"kind": "doc", "session": "ha-repl-doctor", "source": "hass"}


def test_where_the_token_comes_from(monkeypatch, tmp_path):
    assert found()["server"].message.endswith("token from --token")
    monkeypatch.setenv("HASS_TOKEN", SECRET)
    assert found(token=None)["server"].message.endswith("token from $HASS_TOKEN")
    monkeypatch.delenv("HASS_TOKEN")
    Path(".env").write_text(f"HASS_TOKEN={SECRET}\n", encoding="utf-8")
    _dotenv.cache_clear()
    assert found(token=None)["server"].message.endswith("token from HASS_TOKEN in .env")
    config = tmp_path / "config" / "ha-repl" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text(f'[servers.house]\nurl = "{URL}"\ntoken = "{SECRET}"\n')
    config.chmod(0o600)
    checks = found("house", None)
    assert checks["configuration"].message == "1 named server"
    assert checks["server"].message == ("house (ws://ha.example:8123/api/websocket), token from config.toml's `token`")


def test_configuration_problems(tmp_path):
    Path(".ha-repl").mkdir()
    ignored = found()["configuration"]
    assert ignored.status == "warning" and "ha-repl trust" in ignored.message
    assert statuses(found(token=None))["server"] == "failed"
    assert "nowhere" in found("nowhere", None)["server"].message
    config = tmp_path / "config" / "ha-repl" / "config.toml"
    config.parent.mkdir(parents=True)
    config.write_text("not toml")
    assert statuses(found()) == {"configuration": "failed"}


def test_home_assistant_not_reached(server, monkeypatch):
    server.opening = HaReplError("Cannot connect")
    assert statuses(found()) == {"configuration": "ok", "server": "ok", "connection": "failed"}
    server.silent = True
    monkeypatch.setattr(doctor, "WAIT", 0.01)
    assert "no answer" in found()["connection"].message


def test_a_token_not_accepted(server):
    server.opening = HaReplError("Authentication failed: Invalid", code=AUTH_FAILED)
    checks = found()
    assert checks["connection"].status == "ok"
    assert checks["token"].status == "failed"
    assert "--token" in checks["token"].hint
    assert "live server" not in checks


@pytest.mark.parametrize(
    ("code", "says"),
    [("unknown_command", "not installed"), ("unauthorized", "administrator"), ("other", "went wrong")],
)
def test_no_live_server_to_use(server, code, says):
    server.answers["info"] = HaReplError("went wrong", code=code)
    checks = found()
    assert checks["live server"].status == "failed"
    assert says in checks["live server"].message
    assert "hass" not in checks


def test_different_versions_are_a_warning(server):
    server.answers["info"]["version"] = "1.4.0"
    checks = found()
    assert checks["versions"].status == "warning"
    assert "client v1.5.0, Live Server v1.4.0" in checks["versions"].message


def test_an_integration_not_loaded(server):
    server.answers["complete"] = HaReplError("not loaded", code="not_loaded")
    checks = found()
    assert checks["hass"].status == "failed"
    assert "sql" not in checks


def test_switched_off_is_a_warning_and_broken_is_not(server):
    server.answers["complete"] = {"doc": None}
    server.answers["sql_tables"] = HaReplError("off", code="sql_disabled")
    checks = found()
    assert checks["hass"].status == checks["sql"].status == "warning"
    assert doctor.passed(list(checks.values()))
    server.answers["sql_tables"] = HaReplError("x failed: why", code="sql_unavailable", detail="why")
    checks = found()
    assert (checks["sql"].status, checks["sql"].message) == ("failed", "why")


def test_a_server_too_old_to_say_about_hass(server):
    server.answers["complete"] = HaReplError("no such command", code="unknown_command")
    assert "can't tell" in found()["hass"].message


def test_command_line(server, monkeypatch, capsys):
    def run(*flags: str) -> tuple[int, str]:
        monkeypatch.setattr("sys.argv", ["ha-repl", "--server", URL, "--token", SECRET, *flags, "doctor"])
        with pytest.raises(SystemExit) as exited:
            main()
        assert isinstance(exited.value.code, int)
        return exited.value.code, capsys.readouterr().out

    status, out = run("--json")
    assert status == 0
    assert json.loads(out)["ok"] is True
    server.answers["info"] = HaReplError("no", code="unknown_command")
    status, out = run("--json")
    assert status == 1
    assert json.loads(out)["checks"][-1]["name"] == "live server"
    status, out = run()
    assert status == 1
    assert "See https://" in out
