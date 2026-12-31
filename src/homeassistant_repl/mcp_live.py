"""`ha-repl mcp live`: live mode as a Model Context Protocol server, for an
agent to look things up with, and to run any Python with `exec`. See RFC0005,
and mcp_server.py for what the two servers share.

The look-ups run none of the agent's code and none of the user's plugins, so
that a user can allow them and still be asked about `exec`. They have a
connection of their own, so they aren't held up while `exec` runs something
long.

What `exec` runs is on both sides, as in the shell (repl.py). Its session
lasts as long as this process: the local half is kept here, and the half in
Home Assistant outlives a connection closed as idle. Code there isn't stopped
by the connection going, or by nobody waiting for it any more, so it's told to
stop when the agent cancels the call, it takes too long, or this server stops.
"""

from __future__ import annotations

import ast
import asyncio
import contextlib
import json
import os
import secrets
import signal
import time
from collections.abc import Awaitable, Sequence
from pathlib import Path
from typing import Annotated, Any

import anyio
from mcp.server import MCPServer
from mcp_types import ToolAnnotations
from pydantic import Field

from .cli import inspected, limit_output, look_up
from .client import Client, HaReplError
from .config import Config
from .find import notes_on, publishable
from .hints import notes
from .mcp_server import IDLE, LOOKS, MAX_LIMIT, PRIVACY, Link, add_find_tools, explained, new_server
from .plugins import bind_context, run_plugins
from .repl import Captured, LiveSession, bind_live_rebind, connect_live
from .sql import SqlError, SqlTool

DEFAULT_ROWS = 100
# Characters in each part of what `exec` gives.
DEFAULT_OUTPUT = 20_000
# Seconds `exec` runs for, unless told otherwise, and at the very most.
DEFAULT_TIMEOUT = 30.0
MAX_TIMEOUT = 600.0
# Seconds a look-up may take inside Home Assistant.
FIND_TIMEOUT = 30.0
# Seconds to wait for code to stop once told to, how often to tell it again,
# and to wait for the session to be reset at the end.
STOP_WAIT = 5.0
STOP_AGAIN = 0.5
RESET_WAIT = 5.0

INSTRUCTIONS = f"""\
For developing and debugging Home Assistant integrations, not for running a home.
Looks things up in a running Home Assistant, and runs Python inside it.
`exec` can change anything, and what it does takes effect at once. Use the other tools for whatever they can \
answer: none of them changes anything. With `exec`, read rather than write unless the user asked for a change.
If the user refuses an `exec`, or one fails with a ShieldedError, don't look for another way to do it: tell the \
user what was refused. An entity you were told of but can't find may be hidden from you on purpose.
Run `doctor` first if a call fails for a reason other than its arguments.
{PRIVACY} Never show a token, password or key."""

RUNS = ToolAnnotations(read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=True)

# find.py's find(), for the Live Server's own `obj`, which leaves out what's
# shielded. By way of `obj.hass`, as `hass` may not be exposed. The states are
# as Home Assistant's API gives them, so that both servers' answers match.
_FIND = """\
async def look(path, limit, object_type, attributes=False, **filters):
    from homeassistant.helpers import area_registry, device_registry, entity_registry
    from homeassistant.helpers.json import json_dumps

    hass = obj.hass
    paths = sorted(obj.find_paths(path, object_type=object_type, **filters))
    found = []
    for where in paths[:limit]:
        _, owner, kind, name = where.split("/")
        if kind == "action":
            action = obj[where]
            about = await action.describe()
            found.append({
                "action": action.action_id,
                "path": where,
                "name": about["name"],
                "description": about["description"],
                "fields": about["fields"],
                "target": (about["target"] or {}) if "target" in about else None,
                "supports_response": action.supports_response,
            })
            continue
        entity_id = f"{kind}.{name}"
        entry = entity_registry.async_get(hass).async_get(entity_id)
        area_id = entry.area_id
        if area_id is None and entry.device_id:
            device = device_registry.async_get(hass).async_get(entry.device_id)
            area_id = device.area_id if device else None
        area = area_registry.async_get(hass).async_get_area(area_id) if area_id else None
        state = hass.states.get(entity_id)
        given = dict(state.attributes) if state else {}
        entity = {
            "entity_id": entity_id,
            "path": where,
            "name": given.pop("friendly_name", None),
            "state": state.state if state else None,
            "unit": given.get("unit_of_measurement"),
            "area": area.name if area else area_id,
        }
        if attributes:
            entity["attributes"] = given
        found.append(entity)
    answer = {"found": found, "total": len(paths), "truncated": len(paths) > limit}
    # For notes_on(), and only if there's something for it to say
    known = list(obj.find_paths(object_type=object_type))
    lost = not paths and not any(True for _ in obj.find_paths(path, object_type=object_type))
    owners, kinds = ({where.split("/")[place] for where in known} for place in (1, 2))
    if lost or set(filters.get("platform") or ()) - owners or set(filters.get("domain") or ()) - kinds:
        answer["known"], answer["lost"] = known, lost
    return json_dumps(answer)
"""


