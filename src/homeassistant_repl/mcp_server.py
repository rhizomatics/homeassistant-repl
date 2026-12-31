"""`ha-repl mcp`: API mode as a Model Context Protocol server, over standard
input and output, for an agent to look things up with.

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
from collections.abc import AsyncGenerator
from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field

from . import doctor
from .api_objtree import ApiObjTree, Cache
from .client import Client, HaReplError, client_version
from .config import Config, resolve_connection
from .find import DEFAULT_LIMIT, find

# Seconds without a question after which the connection is closed.
IDLE = 300.0
MAX_LIMIT = 1000
# Fewer than of entities, as each comes with all of its fields.
DEFAULT_ACTIONS = 20

INSTRUCTIONS = """\
Looks things up in a running Home Assistant, through its API. Nothing here can change it.
Run `doctor` first if a call fails for a reason other than its arguments.
What these tools return goes to the model provider. Ask the user before looking up `person` or \
`device_tracker` entities, or anything else that says where people are, and fetch only what the task needs."""


class Home:
    """The Home Assistant being asked, connected to only while it is."""

    def __init__(self, server: str | None, token: str | None, config: Config, ttl: float, idle: float = IDLE) -> None:
        # The config is as it was at the start, so which server this is can't
        # change under the agent. Only the token is looked up again.
        self.server = server
        self.token = token
        self.config = config
        self.ttl = ttl
        self.idle = idle
        self._client: Client | None = None
        self._cache: Cache | None = None
        self._lock = asyncio.Lock()
        self._closing: asyncio.Task[None] | None = None

    async def tree(self, *, actions: bool = False) -> ApiObjTree:
        """Home Assistant's entities, or its `actions`, no older than `ttl`.
        Only the kind asked for is sure to be there: neither is held up by
        the other, or fails with it."""
        async with self._lock:
            if self._closing is not None:
                self._closing.cancel()
                self._closing = None
            try:
                if self._cache is None:
                    self._cache = Cache(await self._connect(), self.ttl, with_actions=False)
                if actions:
                    if self._cache.actions_are_stale():
                        await self._cache.refresh_actions()
                elif self._cache.is_stale():
                    await self._cache.refresh()
            except BaseException:
                # Start again next time, with the token as it is by then.
                await self._disconnect()
                raise
            self._closing = asyncio.create_task(self._close_when_idle())
            return ApiObjTree(self._cache)

    async def check(self) -> dict[str, Any]:
        """What `ha-repl doctor` says of what API mode needs."""
        checks = await asyncio.to_thread(doctor.examine, self.server, self.token, config=self.config, live=False)
        return doctor.as_dict(checks)

    async def close(self) -> None:
        if self._closing is not None:
            self._closing.cancel()
        async with self._lock:
            await self._disconnect()

    async def _connect(self) -> Client:
        # In a thread, since a token_command can take its time.
        connection = await asyncio.to_thread(resolve_connection, self.server, self.token, self.config)
        self._client = Client(connection.url, connection.token)
        return await self._client.open()

    async def _disconnect(self) -> None:
        client, self._client, self._cache = self._client, None, None
        if client is not None:
            await client.close()

    async def _close_when_idle(self) -> None:
        await asyncio.sleep(self.idle)
        async with self._lock:
            self._closing = None
            await self._disconnect()


def build(home: Home) -> MCPServer:
    """The server and its tools."""

    @contextlib.asynccontextmanager
    async def lifespan(_: MCPServer) -> AsyncGenerator[None]:
        try:
            yield
        finally:
            await home.close()

    server = MCPServer(
        "ha-repl",
        title="Home Assistant REPL",
        instructions=INSTRUCTIONS,
        version=client_version(),
        lifespan=lifespan,
        log_level="WARNING",
    )
    looks = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)

    @server.tool(name="doctor", title="Check the setup", annotations=looks)
    async def check_setup() -> dict[str, Any]:
        """Check the configuration, connection and token this server uses.

        `ok` is false if a check failed, and its `hint` says what to do. Tell the user, rather than
        changing their setup."""
        return await home.check()

    @server.tool(title="Find entities", annotations=looks)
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
        limit: Annotated[int, Field(ge=1, le=MAX_LIMIT, description="The most to return")] = DEFAULT_LIMIT,
    ) -> dict[str, Any]:
        """Find Home Assistant's entities, with their present state, unit and area.

        Filters narrow each other, and values within one are alternatives. `total` is how many there are,
        and `truncated` whether that's more than were returned. Only entities in the entity registry are
        found, and a disabled one has no state."""
        try:
            tree = await home.tree()
            return find(
                tree,
                path,
                domain=domain,
                platform=integration,
                area=area,
                label=label,
                object_type="entity",
                limit=limit,
            )
        except HaReplError as err:
            raise ToolError(str(err)) from err

    @server.tool(title="Find actions", annotations=looks)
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

        `fields` has each field's description, whether it's required, and the selector for its values.
        `target` is what it can act on: null if it takes no target, and empty if it takes any.
        `supports_response` is whether it gives data back: `none`, `optional` or `only`.
        `total` is how many there are, and `truncated` whether that's more than were returned."""
        try:
            tree = await home.tree(actions=True)
            return find(tree, path, platform=integration, object_type="action", limit=limit)
        except HaReplError as err:
            raise ToolError(str(err)) from err

    return server


async def serve(home: Home) -> None:
    await build(home).run_stdio_async()
