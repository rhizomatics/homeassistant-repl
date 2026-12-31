"""ha-repl - run Python against a live Home Assistant.

  ha-repl                                         interactive API client shell (default)
                                                    `obj` only, read-only, no Marketplace component needed
  ha-repl live                                    interactive custom-component shell
                                                    local Python with `sql` + `hass_api`; anything
                                                    using `hass`/`obj` runs inside Home Assistant;
                                                    needs the ha_repl_server component
  ha-repl exec 'hass.states.get("sun.sun")'       run a snippet the way the live shell would
  ha-repl exec 'sql("select ...").show()'           (local Python + sql, hass/obj inside HA)
  ha-repl --json exec 'sql("select ...")'         result as JSON: {stdout, value, error, ...};
                                                    a sql result's value is {columns, rows, ...}
  ha-repl exec -f snippet.py                      run a file
  ha-repl find --domain light --area Kitchen      look up entities and actions, without the component
  ha-repl find --type event 'timer.*'             look up the events Home Assistant fires
  ha-repl sql 'select ...'                        query the recorder, and run nothing else
  ha-repl mcp                                     serve look ups to an agent, as an MCP server
  ha-repl mcp live                                the same with inspect, sql and exec as well: it can
                                                    change anything; needs the ha_repl_server component
  ha-repl exec - <<'EOF' ... EOF                  read the snippet from stdin
  ha-repl reset / ha-repl sessions                manage live-mode server-side sessions
  ha-repl --server house live                     connect to a server named in config.toml
  ha-repl servers                                 list the servers configured
  ha-repl doctor                                  check the configuration, connection, token and
                                                    Live Server, and say what to do about any problem
  ha-repl trust                                   allow this repo's .ha-repl directory
  ha-repl scratch start                           start a throwaway Home Assistant on this machine, with
                                                    demo devices, a token and the ha_repl_server component:
                                                    used if no other server is set, or as --server scratch
  ha-repl scratch start --component PATH          with the integration you're working on in it too
  ha-repl scratch restart / status / stop         pick up changed code, see what's running, delete it

Connection: HASS_SERVER (default http://homeassistant.local:8123), HASS_TOKEN, HASS_SESSION.
Both HASS_SERVER/HASS_TOKEN also fall back to a `.env` file in the current directory, below real env vars.
Configuration: ~/.config/ha-repl/config.toml names servers, so --server/HASS_SERVER can be a name
as well as a URL, and `default` picks one when neither is given. Python files in
~/.config/ha-repl/plugins/ run at the start of every session, exec included (--no-plugins skips them).
A repo's own .ha-repl/ directory is layered over both, once allowed with `ha-repl trust`.
API client mode: --ttl seconds before the cached snapshot is refreshed (default 30).
Exit status of exec is 1 when the snippet raised, of sql when the query failed, and 2 on connection/usage errors. Of doctor, 1 if a
check failed.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import time
from typing import TYPE_CHECKING, Any

from rich.pretty import Pretty

from . import scratch
from .client import Client, HaReplError
from .config import (
    REPO_DIR,
    Config,
    Connection,
    display_path,
    find_repo_dir,
    load_config,
    resolve_connection,
    trust,
)
from .find import DEFAULT_LIMIT
from .local_session import console, error_console, no_color
from .render import decode_value, remote_traceback
from .scratch import HOURS, MAX_HOURS
from .sql import DEFAULT_MAX_ROWS

if TYPE_CHECKING:
    from .complete import Doc, Source
    from .repl import LiveSession


def main() -> None:
    args = _parser().parse_args()
    try:
        sys.exit(_run(args))
    except HaReplError as err:
        print(f"ha-repl: {err}", file=sys.stderr)
        sys.exit(2)
    except KeyboardInterrupt:
        sys.exit(130)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ha-repl",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--server",
        default=None,
        help="a server named in config.toml, or a URL; defaults to $HASS_SERVER, then config.toml's `default`",
    )
    parser.add_argument(
        "--token",
        default=None,
        help="defaults to the named server's own token, or $HASS_TOKEN for a URL",
    )
    parser.add_argument(
        "-s",
        "--session",
        default=None,
        help="defaults to $HASS_SESSION, then config.toml's `session`, then 'default'",
    )
    parser.add_argument("--json", action="store_true", help="print raw JSON results")
    parser.add_argument(
        "--ttl",
        type=float,
        default=None,
        help="API client mode: seconds before the cached snapshot is refreshed (default: 30)",
    )
    parser.add_argument(
        "--auto-await",
        action=argparse.BooleanOptionalAction,
        default=None,
        help="--no-auto-await: don't automatically await a call you forgot to "
        "`await` - report it as an unawaited coroutine instead, as plain Python would",
    )
    parser.add_argument("--no-plugins", action="store_true", help="don't run the plugins")
    sub = parser.add_subparsers(dest="command")

    exec_ = sub.add_parser("exec", help="run code and print output and result (live mode only)")
    exec_.add_argument("code", nargs="?", help="code to run, or - for stdin")
    exec_.add_argument("-f", "--file", help="run the contents of a file")
    exec_.add_argument("-t", "--timeout", type=float, help="cancel after N seconds")
    exec_.add_argument("--reset", action="store_true", help="reset the session before running")
    exec_.add_argument(
        "--max-output",
        type=_positive,
        metavar="N",
        help="with --json: cut each of stdout, value and the error's text to N characters, "
        "saying how many were left out",
    )

    inspect_ = sub.add_parser(
        "inspect",
        help="what an expression names - its type, signature and docstring - found "
        "without running it, and decided where as exec would (live mode only)",
    )
    inspect_.add_argument("expression", help="a name or attribute chain, e.g. hass.states")
    inspect_.add_argument(
        "--source",
        action="store_true",
        help="also where its source is, with a GitHub link at the version running",
    )

    find_ = sub.add_parser(
        "find",
        help="look up entities, actions and events, as obj.find() does in API mode: no Marketplace component needed",
    )
    find_.add_argument(
        "path",
        nargs="?",
        default="/",
        help="an entity id, a path such as /mqtt/light, or a regular expression for either (default: everything). "
        "With --type event, an event type, its constant, or a regular expression for either",
    )
    for name, what in (
        ("domain", "an entity domain, such as light"),
        ("platform", "the integration it comes from, such as mqtt"),
        ("area", "an area, by name or id"),
        ("label", "a label, by name or id"),
    ):
        find_.add_argument(f"--{name}", action="append", help=f"{what}; can be given more than once")
    find_.add_argument(
        "--type",
        choices=("entity", "action", "event"),
        help="only entities, or only actions; or the event types Home Assistant fires, which aren't found otherwise",
    )
    find_.add_argument(
        "--attributes",
        action="store_true",
        help="also each entity's state attributes, such as what it supports and its brightness, less any credentials",
    )
    find_.add_argument("--limit", type=_positive, default=DEFAULT_LIMIT, help="the most to show (default: %(default)s)")

    sql_ = sub.add_parser("sql", help="run one SELECT on the recorder's database; needs the ha_repl_server component")
    sql_.add_argument("query", help="the query, or - for stdin")
    sql_.add_argument(
        "--max-rows", type=_positive, default=DEFAULT_MAX_ROWS, help="the most to fetch (default: %(default)s)"
    )
    sql_.add_argument("--raw", action="store_true", help="leave values as the database has them")

    mcp_ = sub.add_parser(
        "mcp",
        help="serve look ups to an agent, as a Model Context Protocol server on stdin and stdout, or "
        "with `live` any Python too; needs the `mcp` extra",
    )
    mcp_.add_argument(
        "mode",
        nargs="?",
        choices=("api", "live"),
        default="api",
        help="api (the default) can't change anything; live has inspect, sql and exec as well, so it can, "
        "and needs the ha_repl_server component",
    )

    sub.add_parser(
        "api",
        help="interactive API client shell (the default): obj only, no Marketplace component needed",
    )
    sub.add_parser(
        "live",
        help="interactive custom-component shell: local Python + sql, with hass + obj "
        "run inside Home Assistant; needs the ha_repl_server component",
    )
    sub.add_parser("reset", help="discard the live-mode session's variables")
    sub.add_parser("sessions", help="list live-mode sessions on the server")
    sub.add_parser("servers", help="list the servers named in config.toml")
    sub.add_parser(
        "doctor",
        help="check the configuration, connection, token and Live Server - without running any code",
    )
    sub.add_parser("trust", help=f"allow this repo's {REPO_DIR} directory, as it stands now")
    _scratch_parser(sub.add_parser("scratch", help="a throwaway Home Assistant on this machine, one for each project"))
    return parser


def _scratch_parser(parser: argparse.ArgumentParser) -> None:
    sub = parser.add_subparsers(dest="action", required=True)
    start = sub.add_parser(
        "start", help="start one, with demo devices and the ha_repl_server component, and wait until it's ready"
    )
    start.add_argument(
        "--component",
        action="append",
        default=[],
        metavar="PATH",
        help="an integration to have in it, such as custom_components/mything; can be given more than once",
    )
    start.add_argument("--ha-version", metavar="VERSION", help="the Home Assistant to use (default: the latest)")
    start.add_argument(
        "--hours",
        type=_hours,
        default=HOURS,
        help="how long before it's stopped and deleted (default: %(default)g); starting it again begins them again",
    )
    sub.add_parser("restart", help="restart it, to pick up changed code or configuration.yaml")
    sub.add_parser("status", help="where it is, and how long it has left; exit status 1 if there isn't one")
    sub.add_parser("stop", help="stop it and delete everything in it")


def _hours(text: str) -> float:
    try:
        number = float(text)
    except ValueError:
        number = 0.0
    if not 0 < number <= MAX_HOURS:
        raise argparse.ArgumentTypeError(f"must be a number of hours, up to {MAX_HOURS:g}")
    return number


def _positive(text: str) -> int:
    if not text.isdecimal() or (number := int(text)) < 1:
        raise argparse.ArgumentTypeError("must be a whole number, 1 or more")
    return number


def _run(args: argparse.Namespace) -> int:
    if args.command == "trust":
        return _trust()
    if args.command == "doctor":
        return _doctor(args)
    if args.command == "scratch":
        return _scratch(args)
    if args.command == "exec" and args.max_output and not args.json:
        raise HaReplError("--max-output needs --json")
    config = load_config()
    for warning in config.warnings:
        print(f"ha-repl: {warning}", file=sys.stderr)
    if args.command == "servers":
        return _servers(args, config)

    # The one asked for, by flag or environment, if there was one
    session = args.session or os.environ.get("HASS_SESSION")
    # Each setting: the flag, then (for the session) the environment, then
    # config.toml, then the built-in default.
    if args.session is None:
        args.session = session or config.session or "default"
    if args.ttl is None:
        args.ttl = 30.0 if config.ttl is None else float(config.ttl)
    if args.auto_await is None:
        args.auto_await = config.auto_await is not False
    args.plugins = [] if args.no_plugins else config.plugins
    if args.command == "mcp":
        try:
            from .mcp_live import LiveHome, serve_live
            from .mcp_server import Home, serve
        except ImportError as err:
            raise HaReplError(
                f"`ha-repl mcp` needs the `mcp` extra: install homeassistant-repl[mcp] ({err.name} is missing)"
            ) from err

        if args.mode == "live":
            home = LiveHome(
                args.server,
                args.token,
                config,
                session=session,
                plugins=args.plugins,
                auto_await=args.auto_await,
            )
            asyncio.run(serve_live(home))
        else:
            asyncio.run(serve(Home(args.server, args.token, config)))
        return 0
    if args.command == "find" and args.type == "event":
        return asyncio.run(_find_events(args, config))
    connection = resolve_connection(args.server, args.token, config)
    args.server_name = connection.name
    return asyncio.run(_dispatch(args, connection))


def _trust() -> int:
    directory = find_repo_dir()
    if directory is None:
        raise HaReplError(f"no {REPO_DIR} directory here, or above in this repo")
    files = trust(directory)
    print(f"trusted {display_path(directory)}")
    for path in files:
        print(f"  {path.relative_to(directory).as_posix()}")
    return 0


def _scratch(args: argparse.Namespace) -> int:
    match args.action:
        case "start":
            found = scratch.start(
                components=args.component,
                ha_version=args.ha_version,
                hours=args.hours,
                say=scratch.complain,
            )
        case "restart":
            found = scratch.restart()
        case "stop":
            stopped = scratch.stop()
            _emit(args, {"stopped": stopped}, "stopped, and deleted" if stopped else "there wasn't one to stop")
            return 0
        case _:
            if (current := scratch.running()) is None:
                reason = scratch.not_running()
                _emit(args, {"running": False, "reason": reason}, reason)
                return 1
            found = current
    _emit(args, found.as_dict(), found.as_text())
    return 0


def _doctor(args: argparse.Namespace) -> int:
    from . import doctor

    checks = doctor.examine(args.server, args.token)
    if args.json:
        print(json.dumps(doctor.as_dict(checks), indent=2))
    else:
        console.print(doctor.as_text(checks), soft_wrap=True)
    return 0 if doctor.passed(checks) else 1


def _servers(args: argparse.Namespace, config: Config) -> int:
    """List the configured servers - where each token comes from, never the token."""
    listing = [
        {
            "name": server.name,
            "url": server.url,
            "token_source": server.token_source,
            "default": server.name == config.default,
        }
        for server in config.servers.values()
    ]
    if scratch.NAME not in config.servers and (found := scratch.running()):
        listing.append({
            "name": scratch.NAME,
            "url": found.url,
            "token_source": "ha-repl scratch",  # nosec B105 - says where it comes from
            "default": False,
        })
    if not listing:
        text = "no servers configured"
    else:
        width = max(len(str(server["name"])) for server in listing)
        text = "\n".join(
            f"{'*' if server['default'] else ' '} "
            f"{server['name']:<{width}}  {server['url']}"
            f"  ({server['token_source'] or 'no token'})"
            for server in listing
        )
    _emit(args, {"default": config.default, "servers": listing}, text)
    return 0


async def _dispatch(args: argparse.Namespace, connection: Connection) -> int:
    async with Client(connection.url, connection.token) as client:
        match args.command:
            case "exec":
                return await _exec(client, args)
            case "inspect":
                return await _inspect(client, args)
            case "find":
                return await _find(client, args)
            case "sql":
                return await _sql(client, args)
            case "reset":
                result = await client.call("ha_repl_server/reset", session=args.session)
                _emit(args, result, "reset" if result["reset"] else "no such session")
                return 0
            case "sessions":
                result = await client.call("ha_repl_server/sessions")
                _emit(args, result, _format_sessions(result["sessions"]))
                return 0
            case "live":
                from .repl import run_repl

                return await run_repl(
                    client,
                    args.session,
                    auto_await=args.auto_await,
                    server_name=connection.name,
                    plugins=args.plugins,
                )
            case _:  # "api", or no subcommand at all - API client mode is the default
                from .apirepl import run_api_repl

                return await run_api_repl(
                    client,
                    args.ttl,
                    auto_await=args.auto_await,
                    server_name=connection.name,
                    plugins=args.plugins,
                )


async def _exec(client: Client, args: argparse.Namespace) -> int:
    if args.file:
        # One-shot CLI read, not a hot path - a threaded read would be overkill.
        with open(args.file, encoding="utf-8") as fp:  # ruff: ignore[blocking-open-call-in-async-function]
            code = fp.read()
    elif args.code in (None, "-"):
        if args.code is None and sys.stdin.isatty():
            raise HaReplError("exec needs code, -f FILE, or - to read stdin")
        code = sys.stdin.read()
    else:
        code = args.code
    if args.reset:
        await client.call("ha_repl_server/reset", session=args.session)

    from .repl import Captured

    capture = Captured() if args.json else None
    live = await _exec_session(client, args, capture=capture, timeout=args.timeout)
    start = time.perf_counter()
    try:
        ok = await asyncio.wait_for(live.run(code), args.timeout)
    except TimeoutError:
        ok = False
        message = f"timed out after {args.timeout:g}s"
        if capture is None:
            print(f"ha-repl: {message}", file=sys.stderr)
        else:
            capture.fail("TimeoutError", message)
    if capture is not None:
        result = capture.as_result(time.perf_counter() - start)
        print(json.dumps(limit_output(result, args.max_output) if args.max_output else result, indent=2))
    return 0 if ok else 1


def limit_output(result: dict[str, Any], limit: int) -> dict[str, Any]:
    """An exec result with nothing in it longer than `limit` characters, and
    `truncated` set if that meant cutting anything. A value that's too long
    as JSON becomes the start of that JSON, as a string, since it can't be
    cut and still be the data it was."""

    def cut(text: str, *, end: bool = False) -> str:
        if (over := len(text) - limit) <= 0:
            return text
        if end:
            return f"[{over} characters left out] ...{text[-limit:]}"
        return f"{text[:limit]}... [{over} more characters]"

    limited = {**result, "stdout": cut(result["stdout"])}
    value = result["value"]
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
    if len(text) > limit:
        limited["value"] = cut(text)
    if result["error"]:
        # What went wrong is at the end of a traceback.
        limited["error"] = {
            key: [cut(note) for note in text] if key == "notes" else cut(text, end=key == "traceback")
            for key, text in result["error"].items()
        }
    limited["truncated"] = result["truncated"] or limited != result
    return limited


async def _exec_session(
    client: Client,
    args: argparse.Namespace,
    *,
    capture: Any = None,
    timeout: float | None = None,
) -> Any:
    """The same local-plus-server session the interactive shell uses, so a
    snippet means the same thing here: `sql` and plain Python run in this
    process, statements using `hass`/`obj` inside Home Assistant - with the
    same names, plugins included."""
    from .plugins import bind_context, run_plugins
    from .repl import bind_live_rebind, connect_live

    live = await connect_live(
        client,
        args.session,
        auto_await=args.auto_await,
        capture=capture,
        timeout=timeout,
    )
    bind_context(live.local.globals_, "exec", args.server_name)
    bind_live_rebind(live, args.plugins)
    await run_plugins(args.plugins, live.run_quiet)
    return live


async def _inspect(client: Client, args: argparse.Namespace) -> int:
    """`ha-repl inspect`: Ctrl-Space's description, for an agent - and with
    --source, `thing??`'s location. Nothing in the expression is run."""
    from .shellhelp import doc_text, source_text

    live = await _exec_session(client, args)
    found, where = await look_up(live, args.expression, source=args.source or args.json)
    if args.json:
        print(json.dumps(inspected(found, where), indent=2))
    elif found is None:
        print(
            f"ha-repl: can't tell what `{args.expression}` is without running it",
            file=sys.stderr,
        )
    else:
        console.print(doc_text(found))
        if where is not None and where.file:
            console.print(source_text(where), soft_wrap=True)
    return 0 if found else 1


