---
name: ha-repl
description: Run Python against a running Home Assistant with the `ha-repl` command, to check entity state, inspect `hass` objects, query the recorder database or call services. Use when developing or debugging a Home Assistant custom component and an idea needs checking against a real instance rather than guessed from source.
---

# Home Assistant REPL

`ha-repl exec` runs one snippet of Python against a running Home Assistant and exits. Use it to
check how something really behaves before writing or changing component code.

It runs any Python inside Home Assistant. Only use it against a development instance or
devcontainer, unless the user has said the target instance is fine to change.

## Before the first call

- `ha-repl` must be on the path, or run it as `uvx --from homeassistant-repl ha-repl`.
  It needs Python 3.14. To install it for good, the user can run
  `uv tool install homeassistant-repl`; don't install it yourself.
- `HASS_SERVER` and `HASS_TOKEN` must be set in the environment or in a `.env` file in the
  working directory, or a default server set in `~/.config/ha-repl/config.toml` -
  `ha-repl servers` lists what is configured. If none of these is there, start a scratch Home Assistant, as
  below, or ask the user if it has to be theirs; don't look for a token elsewhere.
- If `ha-repl` stops with `environment variable ... is not set` for a configured server, the user's
  setup supplies that token another way, such as a wrapper command or a vault. Look for how in your
  instructions before asking the user; don't go looking for the token itself.
- If `ha-repl` reports that it is ignoring a `.ha-repl` directory, tell the user. Don't run
  `ha-repl trust` yourself: it approves code to run, which is the user's decision.
- The user's plugins may define extra names. `MODE` and `SERVER` are also set: `MODE`
  is `"exec"`, and `SERVER` is the name of the configured server in use, or `None`. A warning on standard error starting
  `ha-repl: plugin:` comes from those files, not from the snippet.
- `exec` needs the `ha_repl_server` custom component on the instance. If it isn't installed,
  `exec` exits with status `2`; see "Without the server component" below.
- `ha-repl --json doctor` checks all of this at once - configuration, connection, token, server
  component, matching versions, and whether `hass` and `sql` are switched on - without running any
  code (client 1.5.0 or later). Run it first on an instance that's new to you, and whenever a call
  fails for a reason other than your snippet. `ok` is `false`, and the exit status `1`, if a check
  `failed`; its `hint` says what to do. Tell the user about it rather than changing their setup.
- `ha-repl` and the server component should be the same version. Prior to v1.0.0 they are likely to be breaking changes and backward compatibility between server and client is not assured.

## A Home Assistant of your own

`ha-repl scratch` (client 1.7.0 or later) starts a throwaway Home Assistant on this machine, with demo devices, the server
component and a token. Start one without asking whenever the task needs a Home Assistant and not the user's own in
particular: it's local, deletes itself after 4 hours, and holds nothing real, so you can call services and change things.

```bash
ha-repl scratch start --component custom_components/mything
ha-repl --server scratch --json exec -t 30 'len(hass.states.async_all("light"))'
ha-repl scratch restart
ha-repl scratch stop
```

- Allow 5 minutes for `start`: the first downloads Home Assistant. Later ones take about 20 seconds. If one is running for
  this project it's used, and `start` gives it its hours again.
- Always give `--server scratch`, so it can't be another that the user has set.
- `--component` is for the integration you're working on, and is linked: `restart` picks up changed code. Leave it out to
  explore Home Assistant itself. `--ha-version` picks a release.
- `ha-repl --json scratch status` has `config`, the directory with `configuration.yaml`, and `log`, with the component's
  `debug` messages. Errors there about FFmpeg and `libturbojpeg` don't matter.
- It isn't a sandbox: the component runs as the user. Don't run code in it that you wouldn't run under `pytest`.
- It needs `uv`. If that's missing, tell the user.
- `stop` it when you've finished, unless the user is still using it.

