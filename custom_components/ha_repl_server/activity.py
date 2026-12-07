"""Who is using the Live Server, for its sensors and its log: the websocket
connections a shell has sent a command on, from the first command until the
connection closes, and when the last command came and the last connection
ended.

A connection is what the sensors call a client: one shell, `ha-repl exec`
or editor, connected as one user. It isn't one of the server's named
sessions, which hold variables, are shared by any client naming them, and
last until reset or a reload.

Kept for the life of Home Assistant in hass.data, not in the entry's
runtime_data, since connections outlast a reload of the entry, which saving
Configure does.

The level commands are logged at is the integration's `command_log_level`
option, `info` unless changed. Anything that went wrong - code that raised
or was stopped, a failed query, a run cut off by its connection closing - is
logged higher: at `warning`, or `error` if the level is `warning`.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util
from homeassistant.util.hass_dict import HassKey

from .const import DEFAULT_COMMAND_LOG_LEVEL, DOMAIN

if TYPE_CHECKING:
    from homeassistant.components.websocket_api import ActiveConnection

COMMAND_LOG = logging.getLogger(f"{__package__}.commands")

ACTIVITY: HassKey[Activity] = HassKey(f"{DOMAIN}_activity")

# The levels the option offers, by name, and the level a problem goes up to
LEVELS = {"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING}
_PROBLEM_LEVELS = {logging.DEBUG: logging.WARNING, logging.INFO: logging.WARNING, logging.WARNING: logging.ERROR}

# Its key among a connection's subscriptions, which Home Assistant calls when it closes
_CLOSED = f"{DOMAIN}_client"


@dataclass
class Client:
    """A connection that has sent the Live Server a command."""

    user: str
    connected: datetime  # its first command
    address: str | None = None
    commands: int = 0  # that ran, stopped or reset something
    last_command: datetime | None = None
    sessions: set[str] = field(default_factory=set)

    def as_dict(self) -> dict[str, object]:
        return {
            "user": self.user,
            "connected": self.connected.isoformat(),
            "address": self.address,
            "commands": self.commands,
            "last_command": self.last_command.isoformat() if self.last_command else None,
            "sessions": sorted(self.sessions),
        }


@dataclass
class Command:
    """The last command that ran, stopped or reset something."""

    at: datetime
    user: str
    kind: str  # exec, sql, cancel, reset or stop (the Stop button)
    session: str | None = None


class Activity:
    """The clients connected now, the last to leave and the last command,
    with listeners - the sensors - told of any change."""

    def __init__(self) -> None:
        self.clients: dict[ActiveConnection, Client] = {}
        self.last_disconnected: datetime | None = None
        self.last_disconnected_user: str | None = None
        self.last_command: Command | None = None
        self.level = LEVELS[DEFAULT_COMMAND_LOG_LEVEL]
        self._listeners: set[Callable[[], None]] = set()

    @property
    def connected_since(self) -> datetime | None:
        """When the client connected longest is connected since."""
        return min((c.connected for c in self.clients.values()), default=None)

    def log(self, message: str, *args: object, problem: bool = False) -> None:
        """Log about a command at the level chosen, or higher for a problem."""
        COMMAND_LOG.log(_PROBLEM_LEVELS[self.level] if problem else self.level, message, *args)

    @callback
    def seen(self, connection: ActiveConnection, who: str) -> Client:
        """A command came on `connection`: a new client, if it's the first."""
        if (client := self.clients.get(connection)) is None:
            address = getattr(connection, "remote", None)  # 2026.9 on
            client = self.clients[connection] = Client(who, dt_util.utcnow(), address)
            connection.subscriptions[_CLOSED] = lambda: self._closed(connection)
            self.log("%s connected%s", who, f" from {address}" if address else "")
            self.changed()
        return client

    @callback
    def ran(self, connection: ActiveConnection | None, who: str, kind: str, session: str | None = None) -> None:
        """Something was run, stopped or reset: by a client, or by Home
        Assistant itself when `connection` is None."""
        now = dt_util.utcnow()
        self.last_command = Command(now, who, kind, session)
        if connection is not None:
            client = self.seen(connection, who)
            client.commands += 1
            client.last_command = now
            if session is not None:
                client.sessions.add(session)
        self.changed()

    @callback
    def _closed(self, connection: ActiveConnection) -> None:
        if (client := self.clients.pop(connection, None)) is None:
            return
        self.last_disconnected = dt_util.utcnow()
        self.last_disconnected_user = client.user
        self.log(
            "%s disconnected after %s, having run %d commands",
            client.user,
            _duration(self.last_disconnected - client.connected),
            client.commands,
        )
        self.changed()

    @callback
    def changed(self) -> None:
        for listener in list(self._listeners):
            listener()

    @callback
    def listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)


def _duration(delta: timedelta) -> str:
    seconds = int(delta.total_seconds())
    hours, rest = divmod(seconds, 3600)
    return f"{hours}h{rest // 60:02d}m" if hours else f"{rest // 60}m{rest % 60:02d}s"


@callback
def activity(hass: HomeAssistant) -> Activity:
    """The one Activity, made the first time it's asked for."""
    if (found := hass.data.get(ACTIVITY)) is None:
        found = hass.data[ACTIVITY] = Activity()
    return found
