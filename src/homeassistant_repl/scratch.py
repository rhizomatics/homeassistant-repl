"""`ha-repl scratch`: a throwaway Home Assistant, on this machine, ready to use.

Home Assistant is a Python package, so `uv` is all it takes: a virtual environment of its own, demo
devices, the Live Server of this client's version, a user and a token. One for each project, in
`~/.local/state/ha-repl/scratch/<project>/`:

    venv/ config/           Home Assistant, and its configuration
    home-assistant.log      what it has said
    state.json              where it is and its token, once it's ready to use
    expires                 when it will be deleted, which `start` again puts back
    launches                how many times it has been started, to tell when a restart has happened
    runner.pid              scratch_runner.py, which keeps it running and deletes all of this at the end
    lock                    held for as long as anything here is being set up, or running

The lock is what says it's running: unlike a process id, it can't be someone else's by now. It's handed
from here to the runner, and by it to Home Assistant.

It isn't a sandbox. Home Assistant, and a component being tried in it, run as the user, with all that
the user can do. See RFC0006.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import signal
import socket
import subprocess  # nosec B404 - to run uv and Home Assistant
import sys
import time
import zipfile
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import niquests

from . import scratch_runner
from .client import CONNECTION_LOST, Client, HaReplError, client_version, resolve_url
from .config import display_path, state_dir

NAME = "scratch"
LIVE_SERVER = "ha_repl_server"
HOURS = 4.0
MAX_HOURS = 168.0
PYTHON = "3.14"

# Seconds for Home Assistant to start in, and for a start that's under way elsewhere to finish in
START_WAIT = 180.0
INSTALL_WAIT = 600.0
STOP_WAIT = scratch_runner.STOP_WAIT + 10.0
POLL = 0.5
LOG_LINES = 15

_RELEASES = "https://github.com/rhizomatics/homeassistant-repl/releases/download"
# What's always set up: `config` for the registries' own commands, `history` for the recorder. Home Assistant
# sets up `frontend` whether or not it's asked to
_INTEGRATIONS = ("config", "history", "frontend", "demo", LIVE_SERVER)
# What a new owner is asked, but for making the owner. Taken as done, since answering them has Home Assistant
# set up a weather forecast, radio and speech, all from services outside
_ONBOARDED = ("core_config", "analytics", "integration")
# Settings for another Home Assistant or Python, which this one is not to pick up
_NOT_PASSED_ON = ("HASS_", "SUPERVISOR_", "PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")


@dataclass
class Scratch:
    """One that's ready to use, as `state.json` has it."""

    url: str
    token: str = field(repr=False)
    password: str = field(repr=False)
    home_assistant: str
    live_server: str
    # Where each component being tried is, by domain
    components: dict[str, str]
    directory: str

    @property
    def expires(self) -> float:
        with contextlib.suppress(OSError, ValueError):
            return float((Path(self.directory) / "expires").read_text(encoding="utf-8"))
        return 0.0

    def as_dict(self) -> dict[str, Any]:
        """All there is to say of it, less how to log in."""
        directory = Path(self.directory)
        return {
            "running": True,
            "server": NAME,
            "url": self.url,
            "home_assistant": self.home_assistant,
            "ha_repl_server": self.live_server,
            "components": self.components,
            "config": str(directory / "config"),
            "log": str(directory / "home-assistant.log"),
            "expires": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(self.expires)),
        }

    def as_text(self) -> str:
        directory = Path(self.directory)
        lines = [
            ("server", f"--server {NAME}, Home Assistant {self.home_assistant} at {self.url}"),
            *(("component", f"{domain}, from {display_path(Path(path))}") for domain, path in self.components.items()),
            ("config", display_path(directory / "config")),
            ("log", display_path(directory / "home-assistant.log")),
            ("until", time.strftime("%H:%M on %d %B", time.localtime(self.expires))),
            ("login", f"{NAME}, with the password in {display_path(directory / 'state.json')}"),
        ]
        return "\n".join(f"{name:<10} {value}" for name, value in lines)


# --- Where it is, and whether it's running ---------------------------------------------------------