Use it to see what Home Assistant really does where the source doesn't make it clear: call something and look at the
state after, or wrap an entity's methods to see which are called and in what order.

## Running a snippet

Send the snippet on standard input, ask for JSON, and always set a timeout:

```bash
ha-repl --json exec -t 30 - <<'PY'
hass.states.get("sun.sun").state
PY
```

`--json` and `-s NAME` go before `exec`; `-t SECONDS`, `--reset` and `-f FILE` go after it.

The output is one JSON object: `stdout`, `value` (the last expression), `error` (`null`, or
`type`, `message`, `notes` and `traceback`), `duration` and `truncated`. Exit status is `0` on success,
`1` if the snippet raised or timed out, `2` if Home Assistant could not be reached or the
arguments were wrong.

Everything in it comes into your context. `exec --max-output N` (client 1.5.0 or later) cuts each of
`stdout`, `value` and the error's text to `N` characters, saying how many were left out and setting
`truncated`. Use it whenever you can't tell how big the answer is, 20000 say. A `value` that's too
long arrives as a string, the start of its JSON, so narrow the snippet rather than parse it.

`await` works at the top level, and a call to an async function is awaited if the `await` is
left out, except inside a generator expression: use a list there, `sum([f(x) for x in y])`. Before 1.7.0, any
call in a generator expression failed with "'async_generator' object is not iterable".

## Names available in a snippet

| Name | What it is | Where it runs |
| ---- | ---------- | ------------- |
| `hass` | The live `HomeAssistant` object | Inside Home Assistant |
| `obj` | Entities as a tree: `obj["/mqtt/sensor/name"]`, `obj["sensor.name"]`, `obj.find(...)`, `obj.find_names(...)`, `obj.find_paths(...)`, `obj.show(path)`. Actions too: `obj["/mqtt/action/publish"](topic=..., payload=...)` calls one, `obj["/mqtt/action"].keys()` lists them | Inside Home Assistant |
| `sql` | `sql("select ...", max_rows=N)` queries the recorder and gives a local result object; `sql.tables` lists tables and columns | Local |
| `hass_api` | A `homeassistant-api` REST client | Local |

A statement that uses `hass` or `obj` is sent to Home Assistant and run there. So is an import from
`homeassistant` or `custom_components`, if that package isn't installed locally. Everything else
runs in the local `ha-repl` process.

Only plain data crosses between the two: strings, numbers, `None`, and lists, tuples, sets and
dicts of them, up to about 100,000 characters. What crosses is a copy, but a list, dict or set that
a statement changes inside Home Assistant is brought back with its changes (client 1.6.0 or later:
before, they were silently lost). That needs the statement to name it: a function defined there
should return what it collects, not add to a variable outside it.

- Plain local data and `sql` results can be used in a statement that runs inside Home Assistant.
  A `sql` result arrives as a list of rows. A module imported locally is imported there too.
- A variable assigned by a statement that used `hass` or `obj` comes back, and is local
  afterwards, if it holds plain data. So does what `obj.find_names()` and `obj.find_paths()`
  return: an iterator over strings, to go through once.
- Anything else - a state, an entity, a config entry - stays inside Home Assistant, and later
  statements that use that variable run there too.
- Don't use `sql` or `hass_api` in the same statement as `hass` or `obj` - it is refused. Assign
  one part on its own line first.
- Local functions, classes and dataframes don't cross. Calling a local function on a value from
  `hass` in one statement is refused; assign the plain value first, then call the function.
- A function or lambda that has to run inside Home Assistant, such as a callback, is written
  inside the statement that uses `hass`, or uses `hass` or `obj` in its own body, or takes a `hass`
  or `obj` parameter (client 1.0.2 or later). Either way it
  is defined there and stays in the session for later statements, so there is no need to keep
  it in `hass.data`.