async def look_up(live: LiveSession, expression: str, *, source: bool = True) -> tuple[Doc | None, Source | None]:
    """What `expression` names and, with `source`, where its source is -
    each None if that can't be told without running it."""
    from .completer import HaCompleter

    try:
        info = await live.client.call("ha_repl_server/info")
    except HaReplError:
        info = {}
    completer = HaCompleter(live.local.globals_, live)
    completer.remote = "complete" in info.get("commands", ())
    found = await completer.describe(expression)
    return found, await completer.locate(expression) if source else None


def inspected(found: Doc | None, where: Source | None) -> dict[str, Any]:
    """What `ha-repl --json inspect` prints."""
    unknown = "Can't be told without running it. Names, attributes and [...] are followed, but calls aren't made."
    return {
        "doc": found.as_dict() if found else None,
        "source": where.as_dict() if where else None,
        "notes": [] if found or where else [unknown],
    }


async def _find(client: Client, args: argparse.Namespace) -> int:
    from .api_objtree import ApiObjTree, Cache
    from .find import as_text, find

    cache = Cache(client, args.ttl, with_actions=args.type != "entity")
    await cache.refresh()
    result = find(
        ApiObjTree(cache),
        args.path,
        domain=args.domain,
        platform=args.platform,
        area=args.area,
        label=args.label,
        object_type=args.type,
        limit=args.limit,
        attributes=args.attributes,
    )
    _emit(args, result, as_text(result))
    if not args.json:
        for note in result["notes"]:
            print(f"ha-repl: {note}", file=sys.stderr)
    return 0


