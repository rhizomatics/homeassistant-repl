---
icon: material/road-variant
description: Future plans and ideas for Home Assistant REPL
---

# Roadmap

Offer a convenient environment for developers to explore and debug Home Assistant integrations, and for agents to get first-hand fast feedback on new components and troubleshooting existing ones, with as many safeguards as can be without compromising core capabilities.


## IDE Interface

Offer an interface beyond a basic shell, possibly as a VSCode extension.

### Object Browser

Built: the object tree itself, `obj` at the prompt in API and live modes, with `obj[]` lookup by path or entity id,
`find()` and `show()` (see [The Object Tree](../usage/obj_tree.md)).

Ideas, not started: visualize the `objtree` and the properties of any of its nodes in a UI panel - all of the objects in Home Assistant - entities, devices, actions, areas, labels etc - represented live in an Object Explorer, a tree structure, nested by the "." split name and with the object type and integration_key at the root. The properties of objects can be inspected. 

Logical
```
 - <integration>
   - <domain>
     - <id>
```

Physical
```
 - alexa_devices
   - media_player
     - kitchen_show
   - notify
     - bedroom_echo
   - action
     - play_sound
   - device # maps to a device config entry, same physical device may have several
     - 9949349049030434348434
```

 The object browser makes the largely correct assumption that everything useful lives in an integration

### Enhancements
- Add button reusing Home Assistant dialogs
- Delete, with multi-select, calling regular home-assistant checks
- Copy and paste, similar to how it works in front end for duping automations etc
- Filter by area/label/floor/category/platform/domain/free text
- Handle legacy yaml entities without a `unique_id`
- Actions that don't live in integrations, and other orphans
- A `this` var in the REPL that is the currently highlighted object in the Browser


## MCP Server

Proposed in [RFC0005](../developer/rfcs/0005-mcp-server.md): `ha-repl mcp`, one server for API mode that can only look, and one for live mode with a separate tool for running code, so each can have its own permission.

## Strict Mode

This switch controls trade-off between shell convenience and ability to trial working code for a component.

- Control to switch it off in the toolbar of the REPL. 
- `on` 
  - Access to the core API is exactly as it would be in regular component code. 
- `off`
  - Subset of methods that don't require arguments can be accessed like properties, even if they aren't defined that way, and very common ones, like `state` are auto-wired to be gettable and settable.
  - `async` methods are automatically awaited 
  - if method can't be found looks for `async_` instead (could even strip all those off)
  - 'RegistryEntity` and `Entity` merged, `.hass` stripped

## Other Enhancements
- Drop down button to switch context between different Home Assistant instances
  - Defined in the `ha-repl/config.toml` [DONE, as named servers picked with `--server NAME`; no drop down]
- Read-only Mode
  - Control to switch it off in the toolbar of the REPL. 
  - Caveat about side-effects of supposedly read-only calls and difficulty of knowing what's really read-only. Possibly blanket ban on calling actions.
  - [PARTLY DONE: chosen entities can be hidden or made read-only, with every action that would reach one refused; no read-only mode for everything]
- Click thru from stacktrace to hass code

- Auto clone the source of current HA instance and keep tag aligned with release
  - [PARTLY DONE: `thing??` links to its source on GitHub at the version running, without a clone]
  - On demand also for custom components, both this and core can be disabled for space constrained devices, with `inspect.getsource` as backup

## Improvements

- Efficient transfer of large `sql` results
    - Today a result is built whole in Home Assistant's memory several times over (fetched rows, Arrow arrays, Arrow IPC bytes, base64 text) and sent as one JSON websocket message, about a third larger than the data. `max_rows` is the only protection for a large recorder database
    - Move it to a separate HTTP endpoint in the server component that streams raw Arrow record batches as binary, built chunk by chunk from the database cursor, so server memory stays at one chunk and nothing is base64 encoded
    - Registered as a Home Assistant HTTP view, it keeps what the websocket gave: same port, and Home Assistant's own token authentication
    - Client reads the batches as they arrive and hands them to polars without copying, opening the way to lazy or paged results


## Other Ideas
- VSCode extension
- http caching, using `niquests-cache`
- Way to grep the method names or attributes to find where something is hidden
  - Also hass.data which is the usual place to hide useful things
- safe(r) mode - remove things like stop
- Event subscription and visualization
- Everything runs in the async loop, non async code wrapped as async in HA compatible way. Warn about blocking calls in non-strict
- Persisting context across invocations [DONE: a named session inside Home Assistant keeps its variables until reset or restart]
- Appdaemon support
- Ability to reload custom component classes within the shell `reload(x)` for fast feedback debug/development
  - `jurigged`
- Redirect log statements captured 
- Encryption of the connection beyond Home Assistant's own (authN and authZ are done, see below)
- Session switcher


## Rejected Roadmap

- **An [OpenChamber](https://openchamber.dev) extension**, such as a panel with the Object Browser. It would be a separate JavaScript package to keep up, for a small audience. An MCP server ([RFC0005](../developer/rfcs/0005-mcp-server.md)) would reach OpenChamber along with other agents. Demand from its users would reopen it

## Already Done

- Intellisense, e.g. pop up attribute suggestions when pressing `.` [DONE]
- Work inside iPython [DONE]
- Make the main package more unique and HA specific than `dev_shell` [DONE]
  - `homeassistant-repl`
- Allow it to be set up easily inside any python code (async compatibility)? [DONE]
  - `homeassistant_repl.connect()`
- Remove `rich` from the server side [DONE]
    - Tracebacks from inside Home Assistant are rendered there as rich text and shipped as a string; send the raw traceback data and render on the client instead ([debuglater](https://github.com/ploomber/debuglater) may be an option for serializing it)
    - Same for values and `help()` output, so `ha-repl --json exec` gets clean data from both sides
- Ready for the Marketplace's default repository [DONE, in review]
    - `nanoarrow` and `sqlparse` declared as manifest requirements, not installed at runtime
    - Who is connected - user names, addresses, sessions - taken out of entity attributes, which every user can read, and served to admins only by the `ha_repl_server/clients` websocket command, shown on the dashboard's **Who is connected** card
    - README links point at the documentation site, and the README says how to install and configure the Live Server
- Auto-complete support [DONE]
  - `jedi`? an LSP? [`jedi`, plus a walk of the live object tree]
  - will require to augment rather than replace auto-complete for core python
- REPL improvements
  - `rich` formatting [DONE]
  - [iPython features](https://ipython.org/features/)
    - magic commands
    - object introspection -`?` for help, `??` for source code [DONE]
  - bottom toolbar (prompt-toolkit supports) [DONE]
- User plugins/extensions [DONE]
  - python scripts in a directory
  - functions
    - add own bindings
    - common shortcuts, e.g. to a sensor or set of entities
- Notebook support, e.g. Marimo [DONE]
- Other bindings
  - sql() for the sqlite DB [DONE]
    - or support for a client-side sql client ui
  - api() shortcuts for HA APIs [DONE]
    - https://contributors.home-assistant.io/core/internals/rest-api/
- API Mode
  - API access only, also no need of Marketplace components [DONE]
- Multiple sessions with  optional names [DONE as `-s NAME`]
- **Expose hass** and **Expose sql** switches, with time limits; only an admin can switch one on [DONE]
- Tighten AuthN/AuthZ [DONE]
  - Every command admin only, over Home Assistant's own websocket and tokens
  - Who is connected shown to admins only; activity sensors and a chosen log level for remote commands
- SQL Builder improvements
  - Building the Arrow data and its base64 text now runs in an executor job rather than on Home Assistant's event loop [DONE]