def find_code(**arguments: Any) -> str:
    """The code `find` runs in Home Assistant: always the same, but for one
    string literal holding the arguments as JSON."""
    return f"{_FIND}\nimport json\nawait look(**json.loads({json.dumps(arguments)!r}))"


class LiveHome(Link):
    """Home Assistant as live mode has it: looked at on this connection, and
    with code run in it on the `runner`'s."""

    live = True
    which = "and not a disabled one, or one the user has hidden."

    def __init__(
        self,
        server: str | None,
        token: str | None,
        config: Config,
        *,
        session: str | None = None,
        plugins: Sequence[Path] = (),
        auto_await: bool = True,
        idle: float = IDLE,
    ) -> None:
        super().__init__(server, token, config, idle)
        self.runner = Runner(server, token, config, session=session, plugins=plugins, auto_await=auto_await, idle=idle)
        # Not the runner's, which is busy for as long as its code runs, and
        # has whatever that code left in it.
        self._session = f"mcp-{secrets.token_hex(4)}-find"

    async def find(self, path: str, *, object_type: str, limit: int, **filters: Any) -> dict[str, Any]:
        """As find.py's, less what's hidden from shells."""
        code = find_code(path=path, limit=limit, object_type=object_type, **filters)
        async with self.use() as client:
            result = await client.call(
                "ha_repl_server/exec", code=code, session=self._session, timeout=FIND_TIMEOUT, auto_await=False
            )
            await client.call("ha_repl_server/reset", session=self._session)
        if error := result["error"]:
            raise HaReplError(_worded(error))
        if (text := result["value_tree"]) is None:
            raise HaReplError("too much to send: ask for fewer, with a lower limit or more filters")
        answer = json.loads(text)
        known, lost = answer.pop("known", None), answer.pop("lost", False)
        answer["notes"] = [] if known is None else notes_on(path, known, object_type, lost=lost, **filters)
        for thing in answer["found"]:
            if "attributes" in thing:
                thing["attributes"] = publishable(thing["attributes"])
        return answer

    async def inspect(self, expression: str) -> dict[str, Any]:
        """As `ha-repl --json inspect`, but with no plugins run."""
        async with self.use() as client:
            live = await connect_live(client, self.runner.session)
            try:
                return inspected(*await look_up(live, expression))
            finally:
                if api := live.local.globals_["hass_api"]:
                    await api.__aexit__(None, None, None)  # its own connections

    async def sql(self, query: str, limit: int) -> dict[str, Any]:
        """As `ha-repl --json sql`."""
        async with self.use() as client:
            tool = await SqlTool.connect(client)
            try:
                return (await tool(query, max_rows=limit)).json_data()
            except SqlError as err:
                problem = ". ".join([str(err), *notes(err)])
        # Out here, as there's nothing wrong with the connection.
        raise HaReplError(problem)

    async def close(self) -> None:
        await self.runner.close()
        await super().close()


def _worded(error: dict[str, Any]) -> str:
    """An error from inside Home Assistant, as find() words its own."""
    message = error["message"]
    if error["type"] == "PatternError":
        message = f"not a regular expression: {message}"
    elif error["type"] == "KeyError":
        # Its text is the repr of what it was given.
        with contextlib.suppress(ValueError, SyntaxError):
            message = str(ast.literal_eval(message))
    elif error["type"] != "ValueError":
        message = f"{error['type']}: {message}"
    return ". ".join([message, *error.get("notes", [])])