- Files on the Home Assistant host, such as its config directory, are only reachable from code that
  runs inside Home Assistant. Put the file access in a statement that uses `hass`, such as
  `os.listdir(hass.config.path("www"))`, or in a function whose body uses `hass`. Otherwise it runs locally
  and reads your own disk.

```bash
ha-repl --json exec -t 30 - <<'PY'
names = obj.find_names(domain="light")
{n: hass_api.get_state(entity_id=n).state for n in names}
PY
```

The first statement runs inside Home Assistant, the second locally with the names it returned.

## Looking without running code

For a look-up that needs no Python, use these (client 1.6.0 or later) rather than `exec`, as the user
may have allowed them where `exec` has to be asked for:

```bash
ha-repl --json find --domain light --area Kitchen --limit 20
ha-repl --json sql 'select state from state_history' --max-rows 10
```

`find` takes an entity id, path or regular expression, `--domain`, `--platform`, `--area` and `--label`,
each more than once if need be, and `--type entity`, `--type action` or `--type event`. `--attributes`
adds each entity's state attributes, which say what it supports. Read `notes` if nothing is found: it says
if the domain, platform or path may be mistyped. It works without the server
component. If you have MCP tools from `ha-repl`, use those for the same: `find_entities`, `find_actions` and `find_events`, and from
`ha-repl mcp live` also `inspect`, `sql` and `exec`. That `exec` takes and gives what's described here, but
keeps local variables from one call to the next as well.

Look an event up before writing a listener or an `event` trigger for it (client 1.7.0 or later). Home
Assistant accepts any name, so one for a misspelt event never runs, with no error:

```bash
ha-repl --json find --type event 'timer.*'
ha-repl --json find --type event --platform hue
```

Import `constant` rather than writing the name out, if it isn't null and is Home Assistant's own. An event with
`catalogued` false is listened for but isn't one of Home Assistant's: right for a custom integration's, and
otherwise probably a mistake. The data an event carries isn't given: see its `source`.

If the user refuses an `exec`, as a tool or a command, don't look for another way to run it.

## Finding entities

- `obj[path]` gives a sub-tree or an entity, and raises `KeyError` if there is none. `keys()`,
  `values()` and `items()` cover that level only, so `list(obj["/mqtt"].keys())` shows what is
  below a path.
- `obj.find()` goes through the whole tree in no fixed order. It takes a full or partial path or
  a regular expression, and the filters `domain`, `platform`, `area` and `label`, each a string or
  a list of strings.
- `obj.find_paths()` and `obj.find_names()` take the same arguments and give tree paths or entity
  ids instead of the objects.

## Querying the recorder

Use `sql` for what was recorded in the past: state history, events and statistics. For what an
entity's state is now, use `hass.states.get(...)` or `obj[...]`; the recorder lags behind, and
leaves out any entity excluded from recording.

A `sql` result is a local object holding the downloaded rows. `len(r)`, slices such as `r[:10]`
and looping over rows work on it. `r[0]` is one row, read by position or column name, so
`sql("select count(*) from events")[0][0]` is the number itself. Also:

- `r.column_names`, `r.rowcount`, `r.query`, and `r.truncated`, which is true when the query hit
  `max_rows`
- `r.to_dicts()` for a list of dicts, `r.project([...])` for some of the columns, `r.sample()`
  for random rows
- `r.to_polars()` or `r.to_pandas()` if that library is installed locally, `r.export_csv()` to
  write a local file

A recorder column comes back as what it holds: a `_ts` column as a `datetime` in UTC (ISO 8601
text with `--json`), `context_id_bin` and `context_parent_id_bin` as the ULID text of
`context.id`, `context_user_id_bin` as the user id. This goes by the column's name in the
result, so an expression needs the name back: `max(last_updated_ts) as last_updated_ts`.
`sql(..., raw=True)` leaves every value as the database has it.

