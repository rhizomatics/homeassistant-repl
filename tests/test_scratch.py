"""`ha-repl scratch`: the client's half with Home Assistant stood in for, the runner with a real process,
and, if HA_REPL_SCRATCH is set, all of it with a real Home Assistant."""

from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self

import niquests
import pytest

from homeassistant_repl import scratch, scratch_runner
from homeassistant_repl.cli import main
from homeassistant_repl.client import CONNECTION_LOST, HaReplError
from homeassistant_repl.config import Config, Server, resolve_connection, token_source
from homeassistant_repl.doctor import examine

REPO = Path(__file__).parent.parent
REAL = os.environ.get("HA_REPL_SCRATCH")

# Stands in for the homeassistant package: says it's running, and stops with the status it's told to
FAKE = """
import pathlib, sys, time
config = pathlib.Path(sys.argv[sys.argv.index("--config") + 1])
print("fake Home Assistant", flush=True)
while True:
    status = config / "exit"
    if status.exists():
        code = int(status.read_text())
        status.unlink()
        sys.exit(code)
    time.sleep(0.05)
"""


@pytest.fixture(autouse=True)
def project(tmp_path, monkeypatch) -> Path:
    for name in ("STATE", "CACHE", "CONFIG"):
        monkeypatch.setenv(f"XDG_{name}_HOME", str(tmp_path / name.lower()))
    (tmp_path / "project" / ".git").mkdir(parents=True)
    monkeypatch.chdir(tmp_path / "project")
    return tmp_path / "project"


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """A Home Assistant that installs at once and answers as soon as it runs."""
    package = tmp_path / "fake" / "homeassistant"
    package.mkdir(parents=True)
    (package / "__init__.py").touch()
    (package / "__main__.py").write_text(FAKE)

    def install(directory: Path, *_: Any) -> None:
        (directory / "config").mkdir()
        python = directory / "venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        # A script, as a link to this Python would lose its own packages' place
        python.write_text(f'#!/bin/sh\nPYTHONPATH="{package.parent}" exec "{sys.executable}" "$@"\n')
        python.chmod(0o755)

    async def onboard(url: str, password: str) -> str:
        return "a-token"

    async def ready(url: str, token: str) -> dict[str, Any]:
        assert token == "a-token"
        return {"version": "2026.12.3", "live_server": "1.7.0", "demo_failed": True}

    monkeypatch.setattr(scratch, "_install", install)
    monkeypatch.setattr(scratch, "_free_port", lambda: 18123)
    monkeypatch.setattr(scratch, "_answers", lambda url: (scratch._directory() / "launches").exists())
    monkeypatch.setattr(scratch, "_onboard", onboard)
    monkeypatch.setattr(scratch, "_ready", ready)
    monkeypatch.setattr(scratch, "POLL", 0.02)
    yield
    scratch.stop()


def component(directory: Path, domain: str = "mything", **manifest: Any) -> Path:
    path = directory / "custom_components" / domain
    path.mkdir(parents=True)
    (path / "manifest.json").write_text(json.dumps({"domain": domain, **manifest}))
    return path


def run(monkeypatch, *argv: str) -> object:
    monkeypatch.setattr(sys, "argv", ["ha-repl", *argv])
    with pytest.raises(SystemExit) as exit_:
        main()
    return exit_.value.code


# --- Starting, using and stopping one ---------------------------------------------------------------


def test_from_start_to_stop(fake, project, monkeypatch, capsys):
    path = component(project)

    assert run(monkeypatch, "--json", "scratch", "start", "--component", str(path)) == 0
    out, err = capsys.readouterr()
    started = json.loads(out)
    assert "the demo devices didn't all load" in err

    assert started["running"] is True
    assert started["url"] == "http://127.0.0.1:18123"
    assert started["components"] == {"mything": str(path)}
    # Neither is for showing: a coding agent reads this
    found = scratch.running()
    assert found is not None
    assert found.token not in out
    assert found.password not in out
    assert found.password not in repr(found)

    directory = Path(found.directory)
    assert directory.stat().st_mode & 0o777 == 0o700
    assert (directory / "state.json").stat().st_mode & 0o777 == 0o600
    configuration = (directory / "config" / "configuration.yaml").read_text()
    assert "server_host: 127.0.0.1" in configuration
    assert "custom_components.mything: debug" in configuration

    assert run(monkeypatch, "scratch", "status") == 0
    assert "--server scratch" in capsys.readouterr().out
    assert run(monkeypatch, "--json", "servers") == 0
    assert json.loads(capsys.readouterr().out)["servers"][0]["name"] == "scratch"

    assert run(monkeypatch, "scratch", "stop") == 0
    assert not directory.exists()
    # What it was linked to is still there
    assert (path / "manifest.json").exists()
    assert scratch.running() is None
    assert run(monkeypatch, "scratch", "status") == 1
    assert run(monkeypatch, "scratch", "stop") == 0
    assert "wasn't one" in capsys.readouterr().out


