"""`ha-repl mcp`: Home Assistant for an agent, as a Model Context Protocol
server over standard input and output. This is the API mode one, to look
things up with, and what it shares with live mode's (mcp_live.py).

None of its tools runs code, a plugin or an action, so there is nothing here
that can change Home Assistant. See RFC0005.

It lasts as long as the agent's session does, where a command lasts seconds.
So a connection is made only when there's something to ask, and closed when
there has been nothing for a while, and the token is resolved again for the
next: one that came from a `token_command` isn't kept after it's been taken
back.

Needs the `mcp` extra, so only cli.py's `mcp` command imports this.

Standard output belongs to the protocol. Anything for a person to read goes
to standard error.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncGenerator, Generator
from typing import Annotated, Any, Protocol

import anyio
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from . import doctor
from .api_objtree import ApiObjTree, Cache
from .client import Client, HaReplError, client_version
from .config import Config, resolve_connection
from .events import find_events as look_up_events
from .events import listeners
from .find import DEFAULT_LIMIT, find

# Seconds without a question after which the connection is closed.
IDLE = 300.0
# Seconds to wait for a connection to close, which nothing else may cut short.
CLOSE_WAIT = 5.0
MAX_LIMIT = 1000
# Fewer than of entities, as each comes with all of its fields.
DEFAULT_ACTIONS = 20

PRIVACY = """\
What these tools return goes to the model provider. Ask the user before looking up `person` or \
`device_tracker` entities, or anything else that says where people are, as attributes can, and fetch only what \
the task needs."""

INSTRUCTIONS = f"""\
For developing and debugging Home Assistant integrations, not for running a home.
Looks things up in a running Home Assistant, through its API. Nothing here can change it.
Run `doctor` first if a call fails for a reason other than its arguments.
{PRIVACY}"""

LOOKS = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


class Link:
    """A connection to the Home Assistant being asked, open only while it is."""

    # Whether `doctor` looks at the Live Server too
    live = False

    def __init__(self, server: str | None, token: str | None, config: Config, idle: float = IDLE) -> None:
        # The config is as it was at the start, so which server this is can't
        # change under the agent. Only the token is looked up again.
        self.server = server
        self.token = token
        self.config = config
        self.idle = idle
        # What the server is called in the config, once connected to
        self.name: str | None = None
        self._client: Client | None = None
        self._lock = asyncio.Lock()
        self._closing: asyncio.Task[None] | None = None

    @contextlib.asynccontextmanager
    async def use(self) -> AsyncGenerator[Client]:
        """The connection, made if there isn't one, for one caller at a time -
        so it can't be closed as idle with something still running on it."""
        async with self._lock:
            if self._closing is not None:
                self._closing.cancel()
                self._closing = None
            try:
                yield self._client or await self._connect()
            except BaseException:
                # Start again next time, with the token as it is by then.
                await self._disconnect()
                raise
            self._closing = asyncio.create_task(self._close_when_idle())

    async def check(self) -> dict[str, Any]:
        """What `ha-repl doctor` says of what this mode needs."""
        checks = await asyncio.to_thread(doctor.examine, self.server, self.token, config=self.config, live=self.live)
        return doctor.as_dict(checks)

    async def listening(self) -> dict[str, int] | HaReplError:
        """The listeners each event type has, or why that can't be told: the
        catalogue is worth having without them."""
        try:
            async with self.use() as client:
                return await listeners(client.url, client.token)
        except HaReplError as err:
            return err

    async def close(self) -> None:
        if self._closing is not None:
            self._closing.cancel()
        async with self._lock:
            await self._disconnect()

    async def _connect(self) -> Client:
        # In a thread, since a token_command can take its time.
        connection = await asyncio.to_thread(resolve_connection, self.server, self.token, self.config)
        self.name = connection.name
        self._client = Client(connection.url, connection.token)
        return await self._client.open()

    async def _disconnect(self) -> None:
        client, self._client = self._client, None
        if client is not None:
            # Shielded, or the cancelled call this may be part of would leave it open.
            with anyio.move_on_after(CLOSE_WAIT, shield=True):
                await client.close()

    async def _close_when_idle(self) -> None:
        await asyncio.sleep(self.idle)
        async with self._lock:
            self._closing = None
            await self._disconnect()


class Home(Link):
    """Home Assistant as API mode has it."""

    # What to say of the entities `find` goes through
    which = "and a disabled one has no state."

    async def tree(self, *, actions: bool = False) -> ApiObjTree:
        """Home Assistant's entities, or its `actions`, as they are now. Not
        kept for a while, as the shell's are by its `ttl`: an agent looks
        again to see what a change did. Only the kind asked for is there, so
        neither is held up by the other, or fails with it."""
        async with self.use() as client:
            cache = Cache(client, 0, with_actions=False)
            await (cache.refresh_actions() if actions else cache.refresh())
            return ApiObjTree(cache)

    async def find(self, path: str, *, object_type: str, limit: int, **filters: Any) -> dict[str, Any]:
        tree = await self.tree(actions=object_type == "action")
        return find(tree, path, object_type=object_type, limit=limit, **filters)


@contextlib.contextmanager
def explained() -> Generator[None]:
    """What goes wrong, as an error the agent is shown the text of."""
    try:
        yield
    except HaReplError as err:
        raise ToolError(str(err)) from err