async def _find_events(args: argparse.Namespace, config: Config) -> int:
    """Without a Home Assistant to ask, it still has the catalogue."""
    from .events import as_text, find_events, listeners

    if unused := [f"--{name}" for name in ("domain", "area", "label", "attributes") if getattr(args, name)]:
        raise HaReplError(f"{', '.join(unused)} can't be used with --type event")
    listening: dict[str, int] | HaReplError
    try:
        connection = resolve_connection(args.server, args.token, config)
        listening = await listeners(connection.url, connection.token)
    except HaReplError as err:
        listening = err
    result = find_events(args.path, integration=args.platform, limit=args.limit, listening=listening)
    _emit(args, result, as_text(result))
    if not args.json:
        for note in result["notes"]:
            print(f"ha-repl: {note}", file=sys.stderr)
    return 0


async def _sql(client: Client, args: argparse.Namespace) -> int:
    from .hints import notes
    from .sql import SqlError, SqlTool

    query = sys.stdin.read() if args.query == "-" else args.query
    sql = await SqlTool.connect(client)
    try:
        result = await sql(query, max_rows=args.max_rows, raw=args.raw)
    except SqlError as err:
        # In the shape exec gives an error in, less the traceback.
        error = {"type": "SqlError", "message": str(err), "notes": notes(err)}
        if args.json:
            print(json.dumps({"error": error}, indent=2))
        else:
            print("\n".join([f"ha-repl: {err}", *error["notes"]]), file=sys.stderr)
        return 1
    if args.json:
        print(result.to_json(indent=2))
    else:
        console.print(result.show(max_rows=None))
    return 0