def test_starting_again_gives_it_its_hours_again(fake, project):
    path = component(project)
    first = scratch.start(components=[str(path)], hours=1)
    before = first.expires

    again = scratch.start(hours=2)

    assert again.url == first.url
    assert again.expires > before + 3000


def test_starting_again_with_something_else_is_refused(fake, project):
    scratch.start()

    with pytest.raises(HaReplError, match=r"without --component .*mything, --ha-version 2026\.11\.0"):
        scratch.start(components=[str(component(project))], ha_version="2026.11.0")


def test_restart_runs_it_again(fake):
    found = scratch.start()

    scratch.restart()

    assert (Path(found.directory) / "launches").read_text() == "2"


def test_restart_and_named_server_say_how_to_start_one():
    with pytest.raises(HaReplError, match="ha-repl scratch start"):
        scratch.restart()
    with pytest.raises(HaReplError, match="ha-repl scratch start"):
        resolve_connection("scratch", None, Config())


def test_one_that_stopped_by_itself_leaves_its_log(fake):
    found = scratch.start()
    directory = Path(found.directory)

    (directory / "config" / "exit").write_text("1")
    while scratch._locked(directory):
        time.sleep(0.02)

    assert scratch.running() is None
    assert "stopped by itself" in scratch.not_running()
    assert "fake Home Assistant" in scratch.not_running()
    assert scratch.stop() is True
    assert not directory.exists()


def test_a_start_that_fails_leaves_nothing_behind(fake, monkeypatch):
    async def broken(url: str, token: str) -> None:
        raise HaReplError("Home Assistant is in recovery mode")

    monkeypatch.setattr(scratch, "_ready", broken)

    with pytest.raises(HaReplError, match="recovery mode"):
        scratch.start()

    assert not scratch._directory().exists()


def test_an_install_that_fails_leaves_nothing_behind(monkeypatch):
    monkeypatch.setattr(scratch, "_free_port", lambda: 18123)
    monkeypatch.setattr(scratch.shutil, "which", lambda name: None)

    with pytest.raises(HaReplError, match="needs uv"):
        scratch.start()

    assert not scratch._directory().exists()


def test_waiting_gives_up_when_it_stops_or_takes_too_long(tmp_path, monkeypatch):
    monkeypatch.setattr(scratch, "POLL", 0)
    (tmp_path / "home-assistant.log").write_text("what went wrong")
    with pytest.raises(HaReplError, match=r"stopped before it could answer[\s\S]*what went wrong"):
        scratch._until(lambda: None, tmp_path, "answer")

    monkeypatch.setattr(scratch, "_locked", lambda directory: True)
    with pytest.raises(HaReplError, match="didn't answer in 0s"):
        scratch._until(lambda: None, tmp_path, "answer", 0)


def test_one_still_being_installed_is_left_alone():
    directory = scratch._directory()
    directory.mkdir(parents=True)
    lock = scratch._take_lock(directory)
    assert lock is not None
    try:
        assert "still starting" in scratch.not_running()
        with pytest.raises(HaReplError, match="still being installed"):
            scratch.stop()
        assert scratch._take_lock(directory) is None
        scratch._sweep()
        assert directory.exists()
    finally:
        os.close(lock)

    scratch._sweep()
    assert not directory.exists()


def test_a_runner_that_was_killed_is_cleaned_up_after(fake):
    found = scratch.start()
    directory = Path(found.directory)
    runner = scratch._number(directory / "runner.pid")

    os.kill(runner, signal.SIGKILL)
    os.waitpid(runner, 0)
    # Home Assistant itself still is
    assert scratch._locked(directory)

    assert scratch.stop() is True
    assert not directory.exists()


def test_not_on_windows(monkeypatch):
    monkeypatch.setattr(scratch.os, "name", "nt")

    assert scratch.running() is None
    assert scratch.stop() is False
    with pytest.raises(HaReplError, match="WSL"):
        scratch.start()


def test_each_project_has_its_own(project, monkeypatch):
    mine = scratch._directory()
    (project / "src").mkdir()
    monkeypatch.chdir(project / "src")
    assert scratch._directory() == mine

    monkeypatch.chdir(project.parent)
    assert scratch._directory() != mine


