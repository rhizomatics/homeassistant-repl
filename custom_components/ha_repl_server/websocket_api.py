"""Websocket commands: ha_repl_server/exec, ha_repl_server/cancel,
ha_repl_server/complete, ha_repl_server/reset, ha_repl_server/sessions, ha_repl_server/info,
ha_repl_server/clients, ha_repl_server/sql and ha_repl_server/sql_tables (all admin only).

Every command that runs or stops something - exec, cancel, reset and sql - is
logged with the user who sent it, and how it went with its timing, on its own
logger, COMMAND_LOG: at the level the integration's options choose, INFO
unless changed, and higher when something went wrong (see activity.py).
complete runs nothing, so is logged at DEBUG only. Each command also tells
activity.py which connection it came on and how many bytes came and went,
for the integration's sensors: so every reply goes through _send_result or
_send_error, never the connection's own. The exception is clients, which a
dashboard sends rather than a shell, and so isn't counted.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import TYPE_CHECKING, Any, cast

from homeassistant.components import websocket_api
from homeassistant.components.websocket_api.messages import error_message, message_to_json_bytes, result_message
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.json import json_bytes
from homeassistant.loader import async_get_integration

from .activity import activity
from .complete import Completions, complete, describe, import_at, signature, source
from .const import DEFAULT_MAX_ROWS, DEFAULT_SESSION, DOMAIN
from .imports import complete_import
from .objtree import async_load_action_descriptions
from .providers import ha_strings
from .session import SessionManager

if TYPE_CHECKING:
    import probatio as vol
else:
    # From 2026.9 Home Assistant installs probatio as `voluptuous`, so this is
    # probatio there; 2026.8, still supported, has only voluptuous.
    import voluptuous as vol

_LOGGER = logging.getLogger(__package__)


# What a client can ask this server for, given in ha_repl_server/info so a
# newer client can tell what an older server lacks.
COMMANDS = frozenset({
    "exec",
    "cancel",
    "complete",
    "reset",
    "sessions",
    "info",
    "clients",
    "sql",
    "sql_tables",
})


@callback
def async_register(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, ws_exec)
    websocket_api.async_register_command(hass, ws_cancel)
    websocket_api.async_register_command(hass, ws_complete)
    websocket_api.async_register_command(hass, ws_reset)
    websocket_api.async_register_command(hass, ws_sessions)
    websocket_api.async_register_command(hass, ws_info)
    websocket_api.async_register_command(hass, ws_clients)
    websocket_api.async_register_command(hass, ws_sql)
    websocket_api.async_register_command(hass, ws_sql_tables)


def _manager(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> SessionManager | None:
    _received(hass, connection, msg)
    # single_config_entry, so there's at most one
    loaded = hass.config_entries.async_loaded_entries(DOMAIN)
    if (manager := loaded[0].runtime_data if loaded else None) is None:
        _send_error(hass, connection, msg["id"], "not_loaded", "Home Assistant REPL integration is not loaded")
    return manager


@callback
def _received(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Count a message that came: its size encoded again, which is well
    under a millisecond even for long code."""
    activity(hass).seen(connection, _who(connection), len(json_bytes(msg)))


@callback
def _send(hass: HomeAssistant, connection: websocket_api.ActiveConnection, message: dict[str, Any]) -> None:
    """What the connection's send_result and send_error do, counting the
    bytes of the one encoding they would make anyway."""
    data = message_to_json_bytes(message)
    activity(hass).sent(connection, len(data))
    connection.send_message(data)


@callback
def _send_result(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg_id: int, result: Any) -> None:
    _send(hass, connection, result_message(msg_id, result))


@callback
def _send_error(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg_id: int, code: str, message: str
) -> None:
    _send(hass, connection, error_message(msg_id, code, message))


def _who(connection: websocket_api.ActiveConnection) -> str:
    user = connection.user
    return user.name or user.id if user else "unknown user"