Some recorder columns are legacy: still in the table, no longer written to, such as
`states.entity_id`, now in `states_meta`. A result keeps them out of view unless the query names them,
`sql(..., legacy=True)` is used, or `r.legacy = True` is set afterwards. A table's `columns` and
`column_names` leave them out too, unless it came from `sql.table(name, legacy=True)`.

`sql.max_rows` sets the default row limit for the rest of the snippet. `sql.table("states")`
gives one table from `sql.tables`; its `column_names` and `columns` describe it without
running a query, and `class_name` and `description` are the class and docstring it has in
`homeassistant.components.recorder.db_schema`.

### Virtual tables

The recorder keeps the name of a thing in a different table from its rows: a state's entity id,
an event's type and a statistic's id each need a join. Four virtual tables do that join, and are
queried as if they were real ones:

| Virtual table | First column | Then the columns in use of |
| ---- | ------------ | -------------------------- |
| `state_history` | `entity_id` | `states` |
| `event_history` | `event_type` | `events` |
| `statistics_history` | `statistic_id` | `statistics` |
| `statistics_short_term_history` | `statistic_id` | `statistics_short_term` |

- A virtual table is not a table in the database. It is used in a query wherever a real one could
  be: filtered, grouped, joined to other tables, real or virtual, or to itself.
- `sql.tables` lists them among the real tables, each shown as `VirtualTable(...)` with `virtual`
  set to `True`. `sql.table("state_history")` gives one: its `column_names`, and the query it
  stands for as `definition`.
- The join key itself is left out: `metadata_id` for states and statistics, `event_type_id` for
  events.
- They need server component 0.12.0 or later. If a query fails with no such table, write the
  join out instead: `states.metadata_id = states_meta.metadata_id`,
  `events.event_type_id = event_types.event_type_id`, `statistics.metadata_id = statistics_meta.id`.

### State history

`state_history` has one row per recorded state.

```bash
ha-repl --json exec -t 30 - <<'PY'
import time
since = time.time() - 24 * 3600
sql(f"""
    select state, last_updated_ts
    from state_history
    where entity_id = 'update.home_assistant_core_update' and last_updated_ts > {since}
    order by last_updated_ts desc
""", max_rows=50)
PY
```

- Times are stored as seconds since the epoch, as floats, in columns ending `_ts`:
  `last_updated_ts` on every row, `last_changed_ts` only when it differs from that, so read
  `coalesce(last_changed_ts, last_updated_ts) as last_changed_ts`. Work out a cutoff in Python,
  as above, rather than with SQL date functions, which differ between SQLite, MariaDB and
  PostgreSQL. A `where` compares the stored float; the result has a `datetime`.
- `state` is always a string, with `unavailable` and `unknown` among the values, so filter those
  out before casting to a number.
- Attributes are in `state_attributes.shared_attrs` as a JSON string, joined on `attributes_id`.
  Many state rows share one attributes row. Decode it locally with `json.loads`, as SQL JSON
  functions also differ by database.
- State history is purged after a number of days, 10 unless configured otherwise. For anything
  older, use statistics.

### Event history

`event_history` has one row per recorded event, with the time in `time_fired_ts`.

```python
sql("select event_type, count(*) from event_history group by event_type order by 2 desc")
```

The event's data is JSON in `event_data.shared_data`, joined on `data_id`, to decode locally:

```python
sql(
    """
    select e.time_fired_ts, d.shared_data
    from event_history e
    join event_data d on d.data_id = e.data_id
    where e.event_type = 'call_service'
    order by e.time_fired_ts desc
""",
    max_rows=20,
)
```

State changes are not here: they are in `state_history`. Events are purged along with it.

### Statistics

`statistics_history` has one row an hour per statistic and is kept indefinitely.
`statistics_short_term_history` has one row every 5 minutes and is purged with state history.
`statistic_id` is an entity id for most statistics.

```python
sql(
    """
    select start_ts, mean, min, max, state, sum
    from statistics_history
    where statistic_id = 'sensor.outside_temperature'
    order by start_ts desc
""",
    max_rows=48,
)
```