def project_dir(start: Path | None = None) -> Path:
    """The root of the git repository, or worktree, it's in, or else the working directory."""
    here = (start or Path.cwd()).resolve()
    return next((directory for directory in (here, *here.parents) if (directory / ".git").exists()), here)


def _root() -> Path:
    return state_dir() / NAME


def _directory() -> Path:
    """Where this project's is kept."""
    project = project_dir()
    digest = hashlib.sha256(str(project).encode()).hexdigest()[:8]
    return _root() / f"{re.sub(r'[^\w.-]', '_', project.name) or 'root'}-{digest}"


def _take_lock(directory: Path) -> int | None:
    """The lock, as an open file, or None if something here is running."""
    import fcntl

    for attempt in range(3):
        lock = os.open(directory / "lock", os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            os.close(lock)
            # May only be _locked(), looking
            time.sleep(0.05 * attempt)
        else:
            return lock
    return None


def _locked(directory: Path) -> bool:
    import fcntl

    try:
        lock = os.open(directory / "lock", os.O_RDWR)
    except FileNotFoundError:
        return False
    try:
        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(lock)
    return False


def running() -> Scratch | None:
    """This project's, if there's one ready to use."""
    if os.name == "nt":
        return None
    directory = _directory()
    try:
        state = json.loads((directory / "state.json").read_text(encoding="utf-8"))
        found = Scratch(**state)
    except OSError, ValueError, TypeError:
        return None
    return found if _locked(directory) else None


def _sweep() -> None:
    """Delete what's left of any that aren't running: the machine was restarted, say."""
    for directory in _root().iterdir():
        if directory.is_dir() and (lock := _take_lock(directory)) is not None:
            shutil.rmtree(directory, ignore_errors=True)
            os.close(lock)


# --- The commands ----------------------------------------------------------------------------------


def start(
    *,
    components: Iterable[str] = (),
    ha_version: str | None = None,
    hours: float = HOURS,
    say: Callable[[str], None] = lambda _: None,
) -> Scratch:
    """Start this project's, or if it's running already, give it its hours again."""
    if os.name == "nt":
        raise HaReplError("Home Assistant doesn't run on Windows: use `ha-repl scratch` in WSL")
    paths = _components(components)
    if ha_version and not re.fullmatch(r"\d{4}\.\d+[\w.]*", ha_version):
        raise HaReplError(f"{ha_version!r} isn't a Home Assistant version, such as 2026.12.3")
    directory = _directory()
    _root().mkdir(parents=True, exist_ok=True, mode=0o700)
    _sweep()
    directory.mkdir(exist_ok=True, mode=0o700)
    lock = _take_lock(directory)
    if lock is None:
        return _already_running(directory, paths, ha_version, hours, say)

    runner: subprocess.Popen[bytes] | None = None
    try:
        port = _free_port()
        _install(directory, paths, ha_version, say)
        _configure(directory, port, paths)
        _set_expiry(directory, hours)
        say("starting Home Assistant")
        runner = _launch(directory, lock)
    except BaseException:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    finally:
        os.close(lock)
    try:
        url, password = f"http://127.0.0.1:{port}", secrets.token_urlsafe(16)
        _until(lambda: _answers(url), directory, "answer")
        token = asyncio.run(_onboard(url, password))
        config = _until(lambda: asyncio.run(_ready(url, token)), directory, "finish starting")
        found = Scratch(
            url=url,
            token=token,
            password=password,
            home_assistant=config["version"],
            live_server=config["live_server"],
            components={domain: str(path) for domain, path in paths.items() if domain != LIVE_SERVER},
            directory=str(directory),
        )
        _write(directory / "state.json", json.dumps(asdict(found), indent=2))
        if config["demo_failed"]:
            say("the demo devices didn't all load: see its log. `ha-repl scratch restart` may be enough")
    except BaseException:
        _end(directory, runner.pid)
        raise
    return found


def restart() -> Scratch:
    """Start Home Assistant again, on the same configuration, to pick up changes to code."""
    found = _needed()
    directory = Path(found.directory)
    before = _number(directory / "launches")
    os.kill(_number(directory / "runner.pid"), signal.SIGHUP)
    _until(lambda: _number(directory / "launches") > before, directory, "stop")
    _until(lambda: asyncio.run(_ready(found.url, found.token)), directory, "finish starting")
    return found


def stop() -> bool:
    """Stop it and delete it. False if there wasn't one."""
    if os.name == "nt":
        return False
    directory = _directory()
    if not directory.exists():
        return False
    if not _locked(directory):
        # It stopped by itself, and its log had been left
        shutil.rmtree(directory, ignore_errors=True)
        return True
    if not (runner := _number(directory / "runner.pid")):
        raise HaReplError("the scratch Home Assistant is still being installed: stop that `ha-repl scratch start`")
    _end(directory, runner)
    return True


def _needed() -> Scratch:
    if found := running():
        return found
    raise HaReplError(not_running())


def not_running() -> str:
    """Why there isn't one to use, and what to do about it."""
    if os.name != "nt":
        directory = _directory()
        if _locked(directory):
            return "the scratch Home Assistant for this project is still starting"
        if (directory / "home-assistant.log").exists():
            return f"the scratch Home Assistant stopped by itself.{_log_end(directory)}"
    return f"no scratch Home Assistant is running for {display_path(project_dir())}: `ha-repl scratch start` starts one"


def _already_running(
    directory: Path,
    paths: dict[str, Path],
    ha_version: str | None,
    hours: float,
    say: Callable[[str], None],
) -> Scratch:
    if running() is None:
        say("waiting for the one that's already starting")
    found = _until(running, directory, "start", INSTALL_WAIT)
    differs = [
        *(
            f"--component {display_path(path)}"
            for domain, path in paths.items()
            if domain != LIVE_SERVER and found.components.get(domain) != str(path)
        ),
        *([f"--ha-version {ha_version}"] if ha_version and ha_version != found.home_assistant else []),
    ]
    if differs:
        raise HaReplError(
            f"one is running already, without {', '.join(differs)}: `ha-repl scratch stop` first, which deletes it"
        )
    _set_expiry(directory, hours)
    say("already running")
    return found


# --- Setting it up ---------------------------------------------------------------------------------


def _components(given: Iterable[str]) -> dict[str, Path]:
    """Each component's directory, by its domain."""
    found: dict[str, Path] = {}
    for text in given:
        path = Path(text).expanduser().resolve()
        try:
            domain = json.loads((path / "manifest.json").read_text(encoding="utf-8"))["domain"]
        except FileNotFoundError, NotADirectoryError:
            raise HaReplError(
                f"{text} has no manifest.json: give the integration's own directory, such as custom_components/mything"
            ) from None
        except (OSError, ValueError, KeyError, TypeError) as err:
            raise HaReplError(f"{text}: can't read the domain from its manifest.json: {err!r}") from err
        if not isinstance(domain, str) or not re.fullmatch(r"[a-z0-9_]+", domain):
            raise HaReplError(f"{text}: its manifest.json has {domain!r} as the domain")
        found[domain] = path
    return found


def _install(
    directory: Path,
    paths: dict[str, Path],
    ha_version: str | None,
    say: Callable[[str], None],
) -> None:
    uv = shutil.which("uv")
    if uv is None:
        raise HaReplError("`ha-repl scratch` needs uv: https://docs.astral.sh/uv/getting-started/installation/")
    custom = directory / "config" / "custom_components"
    custom.mkdir(parents=True)
    for domain, path in paths.items():
        (custom / domain).symlink_to(path, target_is_directory=True)
    if LIVE_SERVER not in paths:
        with zipfile.ZipFile(io.BytesIO(_live_server(client_version()))) as archive:
            archive.extractall(custom / LIVE_SERVER)

    say(f"installing Home Assistant{f' {ha_version}' if ha_version else ''}, which is slower the first time")
    python = directory / "venv" / "bin" / "python"
    _uv(uv, directory, "venv", "--python", PYTHON, "venv")
    install = ("pip", "install", "--python", str(python))
    _uv(uv, directory, *install, f"homeassistant=={ha_version}" if ha_version else "homeassistant")

    # What Home Assistant would otherwise install for itself while it starts, one at a time
    package = next(directory.glob("venv/lib/python*/site-packages/homeassistant"))
    if requirements := _requirements([*_INTEGRATIONS, *paths], custom, package / "components"):
        listed = directory / "requirements.txt"
        listed.write_text("\n".join(requirements), encoding="utf-8")
        try:
            _uv(uv, directory, *install, "-r", str(listed), "-c", str(package / "package_constraints.txt"))
        except HaReplError as err:
            # It can run without some, such as one to be compiled where there's no compiler
            say(f"not everything could be installed, so some integrations may not load. {err}")


def _uv(uv: str, directory: Path, *args: str) -> None:
    # In its own directory, so a project's uv settings aren't taken for this
    result = subprocess.run(  # nosec B603
        [uv, *args], cwd=directory, env=_environment(), capture_output=True, text=True, check=False
    )
    if result.returncode:
        raise HaReplError(f"uv {args[0]} failed:\n{result.stderr.strip()}")


def _requirements(domains: Iterable[str], *places: Path) -> list[str]:
    """What these integrations need installed, and those they depend on - by their manifests, and by having
    a platform for one: `demo/camera.py` can't be imported without what `camera` needs, which `demo` doesn't say."""
    todo, seen, found = [*domains], set[str](), set[str]()
    while todo:
        domain = todo.pop()
        if domain in seen:
            continue
        seen.add(domain)
        manifest = next((path for place in places if (path := place / domain / "manifest.json").is_file()), None)
        if manifest is not None:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            found.update(data.get("requirements", ()))
            todo += data.get("dependencies", ())
            todo += [path.stem for path in manifest.parent.glob("*.py")]
    return sorted(found)


def _live_server(version: str) -> bytes:
    """The Live Server released with this client, kept for the next time."""
    base = os.environ.get("XDG_CACHE_HOME")
    cached = (Path(base) if base else Path.home() / ".cache") / "ha-repl" / f"{LIVE_SERVER}-{version}.zip"
    with contextlib.suppress(OSError):
        return cached.read_bytes()
    url = f"{_RELEASES}/v{version}/{LIVE_SERVER}.zip"
    try:
        response = niquests.get(url, timeout=60)
        response.raise_for_status()
    except niquests.exceptions.RequestException as err:
        raise HaReplError(
            f"can't download the Live Server for v{version}: {err}. From a checkout of homeassistant-repl, "
            f"add `--component custom_components/{LIVE_SERVER}`"
        ) from err
    content = response.content or b""
    cached.parent.mkdir(parents=True, exist_ok=True)
    _write(cached, content)
    return content


def _configure(directory: Path, port: int, domains: Iterable[str]) -> None:
    """Its configuration.yaml. Listens on this machine alone."""
    levels = "".join(f"    custom_components.{domain}: debug\n" for domain in domains)
    (directory / "config" / "configuration.yaml").write_text(
        "homeassistant:\n  name: Scratch\n"
        f"http:\n  server_host: 127.0.0.1\n  server_port: {port}\n"
        "logger:\n  default: info\n"
        + (f"  logs:\n{levels}" if levels else "")
        + "".join(f"{domain}:\n" for domain in _INTEGRATIONS),
        encoding="utf-8",
    )
    storage = directory / "config" / ".storage"
    storage.mkdir()
    onboarding = {"version": 4, "minor_version": 1, "key": "onboarding", "data": {"done": _ONBOARDED}}
    _write(storage / "onboarding", json.dumps(onboarding))


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _environment() -> dict[str, str]:
    return {name: value for name, value in os.environ.items() if not name.startswith(_NOT_PASSED_ON)}


def _launch(directory: Path, lock: int) -> subprocess.Popen[bytes]:
    """Leave the runner behind, with the lock."""
    script = directory / "runner.py"
    shutil.copyfile(scratch_runner.__file__, script)
    runner = subprocess.Popen(  # nosec B603
        [str(directory / "venv" / "bin" / "python"), str(script), str(directory), str(lock)],
        cwd=directory,
        # Compiled files go here, and not into the source of a component that's being worked on
        env={**_environment(), "PYTHONPYCACHEPREFIX": str(directory / "pycache")},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        pass_fds=(lock,),
        # Not stopped by Ctrl-C here, and a group of its own for _end()
        start_new_session=True,
    )
    _write(directory / "runner.pid", str(runner.pid))
    return runner


def _set_expiry(directory: Path, hours: float) -> None:
    _write(directory / "expires", str(time.time() + hours * 3600))


# --- Waiting for it --------------------------------------------------------------------------------


def _until[T](look: Callable[[], T | None], directory: Path, what: str, wait: float = START_WAIT) -> T:
    """What `look` gives, once that's something."""
    deadline = time.monotonic() + wait
    while not (found := look()):
        if not _locked(directory):
            raise HaReplError(f"Home Assistant stopped before it could {what}.{_log_end(directory)}")
        if time.monotonic() > deadline:
            raise HaReplError(f"Home Assistant didn't {what} in {wait:g}s.{_log_end(directory)}")
        time.sleep(POLL)
    return found


def _answers(url: str) -> bool:
    try:
        return niquests.get(f"{url}/api/onboarding", timeout=5).status_code == 200
    except niquests.exceptions.RequestException:
        return False


async def _onboard(url: str, password: str) -> str:
    """Make its owner, and a token for them."""
    client_id = f"{url}/"
    async with niquests.AsyncSession() as session:

        async def post(path: str, *, form: dict[str, str] | None = None, **data: Any) -> dict[str, Any]:
            response = await session.post(f"{url}{path}", timeout=30, data=form, json=None if form else data)
            response.raise_for_status()
            return response.json()

        try:
            owner = await post(
                "/api/onboarding/users",
                client_id=client_id,
                name="Scratch",
                username=NAME,
                password=password,
                language="en",
            )
            code = {"grant_type": "authorization_code", "code": owner["auth_code"], "client_id": client_id}
            access = (await post("/auth/token", form=code))["access_token"]
        except niquests.exceptions.RequestException as err:
            raise HaReplError(f"can't set up a user in the scratch Home Assistant: {err}") from err
    async with Client(resolve_url(url), access) as client:
        # Deleted along with everything else, long before this
        return await client.call("auth/long_lived_access_token", client_name="ha-repl scratch", lifespan=365)


async def _ready(url: str, token: str) -> dict[str, Any] | None:
    """Home Assistant's own account of itself, once everything has been set up."""
    try:
        async with Client(resolve_url(url), token) as client:
            config = await client.call("get_config")
            if config.get("recovery_mode"):
                raise HaReplError("Home Assistant is in recovery mode: its configuration.yaml has a mistake in it")
            if config["state"] != "RUNNING":
                return None
            # Which can still be on their way once it says it's running
            demo = await client.call("config_entries/get", domain="demo")
            if not demo or any(entry["state"] == "setup_in_progress" for entry in demo):
                return None
            info = await client.call("ha_repl_server/info")
            failed = any(entry["state"] != "loaded" for entry in demo)
            return {**config, "live_server": str(info["version"]), "demo_failed": failed}
    except HaReplError as err:
        if err.code == CONNECTION_LOST or str(err).startswith("Cannot connect"):
            return None
        raise


def _log_end(directory: Path) -> str:
    try:
        text = (directory / "home-assistant.log").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    return "\nThe end of its log:\n" + "\n".join(text.splitlines()[-LOG_LINES:])


# --- Stopping it -----------------------------------------------------------------------------------


def _end(directory: Path, runner: int) -> None:
    """Have the runner stop and delete it, or do that for it if it can't."""
    with contextlib.suppress(ProcessLookupError):
        os.kill(runner, signal.SIGTERM)
        deadline = time.monotonic() + STOP_WAIT
        while _locked(directory) and time.monotonic() < deadline:
            time.sleep(POLL / 5)
    if _locked(directory):
        with contextlib.suppress(ProcessLookupError):
            os.killpg(runner, signal.SIGKILL)
    shutil.rmtree(directory, ignore_errors=True)


def _number(path: Path) -> int:
    try:
        return int(path.read_text(encoding="utf-8"))
    except OSError, ValueError:
        return 0


def _write(path: Path, content: str | bytes) -> None:
    """Whole or not at all, and for this user only."""
    part = path.with_name(f"{path.name}.{os.getpid()}")
    with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "wb") as fp:
        fp.write(content.encode() if isinstance(content, str) else content)
    part.replace(path)


def complain(text: str) -> None:
    print(f"ha-repl: {text}", file=sys.stderr)