# --- Which server is used ---------------------------------------------------------------------------


@pytest.fixture
def one(monkeypatch) -> scratch.Scratch:
    found = scratch.Scratch("http://127.0.0.1:1", "scratch-token", "", "", "", {}, "")
    monkeypatch.setattr(scratch, "running", lambda: found)
    return found


def test_used_when_nothing_else_is_set(one):
    connection = resolve_connection(None, None, Config())

    assert connection.name == "scratch"
    assert connection.url == "ws://127.0.0.1:1/api/websocket"
    assert connection.token == "scratch-token"
    assert token_source(connection, None, Config()) == "`ha-repl scratch`"


def test_never_in_place_of_a_server_that_is_set(one, monkeypatch):
    house = Server("house", "http://house:8123", token="house-token")
    configured = Config(default="house", servers={"house": house})
    assert resolve_connection(None, None, configured).name == "house"
    assert resolve_connection("scratch", None, configured).token == "scratch-token"

    monkeypatch.setenv("HASS_TOKEN", "env-token")
    assert resolve_connection(None, None, Config()).url == "ws://homeassistant.local:8123/api/websocket"
    monkeypatch.setenv("HASS_SERVER", "http://elsewhere:8123")
    assert resolve_connection(None, None, Config()).url == "ws://elsewhere:8123/api/websocket"


def test_a_configured_server_can_have_the_name(one):
    own = Server("scratch", "http://own:8123", token="own-token")

    assert resolve_connection("scratch", None, Config(servers={"scratch": own})).token == "own-token"


def test_doctor_suggests_one_when_there_is_no_token():
    failed = examine(None, None, config=Config())[-1]

    assert failed.status == "failed"
    assert "ha-repl scratch start" in failed.hint


# --- Setting it up ----------------------------------------------------------------------------------


def test_a_component_has_to_be_an_integrations_directory(project, monkeypatch, capsys):
    with pytest.raises(HaReplError, match=r"no manifest\.json"):
        scratch._components([str(project)])
    path = component(project)
    (path / "manifest.json").write_text("[]")
    with pytest.raises(HaReplError, match="can't read the domain"):
        scratch._components([str(path)])
    (path / "manifest.json").write_text('{"domain": "../up"}')
    with pytest.raises(HaReplError, match="as the domain"):
        scratch._components([str(path)])


@pytest.mark.parametrize("argv", [("--hours", "0"), ("--hours", "soon"), ("--hours", "1000"), ("--ha-version", "new")])
def test_options_that_make_no_sense(monkeypatch, capsys, argv):
    assert run(monkeypatch, "scratch", "start", *argv) == 2


@pytest.fixture
def uv(monkeypatch) -> list[list[str]]:
    """uv, only noting what it's asked to do."""
    asked: list[list[str]] = []

    def called(command: list[str], *, cwd: Path, env: dict[str, str], **_: Any) -> subprocess.CompletedProcess[str]:
        assert not [name for name in env if name.startswith(("HASS_", "VIRTUAL_ENV"))]
        asked.append(command[1:])
        if command[-1] == "broken==1" or "-r" in command:
            return subprocess.CompletedProcess(command, 1, "", "no such package\n")
        if command[1] == "venv":
            core = cwd / "venv/lib/python3.14/site-packages/homeassistant/components"
            for domain, manifest in {
                "demo": {"requirements": ["shared==1"], "dependencies": ["conversation", "demo"]},
                "conversation": {"requirements": ["hassil==3", "shared==1"]},
                "camera": {"requirements": ["turbojpeg==2"]},
            }.items():
                (core / domain).mkdir(parents=True)
                (core / "demo" / "camera.py").touch()
                (core / domain / "manifest.json").write_text(json.dumps(manifest))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setenv("HASS_TOKEN", "not for uv")
    monkeypatch.setattr(scratch.shutil, "which", lambda name: "/bin/uv")
    monkeypatch.setattr(scratch.subprocess, "run", called)
    return asked


