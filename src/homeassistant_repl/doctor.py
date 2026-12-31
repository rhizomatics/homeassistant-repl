"""`ha-repl doctor`: whether everything `ha-repl` needs is in place, and what
to do about what isn't - for a person setting it up, and for an agent to run
before its first `exec`.

Goes through it in the order it's needed, and stops at whatever the rest
depends on. Runs no code and no plugins, makes no session in Home Assistant,
and never shows a token, only where it comes from. It asks what an older Live
Server can answer too, rather than having a command of its own.
"""

from __future__ import annotations

import asyncio
from dataclasses import asdict, dataclass
from typing import Any, Literal

from rich.text import Text

from .client import AUTH_FAILED, Client, HaReplError, client_version
from .config import Config, Connection, load_config, resolve_connection, token_source

# Seconds to wait for each answer, before taking it that there won't be one.
WAIT = 15.0

# A session name nobody uses, so `hass` is what Home Assistant offers rather
# than what someone has assigned to it. Asking about one doesn't make it.
_SESSION = "ha-repl-doctor"

_INSTALL = "https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/"
_STYLES = {"ok": "green", "warning": "yellow", "failed": "bold red"}


@dataclass(frozen=True)
class Check:
    """One thing looked at. A warning is for what may well be intended, or
    leaves most things working; `hint` is what to do about it."""

    name: str
    status: Literal["ok", "warning", "failed"]
    message: str
    hint: str = ""


def examine(server: str | None, token: str | None, *, config: Config | None = None, live: bool = True) -> list[Check]:
    """Every check, given the command line's --server and --token - of a
    `config` already loaded, if there's one, and leaving out the Live Server
    if not `live`, for what only needs Home Assistant's API."""
    checks: list[Check] = []
    if config is None:
        try:
            config = load_config()
        except HaReplError as err:
            return [Check("configuration", "failed", str(err))]
    checks += [Check("configuration", "warning", warning) for warning in config.warnings]
    if not checks:
        checks.append(Check("configuration", "ok", _count(len(config.servers), "named server")))
    try:
        connection = resolve_connection(server, token, config)
    except HaReplError as err:
        hint = "" if server else "For a throwaway Home Assistant with demo devices: ha-repl scratch start"
        return [*checks, Check("server", "failed", str(err), hint)]
    where = f"{connection.name} ({connection.url})" if connection.name else connection.url
    source = token_source(connection, token, config)
    checks.append(Check("server", "ok", f"{where}, token from {source}"))
    return checks + asyncio.run(_examine_server(connection, source, live))


async def _examine_server(connection: Connection, source: str, live: bool) -> list[Check]:
    client = Client(connection.url, connection.token)
    try:
        await asyncio.wait_for(client.open(), WAIT)
    except TimeoutError:
        return [Check("connection", "failed", f"no answer from {connection.url} in {WAIT:g}s")]
    except HaReplError as err:
        if err.code != AUTH_FAILED:
            return [Check("connection", "failed", str(err), "Check the address, and that Home Assistant is running")]
        return [
            Check("connection", "ok", "Home Assistant answers"),
            Check("token", "failed", str(err), f"Check the token from {source}, or make a new one"),
        ]
    try:
        return [
            Check("connection", "ok", "Home Assistant answers"),
            Check("token", "ok", "accepted"),
            *(await _examine_live_server(client) if live else []),
        ]
    finally:
        await client.close()


async def _examine_live_server(client: Client) -> list[Check]:
    try:
        info = await _ask(client, "info")
    except HaReplError as err:
        if err.code == "unknown_command":
            return [
                Check(
                    "live server",
                    "failed",
                    "not installed, or not set up: `live`, `exec`, `inspect`, `sql` and `mcp live` need it, `api`, `find` and `mcp` don't",
                    f"See {_INSTALL}",
                )
            ]
        if err.code == "unauthorized":
            return [
                Check(
                    "live server",
                    "failed",
                    "the token's user isn't an administrator, as `live`, `exec`, `inspect`, `sql` and `mcp live` need",
                    "Use a token made by an administrator",
                )
            ]
        return [Check("live server", "failed", str(err))]

    checks = [Check("live server", "ok", f"v{info['version']}"), _compare(client_version(), str(info["version"]))]
    try:
        answer = await _ask(client, "complete", kind="doc", session=_SESSION, source="hass")
    except HaReplError as err:
        if err.code == "not_loaded":
            hint = "Look at its entry under Settings > Devices & services"
            return [*checks, Check("hass", "failed", "the integration is installed, but not loaded", hint)]
        checks.append(Check("hass", "warning", f"can't tell whether it's switched on: {err}"))
    else:
        checks.append(Check("hass", "ok", "switched on") if answer.get("doc") else _switched_off("hass"))
    try:
        tables = (await _ask(client, "sql_tables"))["tables"]
    except HaReplError as err:
        if err.code == "sql_disabled":
            checks.append(_switched_off("sql"))
        else:
            checks.append(Check("sql", "failed", err.detail or str(err)))
    else:
        checks.append(Check("sql", "ok", f"switched on, {_count(len(tables), 'table')}"))
    return checks


async def _ask(client: Client, command: str, **payload: Any) -> Any:
    try:
        return await asyncio.wait_for(client.call(f"ha_repl_server/{command}", **payload), WAIT)
    except TimeoutError:
        raise HaReplError(f"no answer to {command} in {WAIT:g}s") from None


def _compare(client: str, server: str) -> Check:
    if client == server:
        return Check("versions", "ok", "client and Live Server match")
    return Check(
        "versions",
        "warning",
        f"client v{client}, Live Server v{server}: they're released together, and only tested that way",
        "Update whichever is older",
    )


def _switched_off(name: str) -> Check:
    return Check(
        name,
        "warning",
        "switched off in the Live Server's options, perhaps on purpose",
        f"Its owner can switch on Expose {name}",
    )


def _count(number: int, thing: str) -> str:
    return f"{number} {thing}{'' if number == 1 else 's'}"


def passed(checks: list[Check]) -> bool:
    """Whether nothing failed - a warning isn't a failure."""
    return all(check.status != "failed" for check in checks)


def as_dict(checks: list[Check]) -> dict[str, Any]:
    return {"ok": passed(checks), "checks": [asdict(check) for check in checks]}


def as_text(checks: list[Check]) -> Text:
    """A line for each check, and one under it saying what to do."""
    width = max(len(check.name) for check in checks)
    lines: list[Text] = []
    for check in checks:
        lines.append(
            Text.assemble((f"{check.status:<7}", _STYLES[check.status]), f"  {check.name:<{width}}  {check.message}")
        )
        if check.hint:
            lines.append(Text(f"{'':<{width + 11}}{check.hint}", style="dim"))
    return Text("\n").join(lines)
