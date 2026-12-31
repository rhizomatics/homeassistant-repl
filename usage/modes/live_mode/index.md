# Live Mode

Live mode is the most powerful, flexible and dangerous way to play around with Home Assistant. Use it with a devcontainer Home Assistant or development instance unless you really know what you're doing, and even then ...

## Pre-requisites

See [Live Mode Server Install](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/index.md)

## Using the Live REPL

Run `ha-repl` with the `live` argument

The quickest way to run the shell is using *uv*, which you can do without cloning this repo or making any other downloads.

```bash
uvx --from homeassistant-repl ha-repl live
```

Once you're in, `hass` gives you direct access to the running instance of the [HomeAssistant](https://contributors.home-assistant.io/core/internals/hass/) class, from which everything else is accessible, its the ultimate god object for the platform.

Also, `sql` gives you query access to the primary HomeAssistant database.

Get help on the arguments in the usual way.

`hass` and `sql` can be used together in a limited way, a statement at a time - see [Mixing Both Sides](#mixing-both-sides).

## What Runs Where

The live shell is an ordinary Python session on your own machine. Import whatever you have installed, define functions, keep dataframes around - none of that touches Home Assistant.

| Name                 | Where it lives                                                                                                                                                                                         |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `sql`                | Local. Sends the query to Home Assistant, downloads the result as Arrow data, and gives you a local result object - see [SQL Access](https://homeassistant-repl.rhizomatics.org.uk/usage/sql/index.md) |
| `hass_api`           | Local. A REST API client                                                                                                                                                                               |
| `hass`, `obj`        | Inside Home Assistant                                                                                                                                                                                  |
| `ent_reg`, `dev_reg` | Inside Home Assistant: the entity and device registries, without `er.async_get(hass)` each time. There when `hass` is                                                                                  |

Since `hass`, `obj`, `ent_reg` and `dev_reg` only exist inside Home Assistant, any statement that uses one of them is sent there and run there, with its result sent back to be displayed. A variable assigned by such a statement stays there too, and later statements that use it follow it:

```python
>>> import polars as pl                      # local
>>> df = sql("select * from states").to_polars()   # local, on downloaded data
>>> s = hass.states.get("sun.sun")           # runs inside Home Assistant
>>> s.state                                  # so does this - `s` lives there
'below_horizon'
```

The decision is made per statement, so several lines pasted or run together can use both sides.

A function or lambda that takes a `hass` or `obj` parameter is defined inside Home Assistant too, even when its body doesn't use them, since there is nothing local to call it with. So everything it does happens there, file access included:

```python
>>> import os
>>> def config_files(hass):
...     return sorted(os.listdir("/config"))    # Home Assistant's /config, not yours
>>> config_files(hass)
```

An import from `homeassistant` or `custom_components` also runs inside Home Assistant if that package isn't installed in your own Python, as it isn't when `ha-repl` is run with `uvx`. What it imports lives there, like any other variable:

```python
>>> from homeassistant.helpers import entity_registry as er    # runs inside Home Assistant
>>> len(er.async_get(hass).entities)
412
```

If you do have `homeassistant` installed locally, the import is local, as for any other package. An import of several modules at once, such as `import os, homeassistant.core`, is local unless all of them are Home Assistant's: use a line for each.

## Looking Inside Objects

Most of what `hass` holds - the config, a registry, an entity, a config entry - prints as little more than its class name, since the object itself can't leave Home Assistant. `show()` looks inside one, and prints its attributes and their values in colour, one to a line:

```python
>>> show(hass.config)
Config(
    all_components={'websocket_api', 'recorder', 'http', 'ha_repl_server', ... +96},
    config_dir='/config',
    country='GB',
    ...
    units=<homeassistant.util.unit_system.UnitSystem object at 0x7f1c2a3d4e60>,
    version='2026.10.1'
)
>>> show(hass.states.get("sun.sun"))
>>> show(obj["sensor.outside_temperature"], private=True)
>>> show(hass.config, depth=2)    # opens up `units` and the other objects inside it too
>>> show(hass.data, max_items=100)
```

It shows what the object is now: properties are read, as that is where much of an object's state is. Names starting with an underscore, and methods, are left out unless asked for.

Anything enormous is cut short, with a note of how much was left out, so it is safe to point at `hass.data` or a registry.

| Option       | Default | Effect                                                                                                                                                                |
| ------------ | ------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `private`    | `False` | Include names starting with a single underscore                                                                                                                       |
| `methods`    | `False` | List methods too, each with its signature                                                                                                                             |
| `depth`      | `1`     | How many levels are opened up: with `1`, the object's attributes and what is in any list or dict among them; with `2`, the attributes of the objects it holds as well |
| `max_items`  | `30`    | Items shown of a list, dict or set, the rest counted as `... +N`                                                                                                      |
| `max_string` | `200`   | Characters shown of a string, or of an object's own text, the rest counted as `+N`                                                                                    |

`show()` gives its picture of the object as a value, so it is displayed when it is the last thing on the line or in a snippet, like any other value. Use `help()` for what an object can do, and `show()` for what it holds.

It works on local objects as well, such as a `sql` result or something of your own.

## Getting The Shell's Names Back

`hass`, `obj`, `ent_reg`, `dev_reg`, `sql`, `hass_api`, `show`, `help`, `MODE` and `SERVER` are ordinary names, so assigning to one replaces it for the rest of the session - `obj = 5`, or a `for sql in queries:` loop. `rebind()` puts them all back, and runs the [plugins](https://homeassistant-repl.rhizomatics.org.uk/configuration/plugins/index.md) again.

```python
>>> obj = hass.states.get("sun.sun")    # `obj` is now a local variable
>>> rebind()                            # `obj` is the object tree again
>>> rebind(plugins=False)               # the same, without running the plugins
```

Nothing else in the session is touched: variables of your own stay as they are, apart from any a plugin assigns. It is also there in `ha-repl exec` and in API mode.

## Mixing Both Sides

The two sides are separate Python sessions, and the shell does a small amount of work to let a statement on one side use a value from the other. Treat it as a convenience for simple cases rather than something to build on: it is deliberately limited, and anything it can't do is refused rather than attempted.

What it does:

- **Only plain data crosses** - strings, numbers, `None`, and lists, tuples, sets and dicts of them, up to about 100,000 characters.
- **Local to Home Assistant** - a local variable holding plain data is copied over before a statement that uses it. A module you imported locally is imported there under the same name. A `sql` result crosses as its rows, a list of lists.
- **Home Assistant to local** - a variable assigned inside Home Assistant comes back, and is local from then on, when what it holds is plain data. So does what `obj.find_names()` and `obj.find_paths()` return: an iterator over strings, good for going through once.
- **Everything else stays where it is** - states, entities, dataframes, functions and classes don't cross in either direction.
- **Annotations are ignored** - a name used only in a type annotation doesn't decide where a statement runs, and is never copied over.
- **One statement, one side** - `sql` and `hass_api` are local only, `hass` and `obj` are Home Assistant only, so a single statement can't use both. Assign one part to a variable first.

A value that crosses is a copy. If a statement run inside Home Assistant changes a list, dict or set of yours, the change is brought back once it has finished, so a loop over `hass` can collect into a local list:

```python
>>> found = []                                  # local
>>> for s in hass.states.async_all("light"):    # inside Home Assistant, with a copy of `found`
...     found.append(s.entity_id)
>>> len(found)                                  # local again, with what was added
6
```

That's for a statement that names the variable itself. A function defined inside Home Assistant that changes one from outside it keeps changing its own copy, so have it return what it collects instead. Nor is anything brought back from a statement that fails.

### Examples

#### Entity names from `obj`, used locally

What `find_names()` and `find_paths()` return comes back, so the next statement can go through it with anything local - here, the REST client.

```python
names = obj.find_names(domain="light")
{n: hass_api.get_state(entity_id=n).state for n in names}
```

Runs inside Home Assistant, then locally.

#### Tree paths from `obj`, filtered locally

Once the paths are back, going through them is ordinary local Python.

```python
paths = obj.find_paths("/demo")
sorted(p for p in paths if "kitchen" in p)
```

Runs inside Home Assistant, then locally.

#### A local list, used inside Home Assistant

Plain local data is copied over before the statement that needs it.

```python
wanted = ["light.kitchen", "sun.sun"]
{n: hass.states.get(n).state for n in wanted}
```

Runs locally, then inside Home Assistant.

#### A number worked out inside Home Assistant

Numbers and strings come back just as lists of them do.

```python
count = len(hass.states.async_all())
count * 2
```

Runs inside Home Assistant, then locally.

#### Rows from `sql`, looked up in `hass`

A `sql` result is local, and crosses as its rows - a list of lists - when a statement inside Home Assistant loops over it.

```python
r = sql("select entity_id from states_meta")
{row[0]: hass.states.get(row[0]).state for row in r}
```

Runs locally, then inside Home Assistant.

#### Objects stay inside Home Assistant

A state, an entity, or anything else that isn't plain data stays where it is, and later statements that use it run there too.

```python
hass.states.get("sun.sun").state
```

Runs inside Home Assistant.

#### Entity names from `obj`, found in one statement and used in `hass` in another

The names come back as local data, and are copied over again for the statement that needs them inside Home Assistant.

```python
names = obj.find_names(domain="light")
{n: hass.states.get(n).state for n in names}
```

Runs inside Home Assistant, then inside Home Assistant.

### Not Supported

The shell refuses these with an explanation, rather than running them.

#### Both sides in one statement

`hass_api` and `sql` only exist locally, `hass` and `obj` only inside Home Assistant, and a statement runs in one place. Split it in two, as in the first example.

```python
{n: hass_api.get_state(entity_id=n).state for n in obj.find_names()}
```

#### A local function, called on something from `hass`

Only data crosses - functions, classes and dataframes don't.

```python
def shout(text):
    return text.upper()
shout(hass.states.get("sun.sun").state)
```

## Completion

Tab completes names, attributes, keys and strings, and a menu opens by itself after a `.`, inside a string it can complete, and after two letters of a name.

- What's typed matches anywhere in a name, in any case, so `hass.states.set` finds `async_set` - names starting with it come first
- Inside a call's brackets, its signature is shown under the prompt, with the argument being typed in bold, and its parameters not given yet complete as `name=`
- Completion follows the same rule as running: something typed in a statement that uses `hass`, `obj` or a variable living in Home Assistant is completed by Home Assistant, from the live session
- Nothing is run to find a completion - no property, call, or lookup in anything but a plain `dict`, `list` or `tuple`, or the object tree. `hass.states.get("sun.sun").` completes from what `get` is declared to return, a `State`, without calling it
- `obj["` completes paths, and entity ids at the root. A key that isn't there completes nothing
- Inside a string, what can go there is completed by the name it's given to - a parameter, a keyword argument or a dict key:
  - `entity_id` or `entity_ids`: entity ids, with their names - `hass.states.get("`, `entity_id="`, `{"entity_id": "` and a list given to any of them
  - `domain`: the domains that have actions - `hass.services.async_call("`
  - `service` or `action`: the actions of the domain already given - `hass.services.async_call("light", "`
  - `entry_id` or `config_entry_id`: config entry ids, with their integration and title
- Inside `sql("` (or `sql("""` over several lines), table names complete after `from` and `join`, a table's columns after its name or alias and a `.`, and elsewhere the columns of the tables the query names so far. `sql.table("` completes table names. This is local, from `sql.tables`
- Imports complete the modules and names in your own Python. Those from `homeassistant` and `custom_components` are completed by Home Assistant, at the version running and with your custom components, if you don't have them installed locally. No module is imported to find them. This needs the server at 1.5.0 or later
- Enter on a completion picked from the menu just takes it, without running the line
- Completion inside Home Assistant needs the server at 0.14.0 or later. Without it, the shell completes only what's local, and says so when it starts

### Under the Prompt

While something is typed, the line under the prompt shows:

- Where it will run: `HA` or `local`, or `local then HA` for input with statements for each, decided as Enter decides it. A variable a Home Assistant statement assigns is shown as living there afterwards, though it comes back if it's plain data
- Why it won't run, if Enter would refuse it - a statement using both `sql` and `hass`, say, or a local value that can't be copied over - with the same explanation Enter would give, before it's sent
- The signature of the call the cursor is in, as above
- A syntax error, once the cursor is on another line. On the line being typed, most input is just unfinished, so nothing is said about it until Enter

## Help

As in IPython:

- `?` on its own shows what the shell offers in the mode it's in, and its keys
- `thing?` (or `?thing`) is `help(thing)`, run where `thing` lives - `hass?` is answered inside Home Assistant. Nothing is called to get there: `hass.states.get("x")?` is refused, ask about `hass.states.get?` instead
- For an attribute its class declares or documents, `thing?` shows that instead, since `help()` would only describe the value's type: `sql.tables?` gives `list[SqlTable]`, how many there are, and what `sql`'s own docstring says about `.tables`
- Ctrl-Space shows what the name under the cursor is - or, between a call's brackets, the function being called - with its signature and docstring, above the prompt, keeping what's typed. Nothing is run to find out. Most terminals send Ctrl-Shift-Space, VSCode's *Trigger Parameter Hints*, the same way
- `thing??` shows where its source is - file and line - and a link to that line on GitHub, at the version that's running: Home Assistant's own release or beta tag, this project's, or Python's. Found without running anything. A link rather than the source, since Home Assistant may be running any version, and its files aren't here to show

## Stopping Code

Ctrl-C while something runs stops it, and leaves the shell and everything in it as it was.

- Code running inside Home Assistant is stopped there, and its traceback shows the line it had got to. A second Ctrl-C stops waiting for it, for a server older than 0.14.0
- Local code is stopped straight away if it's waiting on something. Code stuck in a blocking call, such as `time.sleep()`, needs a second Ctrl-C
- Code inside Home Assistant blocking its event loop can't be stopped by Ctrl-C, or anything else in this shell. [`ha-repl exec -t SECONDS`](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/index.md) does stop it, when the time is up, so is the safer way to try code that might not end. Otherwise `await` asynchronous calls, and run blocking ones with `await hass.async_add_executor_job(...)`

Home Assistant itself has a [Stop button](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#stopping-code-and-the-log) too, for when the shell that started something has gone.

## Lost Connections

When the connection to Home Assistant goes - left idle behind a proxy, or Home Assistant restarted - the shell makes it again on the next command, and says so.

- Anything that only reads, such as `sql(...)` or completion, is simply asked again
- Code for inside Home Assistant is never sent twice. After a quiet spell the connection is checked before the code goes, so a stale one is found and made again first. If it's lost while the code is running, the shell says it may or may not have finished
- The session inside Home Assistant outlives the connection, so its variables are still there - unless Home Assistant restarted, in which case the shell says which have gone
- If Home Assistant can't be reached yet, that's one line, and the shell stays up to try again

## One-Shot Snippets and Agents

`ha-repl exec` runs a snippet exactly as the live shell would, then exits - see [Exec Mode](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/index.md), which covers its JSON output and use by coding agents.

## Running from a clone/fork of this repo

If you do have this repo checked out, you can also use a direct `run` which means you can also tinker locally with `homeassistant_repl` code.

```bash
uv run ha-repl
```

### Install Local Home Assistant with the Live Server

The `homeassistant-repl` repo has a [DevContainer](https://containers.dev) defined, and helper scripts in the `/dev` directory to manage it.

Dev instance (devcontainer, or directly on a host with Python 3.14):

```sh
dev/setup.sh                 # installs HA into its own venv + the CLI (devcontainer runs this)
dev/restart-ha.sh            # Kill current HA instance and start a new
dev/run-ha.sh                # HA on :8123 with custom_components/ha_repl_server symlinked in
uv run python dev/bootstrap.py   # onboard (user dev/dev) and write dev/.env with a token
```

Using it (host or container):

```sh
set -a; . dev/.env; set +a
uv run ha-repl                                         # interactive
uv run ha-repl exec 'hass.states.get("sun.sun")'
uv run ha-repl exec - <<'PY'
await hass.services.async_call("light", "toggle", {"entity_id": "light.kitchen_lights"}, blocking=True)
hass.states.get("light.kitchen_lights").state
PY
```
