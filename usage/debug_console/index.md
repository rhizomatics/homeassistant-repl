# Debug Console

Home Assistant 2026.11 adds its own Python console, the [Debug console](https://www.home-assistant.io/integrations/debug_console/) integration, described in the [developer blog](https://contributors.home-assistant.io/blog/2026/10/17/debug-console/) a couple of weeks after this component was first announced.

Once `debug_console:` is added to `configuration.yaml` and Home Assistant restarted, administrators find it under *Settings > Tools > Debug console*: a browser console with `hass` available, top-level `await`, and the last result in `_`.

It covers some of the same ground as `ha-repl`'s [live mode](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/live_mode/index.md), so this page sets out which suits what. The two don't conflict, and can both be enabled on the same instance.

## In Short

Use the **Debug console** to poke around a running instance from a browser - on any machine, a tablet, with nothing to install or configure beyond one line of YAML.

Use **`ha-repl`** to work from a terminal or a coding agent, to work on data with your own local Python libraries, to query the Recorder database, or against a Home Assistant older than 2026.11 - or with nothing installed on Home Assistant at all, in [API mode](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/api_mode/index.md).

Or both: `ha-repl`'s object tree, the registries, its help summaries and source links can be imported into the Debug console - see [Using `ha-repl` in the Console](#using-ha-repl-in-the-console).

## Side by Side

|                              | Debug console                                                                                                                        | `ha-repl`                                                                                                                                                                                                                                                                                                                                                                                                  |
| ---------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Where it runs                | Browser, in Home Assistant's own UI                                                                                                  | Terminal, `ha-repl exec` for scripts and agents, or from plain Python, ipython or Marimo                                                                                                                                                                                                                                                                                                                   |
| Home Assistant version       | 2026.11 or later                                                                                                                     | Live mode: see [Server Installation](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/index.md). API mode works with any version                                                                                                                                                                                                                                                 |
| Installed on Home Assistant  | Part of core                                                                                                                         | Live mode: the `ha_repl_server` Marketplace component. API mode: nothing                                                                                                                                                                                                                                                                                                                                   |
| Enabling                     | YAML only, then restart                                                                                                              | Requires a custom Marketplace install, then added from *Devices & services* after a risk acknowledgement, or YAML. `hass` and `sql` can be switched on separately, with a time limit                                                                                                                                                                                                                       |
| Where your code runs         | All of it inside Home Assistant                                                                                                      | Locally, except statements using `hass` or `obj`, which are sent to Home Assistant - see [What Runs Where](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/live_mode/#what-runs-where)                                                                                                                                                                                                           |
| Libraries you can import     | Only what Home Assistant's Python has installed                                                                                      | Anything installed locally, such as polars or pandas                                                                                                                                                                                                                                                                                                                                                       |
| Looking inside objects       | Expandable results, with properties only evaluated when clicked                                                                      | [`show()`](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/live_mode/#looking-inside-objects), printed in colour as text                                                                                                                                                                                                                                                                         |
| Completion and signatures    | Yes, static                                                                                                                          | Yes, static, on both sides, including `obj` paths and dict keys, matching anywhere in a name - see [RFC 0002](https://homeassistant-repl.rhizomatics.org.uk/developer/rfcs/0002-auto-completed/index.md)                                                                                                                                                                                                   |
| Help                         | Expand a result to look inside it                                                                                                    | `thing?` for help, `thing??` for a GitHub link to the source at the version running                                                                                                                                                                                                                                                                                                                        |
| Multi-line input and history | Yes, recalled with the arrow keys                                                                                                    | Yes, a whole block per history entry, kept across sessions in a history file                                                                                                                                                                                                                                                                                                                               |
| Stopping running code        | *Stop* button or Ctrl-C                                                                                                              | Ctrl-C in the shell, a *Stop running code* button in Home Assistant, or `ha-repl exec --timeout`                                                                                                                                                                                                                                                                                                           |
| Waiting code                 | Doesn't block the console                                                                                                            | Blocks the prompt until it finishes                                                                                                                                                                                                                                                                                                                                                                        |
| Database                     | Through `hass` like anything else                                                                                                    | [`sql`](https://homeassistant-repl.rhizomatics.org.uk/usage/sql/index.md), with results downloaded as Arrow for local dataframes or CSV                                                                                                                                                                                                                                                                    |
| Entities and actions         | Through `hass`                                                                                                                       | Also the [object tree](https://homeassistant-repl.rhizomatics.org.uk/usage/obj_tree/index.md), `obj`, the same in live and API modes                                                                                                                                                                                                                                                                       |
| Sessions                     | One per browser tab. Deleted 30 minutes after the tab disconnects, or on restart                                                     | Named, and kept until Home Assistant restarts, so `ha-repl exec` calls can share one                                                                                                                                                                                                                                                                                                                       |
| Audit trail                  | Each run is logged with the user who ran it                                                                                          | Each command is logged with the user who sent it, its outcome and timing, at a level you choose, with sensors on who is connected and the last command - see [the log](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#stopping-code-and-the-log) and [Watching Who Uses It](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#watching-who-uses-it) |
| Paste protection             | Pasting blocked until you type `allow pasting`                                                                                       | None - the terminal's own paste is used                                                                                                                                                                                                                                                                                                                                                                    |
| Extending                    | No hook for integrations, though anything installed can be imported - such as [`ha-repl`'s own names](#using-ha-repl-in-the-console) | [Plugins](https://homeassistant-repl.rhizomatics.org.uk/configuration/plugins/index.md), which a component can ship for its developers                                                                                                                                                                                                                                                                     |

## Things in Common

- Both are for developers, not everyday use, and are admin only.
- Code inside Home Assistant runs on its event loop in both. A blocking call such as `time.sleep()` freezes Home Assistant, and can't be interrupted, though `ha-repl exec` with a timeout stops it when that's up. `await` asynchronous calls, and run blocking work with `await hass.async_add_executor_job(...)`.
- Both give full access to everything Home Assistant holds, including passwords and tokens. Never run code you don't understand.

## Security Choices

The Debug console can only be enabled in YAML: the Home Assistant team chose that so code in an administrator's browser, such as a custom card, can't switch it on. `ha-repl`'s server component can be added from the UI as well as YAML, as most integrations can. If that matters for your instance, add it with `ha_repl_server:` in YAML, and use the [time limits](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#limiting-what-is-exposed) on `hass` and `sql` so they don't stay on.

## Using `ha-repl` in the Console

The Debug console starts every session with only `hass`, and there's no way for an integration to add more. With the `ha_repl_server` component installed, one line in the console brings in some of what the `ha-repl` shell has:

```python
from custom_components.ha_repl_server.console import *
```

| Name                 | What it is                                                                               |
| -------------------- | ---------------------------------------------------------------------------------------- |
| `obj`                | The [object tree](https://homeassistant-repl.rhizomatics.org.uk/usage/obj_tree/index.md) |
| `ent_reg`, `dev_reg` | The entity and device registries                                                         |
| `help(thing)`        | A short summary of an object, shown in the console                                       |
| `summary(thing)`     | The same summary, as a string                                                            |
| `source(thing)`      | Where an object's source is, with a link to it on GitHub                                 |

### Before You Start

- The `ha_repl_server` component has to be installed from the Marketplace. See [Server Installation](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/index.md). It doesn't have to be set up as an integration, except for `source()` to link to its own code.
- The Debug console has to be turned on, with `debug_console:` in `configuration.yaml` and a restart.
- Run the import in each console session: a new browser tab is a new session.

The component's options for exposing `hass` and `sql` don't apply here. The console already has `hass`, and everything you can reach through these names, you can also reach through `hass`.

### The Object Tree

`obj` is the same [object tree](https://homeassistant-repl.rhizomatics.org.uk/usage/obj_tree/index.md) as in `ha-repl` live mode. It's a mapping, so the console shows it as a tree to click through: integrations, then domains, then entities and actions, opened one level at a time.

```python
obj
obj["/sun/sun/sun"]
list(obj.find("sensor.barn"))
list(obj.find(domain="light", area="Kitchen"))
```

Each import makes a new `obj`, so switching one to `obj.mode("api")` doesn't affect any other session.

### The Registries

`ent_reg` and `dev_reg` are the entity and device registries, so you don't have to import them and call `async_get(hass)` each time:

```python
ent_reg.async_get("sun.sun")
[e.entity_id for e in ent_reg.entities.values() if e.disabled_by]
dev_reg.async_get(ent_reg.async_get("sun.sun").device_id)
```

### Help

Python's own `help()` doesn't work in the console. It writes to Home Assistant's standard output, which ends up in the log, not on the page. After the import, `help` prints in the console instead. It gives the same short summary as `thing?` in the shell: what an object is, then its methods, properties and attributes, each with its type.

```python
help(hass)
help(hass.states)
help(obj["sun.sun"], full=True)
```

`full=True` gives Python's own full help page. `summary()` returns the same text as a string, for when you want to search or keep it.

### Source

`source(thing)` finds where something is defined. For an instance, that's its class. It returns the module, file and line, with a link to that line on GitHub at the version running, where it knows the repository: Home Assistant itself, the Python standard library, or this component once it's set up.

```python
source(hass.states)
source(obj["sun.sun"])
```

### Things to Know

- These are made as they're imported, from the code running on Home Assistant's event loop, as all console code does. Importing them anywhere else, such as from an executor thread, fails.
- Assigning to a name replaces it for that session only. Run the import again to get it back.