def display_options() -> dict[str, Any]:
    """Color/width hints for what the server does still lay out itself:
    help() output, and the plain-text form of a value.

    Decided here, not there: the server only sees a websocket, not a terminal,
    and stdout here might be piped (a script, a redirected log) rather than a
    person watching it live.
    """
    color = sys.stdout.isatty() and not no_color()
    width = shutil.get_terminal_size((88, 24)).columns
    return {"color": color, "width": width}


def print_result(result: dict[str, Any]) -> None:
    if result["stdout"]:
        sys.stdout.write(result["stdout"])
        if not result["stdout"].endswith("\n"):
            sys.stdout.write("\n")
    if result["value"] is not None:
        tree = result.get("value_tree")
        if tree is None:
            # Too big to have been sent as a tree, or an older server.
            print(result["value"])
        else:
            console.print(Pretty(decode_value(tree)))
    if result["error"]:
        traceback = remote_traceback(result["error"])
        if traceback is None:
            sys.stderr.write(result["error"]["traceback"])
        else:
            error_console.print(traceback)
    if result.get("truncated"):
        print("[ha-repl: output truncated]", file=sys.stderr)
    sys.stdout.flush()


def _emit(args: argparse.Namespace, result: Any, text: str) -> None:
    print(json.dumps(result, indent=2) if args.json else text)


def _format_sessions(sessions: list[dict[str, Any]]) -> str:
    if not sessions:
        return "no sessions"
    return "\n".join(f"{s['name']}: {s['executions']} runs, vars: {_format_variables(s)}" for s in sessions)


def _format_variables(session: dict[str, Any]) -> str:
    types = session.get("types", {})  # servers before 1.5.0 don't say
    return ", ".join(f"{name} ({types[name]})" if name in types else name for name in session["variables"])