def test_install(uv, tmp_path, project, monkeypatch):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as content:
        content.writestr("manifest.json", '{"domain": "ha_repl_server", "requirements": ["nanoarrow"]}')
    monkeypatch.setattr(scratch, "_live_server", lambda version: archive.getvalue())
    path = component(project, requirements=["mine==2"], dependencies=["conversation"])
    said: list[str] = []

    scratch._install(tmp_path, {"mything": path}, "2026.12.3", said.append)

    assert uv[0] == ["venv", "--python", "3.14", "venv"]
    assert uv[1][-1] == "homeassistant==2026.12.3"
    listed = (tmp_path / "requirements.txt").read_text().split()
    assert listed == ["hassil==3", "mine==2", "nanoarrow", "shared==1", "turbojpeg==2"]
    custom = tmp_path / "config" / "custom_components"
    assert (custom / "mything").resolve() == path
    assert (custom / "ha_repl_server" / "manifest.json").is_file()
    assert "2026.12.3" in said[0]
    # uv couldn't, here, and Home Assistant may do without
    assert "no such package" in said[1]


def test_a_checkouts_own_live_server_is_used(uv, tmp_path, project, monkeypatch):
    monkeypatch.setattr(scratch, "_live_server", lambda version: pytest.fail("downloaded"))
    path = component(project, "ha_repl_server")

    scratch._install(tmp_path, {"ha_repl_server": path}, None, lambda _: None)

    assert (tmp_path / "config/custom_components/ha_repl_server").resolve() == path


def test_uv_failing_says_what_it_said(uv, tmp_path):
    with pytest.raises(HaReplError, match="no such package"):
        scratch._uv("uv", tmp_path, "pip", "install", "broken==1")


class Response:
    content = b"a zip"
    status_code = 200

    def raise_for_status(self) -> None:
        pass


def test_the_live_server_is_downloaded_once(monkeypatch):
    asked: list[str] = []

    def get(url: str, **_: Any) -> Response:
        asked.append(url)
        return Response()

    monkeypatch.setattr(scratch.niquests, "get", get)

    assert scratch._live_server("1.7.0") == scratch._live_server("1.7.0") == b"a zip"
    assert asked == ["https://github.com/rhizomatics/homeassistant-repl/releases/download/v1.7.0/ha_repl_server.zip"]


def test_not_reached(monkeypatch):
    def get(url: str, **_: Any) -> Response:
        raise niquests.exceptions.ConnectionError("refused")

    monkeypatch.setattr(scratch.niquests, "get", get)

    assert scratch._answers("http://127.0.0.1:1") is False
    with pytest.raises(HaReplError, match="--component custom_components/ha_repl_server"):
        scratch._live_server("1.7.0")


# --- What Home Assistant is asked -------------------------------------------------------------------


@pytest.fixture
def client(monkeypatch) -> dict[str, Any]:
    """The websocket, giving each command the answer set for it."""
    answers: dict[str, Any] = {
        "get_config": {"state": "RUNNING", "version": "2026.12.3"},
        "config_entries/get": [{"state": "loaded"}],
        "ha_repl_server/info": {"version": "1.7.0"},
        "auth/long_lived_access_token": "long-lived",
    }

    class FakeClient:
        def __init__(self, url: str, token: str) -> None:
            assert url.startswith("ws://")
            answers["token"] = token

        async def __aenter__(self) -> Self:
            if "open" in answers:
                raise answers["open"]
            return self

        async def __aexit__(self, *_: object) -> None: ...

        async def call(self, type_: str, **_: Any) -> Any:
            return answers[type_]

    monkeypatch.setattr(scratch, "Client", FakeClient)
    return answers


async def test_ready_once_everything_is_set_up(client):
    ready = await scratch._ready("http://x", "t")
    assert ready is not None
    assert ready["live_server"] == "1.7.0"
    assert ready["demo_failed"] is False

    for demo in ([], [{"state": "setup_in_progress"}]):
        client["config_entries/get"] = demo
        assert await scratch._ready("http://x", "t") is None

    client["get_config"] = {"state": "STARTING"}
    assert await scratch._ready("http://x", "t") is None

    client["get_config"] = {"state": "RUNNING", "recovery_mode": True}
    with pytest.raises(HaReplError, match="recovery mode"):
        await scratch._ready("http://x", "t")


async def test_not_ready_while_it_cannot_be_reached(client):
    for error in (HaReplError("gone", code=CONNECTION_LOST), HaReplError("Cannot connect to ws://x: refused")):
        client["open"] = error
        assert await scratch._ready("http://x", "t") is None

    client["open"] = HaReplError("Authentication failed", code="auth_failed")
    with pytest.raises(HaReplError, match="Authentication"):
        await scratch._ready("http://x", "t")


