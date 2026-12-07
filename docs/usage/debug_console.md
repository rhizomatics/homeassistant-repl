---
description: Using the object tree, the registries, help and source links in Home Assistant's own Debug console
---

# In the Debug Console

Home Assistant 2026.11 added its own Python console, the [Debug console](https://www.home-assistant.io/integrations/debug_console/), under *Settings > Tools > Debug console*. It starts every session with only `hass`, and there's no way for an integration to add more. With the `ha_repl_server` component installed, one line in the console brings in some of what the `ha-repl` shell has:

```python
from custom_components.ha_repl_server.console import *
```

| Name | What it is |
| ---- | ---------- |
| `obj` | The [object tree](obj_tree.md) |
| `ent_reg`, `dev_reg` | The entity and device registries |
| `help(thing)` | A short summary of an object, shown in the console |
| `summary(thing)` | The same summary, as a string |
| `source(thing)` | Where an object's source is, with a link to it on GitHub |

For how the Debug console and `ha-repl` compare, see [Home Assistant's Debug Console](../developer/design/debug_console.md).

## Before You Start

- The `ha_repl_server` component has to be installed from the Marketplace. See [Server Installation](../configuration/server_install.md). It doesn't have to be set up as an integration, except for `source()` to link to its own code.
- The Debug console has to be turned on, with `debug_console:` in `configuration.yaml` and a restart.
- Run the import in each console session: a new browser tab is a new session.

The component's options for exposing `hass` and `sql` don't apply here. The console already has `hass`, and everything you can reach through these names, you can also reach through `hass`.

## The Object Tree

`obj` is the same [object tree](obj_tree.md) as in `ha-repl` live mode. It's a mapping, so the console shows it as a tree to click through: integrations, then domains, then entities and actions, opened one level at a time.

```python
obj
obj["/sun/sun/sun"]
list(obj.find("sensor.barn"))
list(obj.find(domain="light", area="Kitchen"))
```

Each import makes a new `obj`, so switching one to `obj.mode("api")` doesn't affect any other session.

## The Registries

`ent_reg` and `dev_reg` are the entity and device registries, so you don't have to import them and call `async_get(hass)` each time:

```python
ent_reg.async_get("sun.sun")
[e.entity_id for e in ent_reg.entities.values() if e.disabled_by]
dev_reg.async_get(ent_reg.async_get("sun.sun").device_id)
```

## Help

Python's own `help()` doesn't work in the console. It writes to Home Assistant's standard output, which ends up in the log, not on the page. After the import, `help` prints in the console instead. It gives the same short summary as `thing?` in the shell: what an object is, then its methods, properties and attributes, each with its type.

```python
help(hass)
help(hass.states)
help(obj["sun.sun"], full=True)
```

`full=True` gives Python's own full help page. `summary()` returns the same text as a string, for when you want to search or keep it.

## Source

`source(thing)` finds where something is defined. For an instance, that's its class. It returns the module, file and line, with a link to that line on GitHub at the version running, where it knows the repository: Home Assistant itself, the Python standard library, or this component once it's set up.

```python
source(hass.states)
source(obj["sun.sun"])
```

## Things to Know

- These are made as they're imported, from the code running on Home Assistant's event loop, as all console code does. Importing them anywhere else, such as from an executor thread, fails.
- Assigning to a name replaces it for that session only. Run the import again to get it back.