`select statistic_id, unit_of_measurement from statistics_meta` lists the statistics there are,
with their units.

`start_ts` is the start of the period. Measurements fill `mean`, `min` and `max`; totals such as
energy fill `state` and `sum`, where `sum` is the running total since the statistic began, so
usage over a period is the difference between two rows.

## Getting data back

A value from inside Home Assistant comes back in `value` as data when it is plain data (strings,
numbers, lists and dicts of them), so shape the answer that way as the last expression:

```bash
ha-repl --json exec -t 30 - <<'PY'
{s.entity_id: s.state for s in hass.states.async_all("light")}
PY
```

Anything else - a state object, or a list containing one - comes back as a string of its `repr()`.

A `sql` result as the last expression comes back as data: `columns`, `rows`, `rowcount` and
`truncated`.

## State between calls

Each call is a new local process, so local variables don't carry over. Variables inside Home
Assistant do, in a named session, until it is reset or Home Assistant restarts.

- Use your own session name, `ha-repl -s <task-name> --json exec ...`, so other agents' variables
  aren't overwritten.
- `ha-repl sessions` lists sessions and their variables, with their types. `ha-repl -s <name> reset` clears one.
- A session runs one snippet at a time; another call to it waits until the first has finished.
  To look at something while a long snippet runs, such as one waiting on events, use a different
  session name.

### Watching something for a while

To see what happens over minutes or hours, don't hold one `exec` open. Start a listener in a session
of its own, let it collect, and read what it has in later calls:

```bash
ha-repl -s watch --json exec -t 30 - <<'PY'
def watch(hass, entity_ids, limit=500):
    from collections import deque
    from homeassistant.core import callback
    from homeassistant.helpers.event import async_track_state_change_event

    seen = deque(maxlen=limit)

    @callback
    def changed(event):
        new = event.data["new_state"]
        seen.append([event.time_fired.isoformat(), event.data["entity_id"], new and new.state])

    return seen, async_track_state_change_event(hass, entity_ids, changed)

seen, stop_watching = watch(hass, ["sensor.outside_temperature"])
PY
```

```bash
ha-repl -s watch --json exec -t 30 'list(seen)'
```

```bash
ha-repl -s watch --json exec -t 30 'stop_watching()' && ha-repl -s watch reset
```

- Always stop it when you've finished, and before `reset`: resetting the session loses
  `stop_watching`, and the listener then runs until Home Assistant restarts.
- Keep the `deque`, with its limit. It stops the listener filling Home Assistant's memory, and unlike
  a plain list it stays inside Home Assistant, where the listener adds to it.
- Do the imports inside the function, so they're Home Assistant's whatever is installed locally.
- For events other than state changes, return `hass.bus.async_listen("event_type", changed)` instead,
  and collect the parts of `event.data` you need.
- Look in `state_history` first: if the recorder already has what you want, there's nothing to watch.

## Working safely

- Prefer reading. `hass.states.get(...)`, `obj[...]` and `sql(...)` are safe to repeat. Service
  calls and changes to `hass` objects take effect on the instance straight away.
- A snippet stops at the first statement that fails; statements before it have already run.
- Keep `max_rows` small while exploring (the default is 1000). Only a single `SELECT` is accepted;
  anything else raises `SqlError`.
- `hass` or `sql` access may have been switched off in the server component's options. If either
  is refused, tell the user instead of working around it.
- A `ShieldedError` means the user has shielded an entity from shells, and the action wasn't run. Don't
  look for another way to do it, such as `hass_api`, API mode or the entity's own methods: tell the user
  which action was refused. An entity you were told of but can't find may be hidden in the same way.
- For an error raised inside Home Assistant, read `type`, `message` and `notes`; `traceback` is
  formatted for a terminal.
