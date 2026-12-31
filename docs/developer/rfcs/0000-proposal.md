---
icon: material/road-variant
description: Initial Proposal for a Developer REPL Shell
---

RFC0000 - A REPL Based Shell for Home Assistant Developers

Project aims are:

- exploring of the APIs in context of a live working instance
- trialling out snippets of code
- debugging code
- hotfixing issues that don't have built in support to do so from existing components.

This is primarily for developers of custom components, and their agents, though may be of interest for other folk tinkering with Home Assistant. It is a potentially sharp tool, so NOT appropriate for general Home Assistant users.

## Back End

A Marketplace component that taps into the Home Assistant and acts as a session server over web sockets: the Live Server, `ha_repl_server`.


## REPL

The REPL shell is a full Python REPL shell, with multi-line editing, history etc, living inside an asyncio loop that exposes the live Home Assistant instance as

* `hass` - the `HomeAssistant` class at the root of the Python API
* `obj[]` - the object tree exposed as a dictionary object

So I can write code at the command line like:

```python
pir = obj["/rflink/binary_sensor/hall_pir"]
pir.state = "on"  # non-strict mode, sets entity state with repl as context
```

The return value of the object is returned to the shell, value printed and available to Python code as `_`. Tracebacks are printed also, as if they were local (in general everything feels like its local)


### Enhancements
- Strict mode to test code vs easy mode for convenient shortcuts
- Drop down button to switch context between different Home Assistant instances
  - Defined in the `ha-repl/config.toml` [DONE, as named servers picked with `--server NAME`; no drop down]
- Read-only Mode
  - Control to switch it off in the toolbar of the REPL. 
  - Caveat about side-effects of supposedly read-only calls and difficulty of knowing what's really read-only. Possibly blanket ban on calling actions.
  - [PARTLY DONE: chosen entities can be hidden or made read-only, with every action that would reach one refused; no read-only mode for everything]
- Click thru from stacktrace to hass code
- Intellisense, e.g. pop up attribute suggestions when pressing `.`
- Auto clone the source of current HA instance and keep tag aligned with release
  - [PARTLY DONE: `thing??` links to its source on GitHub at the version running, without a clone]
  - On demand also for custom components, both this and core can be disabled for space constrained devices, with `inspect.getsource` as backup

## Other Ideas
- Work inside iPython
- VSCode extension
- http caching
- API Mode
  - API access only, also no need of Marketplace components
  - TBD: whether actions/services get folded into the object tree, or left separate
- Other bindings
  - sql() for the sqlite DB 
    - or support for a client-side sql client ui
  - api() shortcuts for HA APIs
    - https://contributors.home-assistant.io/core/internals/rest-api/
- REPL improvements
  - `rich` formatting 
  - [iPython features](https://ipython.org/features/)
    - magic commands
    - object introspection -`?` for help, `??` for source code 
  - bottom toolbar (prompt-toolkit supports) 
- User plugins/extensions
  - python scripts in a directory
  - functions
    - add own bindings
    - common shortcuts, e.g. to a sensor or set of entities
- Way to grep the method names or attributes to find where something is hidden
  - Also hass.data which is the usual place to hide useful things
- Notebook support, e.g. Marimo
- safe(r) mode - remove things like stop
  - [PARTLY DONE: **Expose hass** and **Expose sql** switches, with time limits; only an admin can switch one on]
- Event subscription and visualization
- Auto-complete support 
  - `jedi`? an LSP? [`jedi`, plus a walk of the live object tree]
  - will require to augment rather than replace auto-complete for core python
- Everything runs in the async loop, non async code wrapped as async in HA compatible way. Warn about blocking calls in non-strict
- Persisting context across invocations [DONE: a named session inside Home Assistant keeps its variables until reset or restart]
- Appdaemon support
- Multiple sessions with a session switcher and optional names [DONE as `-s NAME`; no switcher]
- Ability to reload custom component classes within the shell `reload(x)` for fast feedback debug/development
  - `jurigged`
- Redirect log statements captured 
- Tight authN / authZ / encryption
  - [PARTLY DONE: every command admin only, over Home Assistant's own websocket and tokens]

## MVP 

- Basic REPL
  - strict mode only
  - `hass` binding only (entities accessible via usual hass calls)
  - packaged as CLI with `exec` and interactive mode, session name and session reset flag and `HASS_SERVER`
- Object browser
  - out of scope
  - so also no `this` or `obj[]`
- VSCode integration
  - out of scope
- Marketplace (HACS) Component
  - server side session management (session reused indefinitely until reset)
  - stdout and traceback reflection to shell
  - admin-only websocket
  - clean up sessions after x hours