class Runner(Link):
    """Runs the agent's code, one piece at a time, in a session that lasts."""

    def __init__(
        self,
        server: str | None,
        token: str | None,
        config: Config,
        *,
        session: str | None,
        plugins: Sequence[Path],
        auto_await: bool,
        idle: float,
    ) -> None:
        super().__init__(server, token, config, idle)
        # One the user named may have more in it than what's run here, so
        # only one made up for this process is reset at the end.
        self._own = session is None
        self.session = session or f"mcp-{secrets.token_hex(4)}"
        self._plugins = plugins
        self._auto_await = auto_await
        self._live: LiveSession | None = None
        self._ready = False  # the plugins have been run
        # The shell's own objects in the session that hold a connection or token
        self._sql: SqlTool | None = None
        self._api: Any = None
        self._reconnects = 0
        self._running: asyncio.Future[Any] | None = None

    async def run(self, code: str, timeout: float, max_output: int) -> dict[str, Any]:
        """As `ha-repl --json exec`, stopping the code in Home Assistant if
        it takes longer than `timeout`, or this is cancelled."""
        async with self.use() as client:
            live = await self._session(client)
            if not self._ready:
                await self._stoppable(live, run_plugins(self._plugins, live.run_quiet))
                self._ready = True
            live.capture = capture = Captured()
            live.timeout = timeout
            start = time.perf_counter()
            try:
                await self._stoppable(live, live.run(code), timeout)
            except TimeoutError as err:
                capture.fail("TimeoutError", f"timed out after {timeout:g}s{err}")
            except asyncio.CancelledError:
                if (task := asyncio.current_task()) is not None and task.cancelling():
                    raise
                capture.fail("CancelledError", "the code cancelled itself")
            finally:
                live.capture = live.timeout = None
            return limit_output(capture.as_result(time.perf_counter() - start), max_output)

    async def close(self) -> None:
        if (running := self._running) is not None and self._live is not None:
            await self._stop(self._live, running)
        if self._own and self._live is not None:
            with anyio.move_on_after(RESET_WAIT), contextlib.suppress(HaReplError):
                async with self.use() as client:
                    await client.call("ha_repl_server/reset", session=self.session)
        await super().close()

    async def _session(self, client: Client) -> LiveSession:
        """The session, on this connection. What the agent has in it may use
        `sql` and `hass_api`, so those are given the new connection and token
        rather than replaced."""
        if (live := self._live) is None:
            live = await connect_live(client, self.session, auto_await=self._auto_await)
            self._sql = live.local.globals_.get("sql")
            self._api = live.local.globals_["hass_api"]
            bind_context(live.local.globals_, "exec", self.name)
            bind_live_rebind(live, self._plugins)
            self._live = live
        elif live.client is not client or client.reconnects != self._reconnects:
            live.client = client
            if self._sql is not None:
                self._sql.client = client
            if self._api is not None:
                self._api.token = client.token
            before = live.remote_names - {"_"}
            await live.refresh_remote_names()
            if before - live.remote_names:
                # Home Assistant restarted, taking what the plugins put there.
                self._ready = False
        self._reconnects = client.reconnects
        return live

    async def _disconnect(self) -> None:
        # Nor is the token kept by what the agent's code can reach.
        if self._live is not None:
            self._live.client = None
        if self._sql is not None:
            self._sql.client = None
        if self._api is not None:
            self._api.token = ""  # nosec B105 - no password, but the lack of one
        await super()._disconnect()

    async def _stoppable(self, live: LiveSession, work: Awaitable[Any], timeout: float | None = None) -> None:
        """Await `work`, which runs code in `live`, and see that the code has
        stopped if `work` is given up on. Raises TimeoutError if it was for
        taking too long, saying so if the code wouldn't stop."""
        self._running = running = asyncio.ensure_future(work)
        stopped = True
        try:
            await asyncio.wait({running}, timeout=timeout)
            if running.done():
                running.result()
                return
        finally:
            if not running.done():
                stopped = await self._stop(live, running)
            self._running = None
        raise TimeoutError("" if stopped else ", and didn't stop when told to, so may still be running")

    async def _stop(self, live: LiveSession, running: asyncio.Future[Any]) -> bool:
        """Stop the code `running` in `live`, wherever it is now. Whether it did."""
        # Shielded, as the call this is part of may be cancelled already.
        with anyio.move_on_after(STOP_WAIT, shield=True):
            while not running.done() and live.interrupt():
                # Again, as one that gets there before the code has started
                # finds nothing to stop.
                await asyncio.wait({running}, timeout=STOP_AGAIN)
        stuck = not running.done() and live.interrupt()
        running.cancel()
        with anyio.move_on_after(STOP_AGAIN, shield=True):
            await asyncio.wait({running})
        return not stuck and running.done()