@websocket_api.require_admin
# Home Assistant installs probatio as the `voluptuous` module itself
# (probatio.compat.install_as_voluptuous(), called from homeassistant's own
# __init__.py) - this schema and websocket_command()'s internal
# BASE_COMMAND_MESSAGE_SCHEMA.extend() both end up using the same probatio
# Marker classes at runtime, so this works. Static checkers don't know that:
# websocket_command()'s own signature is still annotated against real
# voluptuous's Marker/VolDictType, a type unrelated to probatio's from
# mypy/ty's point of view - hence the cast.
@websocket_api.websocket_command(
    cast(
        Any,
        {
            vol.Required("type"): "ha_repl_server/exec",
            vol.Required("code"): str,
            vol.Optional("session", default=DEFAULT_SESSION): str,
            vol.Optional("timeout"): vol.Coerce(float),
            vol.Optional("color", default=False): bool,
            vol.Optional("width", default=88): vol.Coerce(int),
            vol.Optional("auto_await", default=True): bool,
            vol.Optional("fetch", default=list): [str],
        },
    )
)
@websocket_api.async_response
async def ws_exec(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if (manager := _manager(hass, connection, msg)) is None:
        return
    # So an action in `obj` has its description, which is read where nothing
    # can be waited for. The code runs without it, just less well described.
    with contextlib.suppress(Exception):
        await async_load_action_descriptions(hass)
    who, session, act = _who(connection), msg["session"], activity(hass)
    act.ran(connection, who, "exec", session)
    act.log("%s runs in session %r:\n%s", who, session, msg["code"])
    try:
        result = await manager.get(session).run(
            msg["code"],
            msg.get("timeout"),
            color=msg["color"],
            width=msg["width"],
            auto_await=msg["auto_await"],
            fetch=msg["fetch"],
        )
    except asyncio.CancelledError:
        act.log("%s's run in session %r stopped: connection closed", who, session, problem=True)
        raise
    act.log("%s's run in session %r %s", who, session, result.summary(), problem=result.error is not None)
    _send_result(hass, connection, msg["id"], result.as_dict())


@websocket_api.require_admin
@websocket_api.websocket_command(
    cast(
        Any,
        {
            vol.Required("type"): "ha_repl_server/cancel",
            vol.Optional("session"): str,
        },
    )
)
@callback
def ws_cancel(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Stop the code running in a session, or in every session if none is
    given - what the shell sends on Ctrl-C. The stopped run still answers its
    own exec, with a CancelledError."""
    if (manager := _manager(hass, connection, msg)) is None:
        return
    who, act = _who(connection), activity(hass)
    stopped = manager.cancel(msg.get("session"), f"Stopped by {who}")
    act.ran(connection, who, "cancel", msg.get("session"))
    act.log(
        "%s stopped %s",
        who,
        ", ".join(f"session {name!r}" for name in stopped) or "nothing (none running)",
    )
    _send_result(hass, connection, msg["id"], {"stopped": stopped})


@websocket_api.require_admin
@websocket_api.websocket_command(
    cast(
        Any,
        {
            vol.Required("type"): "ha_repl_server/complete",
            vol.Optional("source", default=""): str,
            vol.Optional("cursor", default=0): vol.Coerce(int),
            vol.Optional("session", default=DEFAULT_SESSION): str,
            vol.Optional("kind", default="completions"): vol.In([
                "completions",
                "signature",
                "source",
                "doc",
                "strings",
            ]),
            # For kind "strings": the name a string is given to, and the
            # strings given by name alongside it - complete.py's `Strings`.
            vol.Optional("name", default=""): str,
            vol.Optional("given", default={}): {str: str},
        },
    )
)
@websocket_api.async_response
async def ws_complete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What can go at the cursor, from the session's own namespace - see
    complete.py. Runs nothing, so it takes no lock and answers while an
    exec is running, and on the event loop, where the registries the
    object tree reads can be read. `resolved` is False when the expression
    before the cursor couldn't be followed without running something. An
    import from Home Assistant is completed from the modules here, by
    imports.py, without importing any.

    With `kind: "signature"`, the signature of the call the cursor is in
    instead, or None. With `kind: "source"`, where the source of what
    `source` names is, with a GitHub link at the version running, or None -
    for `thing??`. With `kind: "doc"`, what `source` names: its type,
    signature and docstring - for Ctrl-Space and `ha-repl inspect`. With
    `kind: "strings"`, what Home Assistant has for a string given to `name`
    (with the strings `given` by name alongside it), or None - for a
    statement the shell runs locally in live mode, which has no copy of the
    states to complete entity ids from."""
    if (manager := _manager(hass, connection, msg)) is None:
        return
    if msg["kind"] == "strings":
        offered = ha_strings(hass, manager.shield)(msg["name"], msg["given"])
        items = None if offered is None else [{"label": i.label, "kind": i.kind, "detail": i.detail} for i in offered]
        _send_result(hass, connection, msg["id"], {"strings": items})
        return
    namespace = manager.namespace(msg["session"])
    if msg["kind"] == "source":
        integration = await async_get_integration(hass, DOMAIN)
        versions = {"custom_components.ha_repl_server": str(integration.version)}
        found_source = source(msg["source"], namespace, versions)
        _send_result(hass, connection, msg["id"], {"source": found_source.as_dict() if found_source else None})
        return
    if msg["kind"] == "doc":
        found_doc = describe(msg["source"], namespace)
        _send_result(hass, connection, msg["id"], {"doc": found_doc.as_dict() if found_doc else None})
        return
    if msg["kind"] == "signature":
        found = signature(msg["source"], msg["cursor"], namespace)
        _send_result(hass, connection, msg["id"], {"signature": found.as_dict() if found else None})
        return
    text = msg["source"][: msg["cursor"]]
    if import_at(text) is not None:
        result = await hass.async_add_executor_job(complete_import, text, manager.complete_limit)
    else:
        result = complete(
            msg["source"],
            msg["cursor"],
            namespace,
            limit=manager.complete_limit,
            budget=manager.complete_budget,
            strings=ha_strings(hass, manager.shield),
        )
    _LOGGER.debug("%s completes %r", _who(connection), text)
    if result is None:
        _send_result(hass, connection, msg["id"], {**Completions().as_dict(), "resolved": False})
        return
    _send_result(hass, connection, msg["id"], {**result.as_dict(), "resolved": True})


@websocket_api.require_admin
@websocket_api.websocket_command(
    cast(
        Any,
        {
            vol.Required("type"): "ha_repl_server/reset",
            vol.Optional("session", default=DEFAULT_SESSION): str,
        },
    )
)
@callback
def ws_reset(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if (manager := _manager(hass, connection, msg)) is None:
        return
    reset = manager.reset(msg["session"])
    who, act = _who(connection), activity(hass)
    act.ran(connection, who, "reset", msg["session"])
    act.log("%s reset session %r", who, msg["session"])
    _send_result(hass, connection, msg["id"], {"reset": reset})


@websocket_api.require_admin
@websocket_api.websocket_command(cast(Any, {vol.Required("type"): "ha_repl_server/sessions"}))
@callback
def ws_sessions(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    if (manager := _manager(hass, connection, msg)) is None:
        return
    _send_result(hass, connection, msg["id"], {"sessions": manager.describe()})


@websocket_api.require_admin
@websocket_api.websocket_command(cast(Any, {vol.Required("type"): "ha_repl_server/info"}))
@websocket_api.async_response
async def ws_info(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The server-side component's own version - compared against the
    client's own package version in the live-mode shell's startup banner,
    since the two are versioned and deployed independently (PyPI package vs
    Marketplace component) and can drift out of sync."""
    _received(hass, connection, msg)
    integration = await async_get_integration(hass, DOMAIN)
    _send_result(hass, connection, msg["id"], {"version": integration.version, "commands": sorted(COMMANDS)})


@websocket_api.require_admin
@websocket_api.websocket_command(cast(Any, {vol.Required("type"): "ha_repl_server/clients"}))
@callback
def ws_clients(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Who is connected - user, address, when, commands and sessions - and
    who last left and last sent a command: what the sensors count, with
    the names and addresses they leave out, as their attributes are for
    every user to read. Not counted as activity itself, so a dashboard
    showing it isn't listed among the clients it shows."""
    if not hass.config_entries.async_loaded_entries(DOMAIN):
        connection.send_error(msg["id"], "not_loaded", "Home Assistant REPL integration is not loaded")
        return
    connection.send_result(msg["id"], activity(hass).describe())


def _sql_manager(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> SessionManager | None:
    """_manager(), plus the integration's own expose_sql switch."""
    if (manager := _manager(hass, connection, msg)) is None:
        return None
    if not manager.has_feature("sql"):
        if reason := manager.unavailable.get("sql"):
            _send_error(hass, connection, msg["id"], "sql_unavailable", f"sql couldn't be loaded: {reason}")
        else:
            _send_error(
                hass,
                connection,
                msg["id"],
                "sql_disabled",
                "sql is switched off in this integration's options",
            )
        return None
    return manager


@websocket_api.require_admin
@websocket_api.websocket_command(
    cast(
        Any,
        {
            vol.Required("type"): "ha_repl_server/sql",
            vol.Required("query"): str,
            vol.Optional("max_rows", default=DEFAULT_MAX_ROWS): vol.Any(None, vol.Coerce(int)),
            vol.Optional("raw", default=False): bool,
        },
    )
)
@websocket_api.async_response
async def ws_sql(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Run one query and send the result back as Arrow IPC bytes (base64,
    since the websocket API is JSON) - the client's own `sql` is a local
    object calling this, not code exec'd here, so everything past the
    download (show(), dataframes, CSV) happens on the client's machine."""
    if (manager := _sql_manager(hass, connection, msg)) is None:
        return
    # Imported only once _load_sql has, so only if it could be.
    from .sql import SqlError, sql

    who, act = _who(connection), activity(hass)
    act.ran(connection, who, "sql")
    act.log("%s queries:\n%s", who, msg["query"])
    start = time.perf_counter()
    try:
        result = await sql(hass, msg["query"], max_rows=msg["max_rows"], raw=msg["raw"], hidden=manager.shield.hidden)
    except Exception as err:  # ruff: ignore[catch-exception-or-base-exception] - a bad query is the caller's to see, whatever the driver raised
        message = str(err) if isinstance(err, SqlError) else f"{type(err).__name__}: {err}"
        act.log("%s's query failed in %.3fs: %s", who, time.perf_counter() - start, message, problem=True)
        _send_error(hass, connection, msg["id"], "sql_error", message)
        return
    act.log(
        "%s's query returned %d rows in %.3fs%s",
        who,
        result.rowcount,
        time.perf_counter() - start,
        ", truncated" if result.truncated else "",
    )
    _send_result(
        hass,
        connection,
        msg["id"],
        {
            "arrow": result.encoded,
            "truncated": result.truncated,
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command(cast(Any, {vol.Required("type"): "ha_repl_server/sql_tables"}))
@callback
def ws_sql_tables(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The recorder's tables and their columns, as plain data for the
    client's own `sql.tables`."""
    if _sql_manager(hass, connection, msg) is None:
        return
    from .sql import table_schemas

    _send_result(hass, connection, msg["id"], {"tables": table_schemas()})