async def test_onboarding_makes_an_owner_and_a_token(client, monkeypatch):
    posted: list[str] = []

    class Session:
        async def __aenter__(self) -> Self:
            return self

        async def __aexit__(self, *_: object) -> None: ...

        async def post(self, url: str, *, data: Any, json: Any, **_: Any) -> Any:
            posted.append(url)
            if len(posted) > 2:
                raise niquests.exceptions.ConnectionError("refused")

            class Answer(Response):
                def json(self) -> dict[str, str]:
                    return {"auth_code": "code", "access_token": "short-lived"}

            return Answer()

    monkeypatch.setattr(scratch.niquests, "AsyncSession", Session)

    assert await scratch._onboard("http://x", "password") == "long-lived"
    assert client["token"] == "short-lived"
    assert posted == ["http://x/api/onboarding/users", "http://x/auth/token"]
    with pytest.raises(HaReplError, match="can't set up a user"):
        await scratch._onboard("http://x", "password")


# --- The runner, in this process --------------------------------------------------------------------


class Child:
    """Home Assistant as the runner has it: running until told to stop, or with a status already."""

    def __init__(self, status: int | None = None, *, stubborn: bool = False) -> None:
        self.returncode = status
        self.stubborn = stubborn
        self.killed = False

    def poll(self) -> int | None:
        return self.returncode

    def terminate(self) -> None:
        if not self.stubborn:
            self.returncode = 0

    def kill(self) -> None:
        self.killed = True
        self.returncode = -9

    def wait(self, timeout: float | None = None) -> int | None:
        if self.returncode is None:
            raise subprocess.TimeoutExpired("hass", timeout or 0)
        return self.returncode


@pytest.fixture
def runner(tmp_path, monkeypatch):
    """Runs the runner over these children, with the signals it's sent while it sleeps."""
    handlers: dict[int, Any] = {}
    monkeypatch.setattr(scratch_runner.signal, "signal", handlers.__setitem__)
    directory = tmp_path / "scratch"
    directory.mkdir()
    (directory / "expires").write_text(str(time.time() + 60))

    def go(children: list[Child], signals: list[int]) -> tuple[int, Path]:
        waiting = iter(signals)
        monkeypatch.setattr(scratch_runner.subprocess, "Popen", lambda *_, **__: children.pop(0))
        clock = SimpleNamespace(time=time.time, sleep=lambda _: handlers[number := next(waiting)](number, None))
        monkeypatch.setattr(scratch_runner, "time", clock)
        return scratch_runner.run(directory, 0), directory

    return go


def test_runner_stops_and_deletes(runner):
    status, directory = runner([Child()], [signal.SIGTERM])

    assert status == 0
    assert not directory.exists()


def test_runner_restarts_when_told_to_and_when_home_assistant_asks(runner):
    children = [Child(), Child(scratch_runner.RESTART_EXIT_CODE), Child(1)]

    status, directory = runner(children, [signal.SIGHUP])

    assert status == 1
    assert (directory / "launches").read_text() == "3"


def test_runner_stops_when_its_time_is_up(runner, tmp_path):
    (tmp_path / "scratch" / "expires").write_text("0")
    stubborn = Child(stubborn=True)

    status, directory = runner([stubborn], [])

    assert status == 0
    assert stubborn.killed
    assert not directory.exists()
    assert scratch_runner.expired(directory)


# --- With a real Home Assistant ---------------------------------------------------------------------


@pytest.mark.skipif(not REAL, reason="installs Home Assistant: set HA_REPL_SCRATCH=1")
@pytest.mark.timeout(400)
def test_for_real(project, tmp_path):
    """In processes of its own, away from what the test harness does to sockets."""
    path = component(project, name="My Thing", version="0.0.1")
    code = path / "__init__.py"
    code.write_text(
        'async def async_setup(hass, config):\n    hass.states.async_set("mything.answer", "41")\n    return True\n'
    )

    def ha_repl(*args: str) -> Any:
        command = [sys.executable, "-m", "homeassistant_repl", "--json", *args]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
        return json.loads(result.stdout)

    server = REPO / "custom_components" / "ha_repl_server"
    started = ha_repl("scratch", "start", "--component", str(path), "--component", str(server))
    try:
        assert ha_repl("doctor")["ok"]
        assert ha_repl("exec", 'len(hass.states.async_all("light"))')["value"] > 1
        with (Path(started["config"]) / "configuration.yaml").open("a") as configuration:
            configuration.write("mything:\n")
        code.write_text(code.read_text().replace("41", "42"))
        ha_repl("scratch", "restart")
        assert ha_repl("exec", 'hass.states.get("mything.answer").state')["value"] == "42"
        assert not (path / "__pycache__").exists()
    finally:
        ha_repl("scratch", "stop")
    assert not Path(started["config"]).exists()