def build_live(home: LiveHome) -> MCPServer:
    """The live mode server and its tools."""
    server = new_server(home, "ha-repl-live", "Home Assistant REPL (live)", INSTRUCTIONS)
    add_find_tools(server, home)

    @server.tool(title="Inspect a name", annotations=LOOKS)
    async def inspect(
        expression: Annotated[
            str,
            Field(
                description="A name, with any attributes and `[...]` after it, such as `hass.states.async_set`. "
                "The code behind an integration's own action is `hass.services._services['mqtt']['dump'].job.target`"
            ),
        ],
    ) -> dict[str, Any]:
        """Say what an expression names in Home Assistant, without running it.

        `doc` has its type, signature and docstring, and `source` its file and line, with a GitHub link at the
        version running. Either is null if it can't be told without running something, such as a call, and
        `notes` says so if both are. Variables that `exec` left inside Home Assistant can be inspected too."""
        with explained():
            return await home.inspect(expression)

    @server.tool(title="Query the recorder", annotations=LOOKS)
    async def sql(
        query: Annotated[
            str,
            Field(
                description="One SELECT. Besides the recorder's own tables there are `state_history`, "
                "`event_history`, `statistics_history` and `statistics_short_term_history`, with the names joined on"
            ),
        ],
        limit: Annotated[int, Field(ge=1, le=MAX_LIMIT, description="The most rows to fetch")] = DEFAULT_ROWS,
    ) -> dict[str, Any]:
        """Run one SELECT on the recorder's database, for the history of states, events and statistics.

        `truncated` is whether there were more rows than `limit`. For an entity's present state, use
        `find_entities`."""
        with explained():
            return await home.sql(query, limit)

    @server.tool(name="exec", title="Run Python", annotations=RUNS)
    async def exec_(
        code: Annotated[str, Field(description="Python, with `await` allowed at the top level")],
        timeout: Annotated[
            float, Field(gt=0, le=MAX_TIMEOUT, description="Seconds after which to stop it")
        ] = DEFAULT_TIMEOUT,
        max_output: Annotated[
            int, Field(ge=1, description="Characters to cut each of `stdout`, `value` and the error's text to")
        ] = DEFAULT_OUTPUT,
    ) -> dict[str, Any]:
        """Run any Python in a running Home Assistant. It can change anything, and takes effect at once.

        A statement that uses `hass` or `obj` runs inside Home Assistant. Everything else, `sql` and `hass_api`
        included, runs in this server's own process, and only plain data crosses between the two. Variables
        last from one call to the next.

        `value` is the last expression's, and `error` what was raised, or null. It stops at the first statement
        that fails, with those before it already run. One inside Home Assistant that never waits, such as an
        endless loop, holds all of it up until `timeout`, so keep that short if it might not end."""
        with explained():
            return await home.runner.run(code, timeout, max_output)

    return server


async def serve_live(home: LiveHome) -> None:
    """Serve until standard input ends, or this process is told to stop."""
    loop = asyncio.get_running_loop()
    leaving: list[asyncio.Task[None]] = []

    def leave() -> None:
        # Some agents only send a signal. Straight out, once what's in Home
        # Assistant is seen to, as a thread is still waiting for input.
        if not leaving:
            leaving.append(loop.create_task(home.close()))
            leaving[0].add_done_callback(lambda _: os._exit(0))

    for number in (signal.SIGINT, signal.SIGTERM):
        with contextlib.suppress(NotImplementedError):  # on Windows
            loop.add_signal_handler(number, leave)
    await build_live(home).run_stdio_async()