def new_server(home: Link, name: str, title: str, instructions: str) -> MCPServer:
    """A server with only `doctor` as yet, that lets go of `home` when it stops."""

    @contextlib.asynccontextmanager
    async def lifespan(_: MCPServer) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            await home.close()

    server = MCPServer(
        name,
        title=title,
        instructions=instructions,
        version=client_version(),
        lifespan=lifespan,
        log_level="WARNING",
    )

    @server.tool(name="doctor", title="Check the setup", annotations=LOOKS)
    async def check_setup() -> dict[str, Any]:
        """Check the configuration, connection and token this server uses.

        `ok` is false if a check failed, and its `hint` says what to do. Tell the user, rather than
        changing their setup."""
        return await home.check()

    return server


_FIND_ENTITIES = """\
Find Home Assistant's entities, with their present state, unit and area.

Filters narrow each other, and values within one are alternatives. `total` is how many there are,
and `truncated` whether that's more than were returned. `notes` says so if nothing has the domain,
integration or path given, which may be mistyped. Only entities in the entity registry are found,"""


class Findable(Protocol):
    """What the find tools need of either mode's Home Assistant."""

    which: str

    async def find(self, path: str, *, object_type: str, limit: int, **filters: Any) -> dict[str, Any]: ...

    async def listening(self) -> dict[str, int] | HaReplError: ...


def add_find_tools(server: MCPServer, home: Findable) -> None:
    """The three find tools, which take and give the same in either mode."""

    @server.tool(title="Find entities", description=f"{_FIND_ENTITIES} {home.which}", annotations=LOOKS)
    async def find_entities(
        path: Annotated[
            str,
            Field(
                description="An entity id, a path of /integration/domain/name or the start of one, or a regular "
                "expression for either, matched from its start: `sensor.shed_.*`, `/mqtt/light`. "
                "Every entity if left out."
            ),
        ] = "/",
        domain: Annotated[list[str] | None, Field(description="Entity domains, such as `light`")] = None,
        integration: Annotated[
            list[str] | None, Field(description="Integrations the entities come from, such as `mqtt`")
        ] = None,
        area: Annotated[list[str] | None, Field(description="Areas, by name or id")] = None,
        label: Annotated[list[str] | None, Field(description="Labels, by name or id")] = None,
        attributes: Annotated[
            bool,
            Field(
                description="Also give each entity's state attributes, less any credentials: what it supports, such "
                "as a light's `supported_color_modes`, and details such as its brightness"
            ),
        ] = False,
        limit: Annotated[int, Field(ge=1, le=MAX_LIMIT, description="The most to return")] = DEFAULT_LIMIT,
    ) -> dict[str, Any]:
        with explained():
            return await home.find(
                path,
                object_type="entity",
                limit=limit,
                attributes=attributes,
                domain=domain,
                platform=integration,
                area=area,
                label=label,
            )

    @server.tool(title="Find actions", annotations=LOOKS)
    async def find_actions(
        path: Annotated[
            str,
            Field(
                description="An action, a path of /integration/action/name or the start of one, or a regular "
                "expression for either, matched from its start: `light.turn_on`, `.*reload`. "
                "Every action if left out."
            ),
        ] = "/",
        integration: Annotated[
            list[str] | None, Field(description="Integrations whose actions they are, such as `mqtt`")
        ] = None,
        limit: Annotated[int, Field(ge=1, le=MAX_LIMIT, description="The most to return")] = DEFAULT_ACTIONS,
    ) -> dict[str, Any]:
        """Find Home Assistant's actions (services), and what each one takes. This describes them, and can't run one.

        `fields` has each field's description, whether it's required, and the selector for its values. For what
        one entity supports, use `find_entities` with `attributes`.
        `target` is what it can act on: null if it takes no target, and empty if it takes any.
        `supports_response` is whether it gives data back: `none`, `optional` or `only`.
        `total` is how many there are, and `truncated` whether that's more than were returned. `notes` says so if
        nothing has the integration or path given, which may be mistyped."""
        with explained():
            return await home.find(path, object_type="action", limit=limit, platform=integration)

    @server.tool(title="Find events", annotations=LOOKS)
    async def find_events(
        path: Annotated[
            str,
            Field(
                description="An event type, its constant's name, or a regular expression for either, matched from "
                "its start: `state_changed`, `EVENT_TIMER_.*`, `.*button`. Every event if left out."
            ),
        ] = "/",
        integration: Annotated[
            list[str] | None,
            Field(description="Integrations that fire them, such as `hue`. Core's own are from `homeassistant`"),
        ] = None,
        limit: Annotated[int, Field(ge=1, le=MAX_LIMIT, description="The most to return")] = DEFAULT_ACTIONS,
    ) -> dict[str, Any]:
        """Find the event types Home Assistant fires on its bus. Look here before listening for one, as Home
        Assistant accepts any name, and a listener for a wrong one never runs.

        They're from a catalogue made from the source of Home Assistant `catalogue_release`, which doesn't cover
        custom integrations. `constant` is where to import its name from, and `certain` is false if it's only
        probably fired. `listeners` is how many it has in the running Home Assistant now, and one that's listened
        for but isn't in the catalogue has `catalogued` false. `release` is `upcoming` for one that's not in a
        release yet, and `going` for one that the next hasn't got. Read `notes`: it says if a name is something
        else, such as an event entity's `event_type`, or may be mistyped. The data an event carries isn't here."""
        with explained():
            return look_up_events(path, integration=integration, limit=limit, listening=await home.listening())


def build(home: Home) -> MCPServer:
    """The API mode server and its tools."""
    server = new_server(home, "ha-repl", "Home Assistant REPL", INSTRUCTIONS)
    add_find_tools(server, home)
    return server


async def serve(home: Home) -> None:
    await build(home).run_stdio_async()
