# Plugins

A plugin is a plain Python file that is run at the start of every session. Use one for bookmarked expressions, helper functions and classes that you would otherwise retype or dig out of history.

Plugins live in a `plugins/` directory beside [`config.toml`](https://homeassistant-repl.rhizomatics.org.uk/configuration/client_configuration/index.md):

```bash
~/.config/ha-repl/plugins/      # $XDG_CONFIG_HOME/ha-repl/plugins if that is set
  10-helpers.py
  20-bookmarks.py

<repo>/.ha-repl/plugins/        # nearest .ha-repl walking up from the working directory
  50-this-component.py
```

A repo's plugins are not run until its `.ha-repl/` directory has been [trusted](https://homeassistant-repl.rhizomatics.org.uk/configuration/client_configuration/#trusting-a-repo-directory).

Every `*.py` file in `plugins/` is run at the start of a session: the home directory's first and then the repo's, each in name order. A later file can redefine a name from an earlier one, so a repo can override a helper.

```python
# ~/.config/ha-repl/plugins/20-bookmarks.py
import datetime as dt

sensors = hass.data["entity_components"]["sensor"]


def stale(hours=24):
    """Entities not updated in the last `hours`."""
    cutoff = dt.datetime.now(dt.UTC) - dt.timedelta(hours=hours)
    return [s.entity_id for s in hass.states.async_all() if s.last_updated < cutoff]
```

The interactive banner lists the files that were loaded. `--no-plugins` skips them all.

## Where Plugins Run

Plugins are for `ha-repl` sessions, whoever starts one: you at the prompt, a script, or an agent. Commands that only look something up don't run them.

| Runs plugins                                                                                                                       | Doesn't                               |
| ---------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------- |
| The interactive shell, in `api` and `live` modes                                                                                   | `ha-repl find`, `sql` and `doctor`    |
| `ha-repl exec` and `ha-repl inspect`                                                                                               | `ha-repl mcp`                         |
| `exec` in [`ha-repl mcp live`](https://homeassistant-repl.rhizomatics.org.uk/usage/agents/#live-mode-server), before its first use | The other tools in `ha-repl mcp live` |

Not the same as an agent's plugins or skills

Coding agents have plugins too, such as the Claude Code one that installs the [`ha-repl` skill](https://homeassistant-repl.rhizomatics.org.uk/usage/agents/#the-skill). Those are the agent's own, and `ha-repl` doesn't load them. A plugin on this page is code, which adds names to a session. To tell an agent how to go about something, [write a skill](https://homeassistant-repl.rhizomatics.org.uk/usage/agents/#adding-your-own-skills).

## How a Plugin Runs

A file is run as though its contents had been typed at the prompt, one statement at a time:

- In live mode the usual [What Runs Where](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/live_mode/#what-runs-where) rules apply to each statement. `stale` above uses `hass`, so it is defined inside Home Assistant. The `import` is local, and is repeated there because `stale` needs it.
- In `api` mode there is no `hass`. Defining `stale` works, since the name is only looked up when it is called, but the `sensors` line fails.
- A statement that fails is reported as a warning, naming the file and line. The rest of the file and the remaining files still run, so a session always starts.
- Nothing is echoed. The value of a bare expression is discarded, and anything a file prints goes to standard error.

```text
ha-repl: plugin: ~/.config/ha-repl/plugins/20-bookmarks.py:4: NameError: name 'hass' is not defined
```

## Adapting to the Mode

Two variables are set before the plugins run, and stay available in the session:

| Variable | Value                                                                              |
| -------- | ---------------------------------------------------------------------------------- |
| `MODE`   | `"live"` in the live shell, `"exec"` in `ha-repl exec`, `"api"` in API client mode |
| `SERVER` | The name of the configured server, or `None` when connected by URL                 |

One file can then serve every mode, without a warning in any. `hass` exists in `live` and `exec`, so test for `api` to decide whether it can be used:

```python
if MODE == "api":
    sensors = obj.find(domain="sensor")
else:
    sensors = hass.data["entity_components"]["sensor"]

if MODE != "exec":
    print("helpers loaded")  # only where a person is watching

if SERVER == "house":
    print("careful - this is the house")
```

They are ordinary variables, so nothing stops a session reassigning them.

## Using Your Component's Classes

A component's own code is importable inside Home Assistant, not on your machine, so import it in a statement that also uses `hass`. The whole statement is sent to Home Assistant, imports included, and the names it leaves there can be used from the prompt.

```python
if MODE != "api":
    from custom_components.mycomponent.engine import Engine

    entry = hass.config_entries.async_entries("mycomponent")[0]
    engine: Engine = entry.runtime_data
```

There is no need to change `sys.path`, or to install Home Assistant alongside `ha-repl`. Annotations are never evaluated, so a type that only exists on one side does not stop a statement being run on the other.

## Linters and Type Checkers

`MODE`, `SERVER`, `hass`, `obj`, `ent_reg`, `dev_reg`, `sql`, `hass_api`, `show` and `rebind` are put there by the shell, so an editor reports them as undefined. `homeassistant_repl.plugin` declares them. Import from it where only a type checker will look, along with anything else needed only for annotations:

```python
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from typing import Any

    from homeassistant_repl.plugin import MODE, hass, obj
```

The `noqa` is for Ruff, which otherwise points out that the names are used at run time. The module only declares the names and binds none of them, so importing from it outside `TYPE_CHECKING` fails.

The checker needs to find the package, so add `homeassistant-repl` to the development dependencies of the repo the plugins live in. `hass` is typed as `HomeAssistant`, taken from the same environment.

## In Exec Mode

Plugins are also run by [`ha-repl exec`](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/index.md), so a snippet and an agent see the same names as the interactive shell. Warnings go to standard error, so standard output, and the JSON object from `--json`, hold only the snippet's own result. Each statement that uses `hass` is a round trip to Home Assistant on every call, so keep those few, put them under `if MODE != "exec":`, or use `--no-plugins` where speed matters.

## Examples

### Registries at Hand

Short names for the registries and lists you look things up in most, in live mode:

```python
# ~/.config/ha-repl/plugins/10-registries.py
if MODE != "api":
    from homeassistant.helpers import device_registry, entity_registry

    ent_reg = entity_registry.async_get(hass)  # ent_reg.async_get("light.shed")
    dev_reg = device_registry.async_get(hass)  # dev_reg.async_get(device_id)
    services = hass.services.async_services_internal()  # services["light"]["turn_on"]
    components = hass.config.components  # "mqtt" in components
```

```python
>>> ent_reg.async_get("light.shed").platform
'hue'
>>> [d.name for d in dev_reg.devices.values() if d.manufacturer == "Signify"]
['Shed', 'Kitchen']
>>> sorted(services["homeassistant"])[:3]
['check_config', 'reload_all', 'reload_config_entry']
```

- The whole `if` is one statement, and it uses `hass`, so it runs inside Home Assistant, imports included, and leaves all four names there. It's a single round trip, so it costs `ha-repl exec` little
- `ent_reg`, `dev_reg` and `services` are the registries themselves, not copies, so they stay current as entities, devices and actions come and go. Look things up in them, but change them only through their own methods - `ent_reg.async_update_entity(...)` - as an integration would
- `components` is the set of integrations Home Assistant has loaded, and grows as more are
- Completion follows them, since they live in Home Assistant: `ent_reg.async_` offers the registry's own methods, and `ent_reg.async_get(` shows its signature
- Not `er` and `dr`, which Home Assistant's own code uses for the `entity_registry` and `device_registry` modules: a snippet copied from it, `from homeassistant.helpers import entity_registry as er`, would replace them

### Shipped with a Component

- [Supernotify](https://supernotify.rhizomatics.org.uk) comes with a [plugin](https://github.com/rhizomatics/supernotify/blob/main/.ha-repl/plugins/10-supernotify-internals.py) built-in.

## In Other Python Shells

Plugins are ordinary Python with no special syntax. The same file can be named in `PYTHONSTARTUP`, linked into IPython's own startup directory, or run with `exec(open(path).read())` in a notebook. Only the lines that use `hass` depend on live mode. `MODE` and `SERVER` don't exist there, so a file shared with those shells should use `globals().get("MODE")`.