- `error.notes` (client 1.5.1 or later) is a list of hints, often empty: the closest names to a
  mistyped entity, path, area, table, column or attribute, or that an entity is disabled. Try what
  it suggests before searching.
- `help(thing)` inside a snippet prints a short summary of an object's methods and properties,
  for `obj`, `sql` and its results as well as `hass` objects. `help(thing, full=True)` is Python's
  own full help page.

## Personal data and credentials

Home Assistant holds people's names, email addresses, phone numbers, locations and presence history, and
integrations' credentials. Everything a snippet returns comes into your context, and so goes to your model
provider. Treat it accordingly:

- Fetch only what the task needs: named entities and columns, not every state or a whole table.
- Ask the user before reading `person` entities, device trackers, location or presence history, or config
  entries' data.
- Summarise rather than copy out personal data, in your answers and in files you write.
- Never show, log or write down a token, password or API key, even one you come across by accident.
- If the user offers a test instance, use it rather than their home's.

See the [privacy page](https://homeassistant-repl.rhizomatics.org.uk/help/privacy/) for what the user can do.

## Looking inside an object

A state, entity, config entry or registry comes back as its `repr()`, which is often only a class
name. `show(thing)` as the last expression gives its attributes and their values instead, as text
in `value`, one attribute to a line:

```bash
ha-repl --json exec -t 30 - <<'PY'
show(hass.config_entries.async_entries("mqtt")[0])
PY
```

- Use it to find out what an object holds before writing code against it, rather than guessing
  attribute names. `help(thing)` gives the methods; `show(thing)` gives the values.
- Properties are read. Names starting with an underscore are left out unless `private=True`, and
  methods unless `methods=True`.
- Long values are cut short and say so: `... +N` for the items left out of a list or dict (30
  shown, `max_items`), `+N` for the characters left out of a string (200 shown, `max_string`).
  It is safe on `hass`, `hass.data` and the registries.
- An object held by the one shown appears as its `repr()`. `depth=2` opens those up as well.
- It only produces output as the last expression. It needs server component 0.12.0 or later.

To find out what something is without running anything - a method's signature and docstring, an
attribute's declared type - use `inspect` rather than `exec`:

```bash
ha-repl --json inspect 'hass.states.async_set'
```

The output is `doc` (`name`, `kind`, `type`, `signature`, `doc`, `value`, `owner`) and `source`
(`name`, `file`, `line`, and `url`, a GitHub link to that line at the version running), either
`null` if it can't be followed. Exit status `1` then. It needs server component 0.14.0 or later
for anything living in Home Assistant.

## Without the server component

Only the standard Home Assistant API is available, and not through `exec`. `ha-repl find` looks up
entities and actions that way (client 1.6.0 or later). For more, use the library from a script instead - `connect()` gives the same `obj`, without `hass` or `sql`:

```python
import asyncio
import homeassistant_repl


async def main() -> None:
    obj = await homeassistant_repl.connect()  # reads HASS_SERVER and HASS_TOKEN
    print([(e.entity_id, e.state) for e in obj.find(domain="light")])


asyncio.run(main())
```

## More detail

Each documentation page is available as Markdown:

- Index of pages: <https://homeassistant-repl.rhizomatics.org.uk/llms.txt>
- All pages in one file: <https://homeassistant-repl.rhizomatics.org.uk/llms-full.txt>
- Exec mode: <https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/index.md>
- What runs where, with worked examples of mixing local and Home Assistant code, and those that
  are refused: <https://homeassistant-repl.rhizomatics.org.uk/usage/modes/live_mode/index.md>
- Object tree: <https://homeassistant-repl.rhizomatics.org.uk/usage/obj_tree/index.md>
- SQL access: <https://homeassistant-repl.rhizomatics.org.uk/usage/sql/index.md>
- Using the library from plain Python, ipython or Marimo:
  <https://homeassistant-repl.rhizomatics.org.uk/configuration/alternative_integration.md>
