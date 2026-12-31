# What's New

!!! note
    For live mode, generally the client and server component have to be on the same version. Different versions *might* work
    with each other for point releases

# 1.7.0

## ✨ Enhancements
- **`ha-repl scratch`, a throwaway Home Assistant in one command**, on your own machine, with demo devices, the Live Server and a token already there. For trying `ha-repl` out, exploring what Home Assistant really does, and testing an integration
  - `ha-repl scratch start --component custom_components/mything` has your integration in it, and `ha-repl scratch restart` picks up changed code
  - It needs `uv`, and no container. Linux, macOS and WSL
  - It deletes itself after 4 hours, and is never used in place of a server you've configured
  - The agent skill has an agent start one when it has no server to use
  - See [Scratch Home Assistant](https://homeassistant-repl.rhizomatics.org.uk/usage/scratch/)
- **The agent skill is available in many more agents**, and with any model, as [rhizomatics/agent-plugins](https://github.com/rhizomatics/agent-plugins) now holds the skill itself, where it had only a pointer that Claude Code could follow
  - In [OpenChamber](https://openchamber.dev), add `rhizomatics/agent-plugins` as a source in **Settings → Skills → Catalog**
  - In [OpenCode](https://opencode.ai), one line of configuration has it in every project, and picks up new versions by itself
  - Claude Code, pi and `npx skills` are as before. See [Agent Skill](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/#agent-skill) for each
  - This doesn't need 1.7.0: it works already
- **A timeout now stops code that never waits**, such as a loop that doesn't end, which would hold up all of Home Assistant until it was restarted. For `ha-repl exec -t SECONDS`, and `exec` in `ha-repl mcp live`, where it's 30 seconds unless changed
  - Ctrl-C and the Stop button still can't reach such code, so the interactive shell, which has no timeout, isn't covered
  - Needs the Live Server at this version, and not on Windows
- **Look up the events Home Assistant fires**, with `ha-repl find --type event`, or `find_events` in both MCP servers. Home Assistant accepts any name when something listens for an event, so a misspelt one never runs, with no error
  - Uses the [Event Catalogue](https://homeassistant-repl.rhizomatics.org.uk/events/), a copy of which now comes with `ha-repl`, so works with no Home Assistant to connect to
  - With one, it counts each event's listeners, and shows any for an event that isn't in the catalogue, with what may have been meant
  - The agent skill says to look here before listening for an event
- **24 more events in the Event Catalogue**, among them `hue_event`, `deconz_event`, `nest_event`, `zha_event` and three of Z-Wave JS's. It had missed those fired with a constant that isn't named `EVENT_*`

## 🐛 Bug fixes
- **A generator expression with a call in it works**, such as `sorted(str(k) for k in hass.data)`. It failed with "'async_generator' object is not iterable", as calls in it were awaited for you
  - Calls to async functions in one are no longer awaited, as Python can't do that and keep it an ordinary generator. Use a list, `[f(x) for x in y]`, where they still are

# 1.6.1

## 🐛 Bug fixes
- **The Live Server's Configure form can be saved again.** It said "Not all required fields are filled in", as the two limits in the folded-away **Limits** section started empty. They now show what they're set to, 500 unless changed

# 1.6.0

## ✨ Enhancements
- **`ha-repl mcp`, an MCP server for agents to look things up with**, through Home Assistant's API, so it needs no Live Server
  - Three tools, `find_entities`, `find_actions` and `doctor`. None of them can change anything, so an agent can be allowed them without being allowed to run code
  - The connection and token are let go after 5 idle minutes, and a `token_command` is run again for the next
  - `find_entities` can give an entity's attributes too, such as what a light supports, less any credentials
  - A domain, integration or path that nothing has is noted, with the closest there is, so a mistyped one isn't taken for there being none. `ha-repl find` does the same
  - `ha-repl mcp live` is a second server, using the Live Server. It adds `inspect`, `sql` and `exec`, which runs any Python inside Home Assistant, so can change anything. Being separate tools, an agent's user can allow the look-ups and still be asked about `exec`
  - An optional extra, `homeassistant-repl[mcp]`. See [MCP Server](https://homeassistant-repl.rhizomatics.org.uk/usage/agents/#mcp-server)
- **`ha-repl find` and `ha-repl sql`**, to look up entities and actions, and query the recorder, from a shell. Each can be allowed by itself in an agent's permissions, where `exec` can't tell a query from anything else
- **Shield entities from shells and agents**, hidden altogether or read-only, in the integration's **Configure**
  - Actions that would reach a shielded entity are refused, whether by entity id, area, device, floor, label, group, scene or `all`
  - `obj` gives a read-only entity as a copy with nothing to call. A hidden one isn't in `obj`, `hass.states` or completion, and `sql` leaves out its states and statistics
  - It guards against mistakes, and isn't a security boundary: live sessions run any Python, and API mode doesn't come through the Live Server. See [Shielding Entities](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#shielding-entities)
- **The agent skill installs in [pi](https://pi.dev)**, with `pi install git:github.com/rhizomatics/homeassistant-repl`, and [Agent Skill](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/#agent-skill) now says how for OpenCode too
- **How to add [skills of your own](https://homeassistant-repl.rhizomatics.org.uk/usage/agents/#adding-your-own-skills)** for coding agents, share them, and when to use one rather than an `ha-repl` plugin

## 🐛 Bug fixes
- **A loop over `hass` that adds to a local list, dict or set no longer loses what it added.** The loop runs inside Home Assistant with a copy, which wasn't brought back, so the list stayed empty with no error
  - `count += 1` in such a loop works too, rather than failing with a `NameError`
- `ha-repl --json inspect` has `notes`, saying why when it can't tell what something is, such as a call
- A `token_command` no longer reads what's piped to `ha-repl exec -`

# 1.5.1

## ✨ Enhancements
- **A [Domain Catalogue](https://homeassistant-repl.rhizomatics.org.uk/domains/)**, a companion to the Event Catalogue: the domain of every integration that ships with Home Assistant core, whether it has entities and actions of its own, which entities it provides, its events and its config entry version
  - Shows domains upcoming or going in the next release, from Home Assistant's dev branch, with an RSS feed, and CSV and JSON downloads
  - Rebuilt each week with the Event Catalogue, whose integrations now link to it
- **Errors now have hints for what you may have meant**
  - A mistyped entity id, path, area or label in `obj` gives the closest there are. An entity that's there but can't be had says why: it's under another integration, disabled, or only a state
  - A mistyped table or column in a `sql` query, or a table in `sql.table()`, gives the closest there are
  - Python's own `Did you mean: 'states'?`, for a mistyped attribute or variable, is no longer left out of tracebacks
  - In `ha-repl --json exec`, `error` has a new `notes` list, for these and any other notes on the exception
  - Those from inside Home Assistant, such as `obj` in live mode, need the Live Server at this version

## 🐛 Bug fixes
- The Event Catalogue's filters no longer make Safari pause, on macOS or iOS

## 📝 Other changes
- The *See also* links that `help()` shows for Home Assistant's classes, and those in the documentation, go straight to Home Assistant's new [Contributors site](https://contributors.home-assistant.io/), rather than being redirected from the old developer site

# 1.5.0

## ✨ Enhancements
- **Imports from Home Assistant work in live mode without it installed locally**, as when run with `uvx`
  - `from homeassistant.helpers import entity_registry as er`, or anything else from `homeassistant` or `custom_components`, runs inside Home Assistant if your own Python doesn't have that package. Before, it failed with `ModuleNotFoundError` unless it shared a line with something using `hass`
  - They complete too, from the modules of the Home Assistant you're connected to, custom components included. Nothing is imported to do so. Needs the Live Server at this version
  - Completing an import no longer offers `hass` and `obj`
- **`ha-repl doctor`** checks the configuration, connection, token, Live Server, versions, and whether `hass` and `sql` are switched on, and says what to do about any problem. It runs no code, and works with older Live Servers. `--json` for agents. See [Checking the Setup](https://homeassistant-repl.rhizomatics.org.uk/help/troubleshooting/#checking-the-setup)
- **`ha-repl --json exec --max-output N`** cuts each of `stdout`, `value` and the error's text to `N` characters, so an unexpectedly big answer doesn't swamp an agent
- **`ha-repl sessions` gives the type of each variable**, with the Live Server at this version
- **Agent skill** has a recipe for watching state changes or events across several `exec` calls
- **`PYTHON_COLORS=0` turns off colour**, as `NO_COLOR` does, and as Python 3.14 already did for `ha-repl --help`

## 🐛 Fixes
- **Completing or describing a missing key no longer adds it to a `defaultdict`**, such as the indexes in Home Assistant's registries: `ent_reg.entities._area_id_index["typo"].` left an empty entry behind
- **Listing or describing a function no longer runs the `__repr__` of its default values.** Other than plain ones, they're shown as their type, `<UndefinedType>`, as they already were under the prompt

# 1.4.0

Changes asked for in the review for the Marketplace's default repository.

## 🔒 Security
- **Who is connected is for admins only**
  - The sensors' attributes no longer hold user names, addresses or each client's details, since every Home Assistant user can read them, admin or not. Entities keep the counts and times, and *Last command* its `command_type` and `session`
  - The detail comes from a new admin-only websocket command, `ha_repl_server/clients`, and is shown on the dashboard's new **Who is connected** card (`custom:ha-repl-clients-card`), which other users don't get
  - Who sent the last command and who last disconnected still carry on through a restart, saved where only Home Assistant reads them rather than in attributes
- **⚠️ Breaking:** automations or templates reading the `users` or `clients` attributes of *Connected clients*, or `user` on *Last command* or *Last disconnected*, need to change. See [Watching Who Uses It](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#watching-who-uses-it)

## ✨ Enhancements
- **`sql` no longer holds up Home Assistant while it builds a large result**: the Arrow data and its encoding are made in an executor job, not on the event loop
- **`nanoarrow` and `sqlparse` are now listed requirements of the Live Server**, installed by Home Assistant with it rather than by the integration when it starts
- **README** links go to the documentation site, and it now says how to install and configure the Live Server

# 1.3.1

## ✨ Enhancements
- **Dashboard**: picked from *Community dashboards*, it comes with its title, *Home Assistant REPL*, and a console icon filled in (Home Assistant 2026.12 on)

# 1.3.0

## ✨ Enhancements
- **Dashboard for the Live Server**
  - Listed under *Community dashboards* when adding a dashboard: usage over the past week, the *Stop running code* button, the *Expose hass* and *Expose sql* switches, and who is connected and what they last ran
  - Built from the Live Server's entities each time it opens, so renamed entities still show
  - Also as YAML to paste in. See [Dashboard](https://homeassistant-repl.rhizomatics.org.uk/usage/dashboard/)

# 1.2.1

## ✨ Enhancements
- **Sensor Entities for commands received, and bytes in/out**
  - New sensors since Home Assistant started: *Commands*, *Data received* and *Data sent*, with long-term statistics
  - Each entry in *Connected clients*' `clients` has its own `bytes_in` and `bytes_out`, beside its `commands`
  - Every message is counted, completions included. Changes in data alone reach the sensors at most every 10 seconds
  - See [Watching Who Uses It](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#watching-who-uses-it)

## 🐛 Fixes
- *Last command*'s `command` attribute is now `command_type`, since it holds the type of command (`exec`, `sql`, `cancel`, `reset` or `stop`) rather than the code run. 

# 1.2.0

## 🔒 Security
- **Sensor Entities for Live Server sessions**,
  - On the integration's device: 
    - *Connected clients*, with who, from where, since when and what each has run
    - *Connected since*
    - *Last disconnected* and who
    - *Last command*, with who sent it, what kind and in which session
    - *Running code*, on while anything runs
    - *Sessions*. 
  - *Last command* and *Last disconnected* carry on through a restart. 
- An automation can now tell you whenever someone connects. See [Watching Who Uses It](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#watching-who-uses-it)
- **Switch Entities to control access to for `hass` and `sql`**
   - *Expose hass* and *Expose sql*, alongside **Configure**
     - A dashboard or an automation can switch them off, overnight say.
     - Only an admin can switch one on: any user can use a switch, so turning one on is refused to anyone else. 
     - Switching either way drops a time limit set in **Configure**
- **Choose Log Level for Remote Commands to Home Assistant Log**
  - Choose in **Configure**: `debug`, `info` or `warning`, `info` unless changed. 
  - Code that raised an error or was stopped, a failed query and a run cut off by its connection closing are logged a level higher, at `warning`, or `error` if the level is `warning`. 
  - Clients connecting and disconnecting are logged too, with their address. 
  - See [Stopping Code and the Log](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#stopping-code-and-the-log)
  - Before, every command was logged at `warning`. Since Home Assistant's log shows `warning` and above unless told otherwise, only commands that went wrong now show there by default: choose `warning` to see them all as before
  - Use [Remote Logger](https://remote-logger.rhizomatics.org.uk) to send this to a syslog or OTel logging service or view on the local Home Assistant log viewer
- Diagnostics say how many clients are connected and when the last command came, but not who or from where
- The [Privacy](https://homeassistant-repl.rhizomatics.org.uk/help/privacy/) page covers what the log and the sensors keep, and who can see them

## ✨ Enhancements
- **Improved Auto Complere for Loops and Comprehensions**
  - A loop or comprehension variable completes, in the shell and from Home Assistant
  - Example getting to `e.` when typing in `[e for e in ent_reg.entities.values() if e.` 
    - Offers a registry entry's attributes
    - `e.` in a `for e in hass.states.async_all():` block a `State`'s attributes.
  - Its items are found from a plain list, tuple, set or dict, or from the type the iterable's annotation gives them, through Home Assistant's generic registry classes.
  - No code runs on the server to provide this, only values cached already by Home Assistant core
- A transparent pie as the integration's icon in Home Assistant, in place of the old one

## 🐛 Bug Fixes
- Completing after something Home Assistant couldn't follow, such as `e.` in a comprehension, stopped the shell with `Exception 'incomplete'`. The client now copes with an older server's answer too.

## 📝 Other changes
- Client and server both change: update both
- Icons used in Home Assistant now match the web site, and "devshell" icons removed

# 1.1.0

## ✨ Enhancements
- In Home Assistant's own Debug console, `from custom_components.ha_repl_server.console import *` brings in `obj`, `ent_reg`, `dev_reg`, a `help()` that shows its summary in the console rather than the log, and `source()` for a GitHub link to an object's source. See [In the Debug Console](https://homeassistant-repl.rhizomatics.org.uk/usage/debug_console/)
- `ent_reg` and `dev_reg`, the entity and device registries, are there in live and exec sessions alongside `hass`, without `er.async_get(hass)` each time. Like `hass`, they're there only while the integration's "Expose `hass`" option is on, and a statement using them runs inside Home Assistant
- `help(hass)` and `hass?` list attributes as well as methods: `hass.states`, `hass.services`, `hass.config`, `hass.bus` and the rest of what an object is given in `__init__` or declares, each with its type. Cached properties, such as `hass.is_running` or an entity's `unique_id`, are listed under Properties
- `obj.find()` takes an entity id or action name: `obj.find("todo.shopping_list")`, `obj.find("sensor.barn")` for every sensor starting with `barn`, `obj.find("mqtt.publish")`. Any pattern without a `/` is matched against entity ids and action names as well as paths. Before, the `.` made it a regular expression matched only against paths, which start with `/`, so it found nothing
- Completion reads a cached property's value once it has one, both functools's and propcache's (`cached_property`, and `under_cached_property` used all over Home Assistant), so it completes from the value's real class. Before it's worked out, it's followed by its return annotation, like a property. Nothing is run either way ([#50](https://github.com/rhizomatics/homeassistant-repl/issues/50))
- In live mode, a string in a statement that runs locally, such as a `hass_api` call, completes entity ids, domains, actions and config entry ids from Home Assistant ([#50](https://github.com/rhizomatics/homeassistant-repl/issues/50))
- Client and server both change: update both

## 📝 Other changes
- Now automatically tested on every build and release for Home Assistant **2026.12** release.
  - No changes required for compatibility
  - Supported range is now `2026.8` to `2026.12`
  - `2026.8` will continue until `2027.2` is released
- No more deprecation warning about `UNDEFINED` from Home Assistant 2026.12 on, when the integration loads. Home Assistant removes that alias in 2027.12. Earlier versions still work

## 📚 Documentation
- Docs overhauled, with new and restructured sections for *Usage*, *Configuration*, *Help*
- New articles
  - Using ha-repl functionality from inside new **Home Assistant Debug Console**
  - Guidance for coding agents like Claude Code using ha-repl for debugging or trialling ideas

# 1.0.3

## ✨ Enhancements
- A function or lambda that takes a `hass` or `obj` parameter is executed server-side in live and exec modes. Previously this was only the case if these objects were referred in the body of the function. 

  ```python
  def detail(hass):
      return open("/config/x.json").read()
  ``` 
  In the above example `detail(hass)` reads Home Assistant's file. 
  - Before, the function was defined locally and the call was refused, unless its body happened to use `hass`. 
- Client only: the server component is unchanged

## 📝 Other changes
- Standard brand logos added

# 1.0.1

## ✨ Enhancements
- The [Event Catalogue](https://homeassistant-repl.rhizomatics.org.uk/events/) has an [RSS feed](https://homeassistant-repl.rhizomatics.org.uk/events/rss.xml): each update to the catalogue lists the events that are new, removed, changed, and upcoming or going on Home Assistant's dev branch

## 🐛 Bug Fixes
- Code inside Home Assistant that takes more than 30 seconds without printing - waiting on an event, say - is waited for. Before, the connection was reported lost after 30 seconds and made again, though the code was still running

# 1.0.0

## 🏆 Platinum
The Live Server now reaches **Platinum**, the top level of Home Assistant's [Integration Quality Scale](https://contributors.home-assistant.io/core/quality-scale/). Each of its 54 rules is done, or doesn't apply to an integration like this one, as `quality_scale.yaml` records rule by rule. Self-assessed: it's a custom integration, so not reviewed by Home Assistant.

- **Diagnostics**: *Download diagnostics* on the integration's page gives its version, options, whether `sql` loaded and why not, and its sessions by name and variable name, never a variable's value
- **Repairs**: a repair issue says when `sql` couldn't be loaded, and why, until it loads or is switched off
- **Docs**: [Known Limitations](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#known-limitations) and [Troubleshooting](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#troubleshooting) for the Live Server
- **Tests**: every module of the Live Server over 95% covered, from 84% overall. The tests that took it there found the two bugs below
- **Typing**: strictly typed, and its sessions kept in the config entry's runtime data

## 🚧 Work in Progress
- The [Event Catalogue](https://homeassistant-repl.rhizomatics.org.uk/events/) is a work in progress now, no longer experimental: it's in the top menu, listed for search engines and in `llms.txt` for agents, and carries on being built up

## 🐛 Bug Fixes
- In live mode, `obj.values()` and `obj.items()` at the root of the tree work, and `"mqtt" in obj` is true for an integration `obj.keys()` lists. Each of the integrations' bare names was taken for an entity id, so looking one up failed
- In live mode, raising an exception whose own message can't be made - its `__str__` raises - is reported as an error, with `<exception str() failed>` for its message. Before, the command failed instead of answering

# 0.16.0

## ✨ Enhancements
- A lost connection to Home Assistant is made again automatically, in live and API modes - after the shell was left idle behind a proxy, or Home Assistant restarted. See [Lost Connections](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/live_mode/#lost-connections)
    - Commands that only read, such as `sql(...)`, are asked again on the new connection, so they just work
    - Code for inside Home Assistant is never sent twice: after a quiet spell the connection is checked before the code goes. If it's lost while the code runs, the shell says it may or may not have finished
    - Live mode says which session variables have gone, if Home Assistant restarted meanwhile
    - When Home Assistant can't be reached, that's one line rather than a traceback, and the shell stays up. Before, losing the connection while running code in Home Assistant quit the shell

## 🐛 Bug Fixes
- `help` without calling it, and `help?`, say how to use help, rather than showing a function's address or a bare signature ([#44](https://github.com/rhizomatics/homeassistant-repl/issues/44))
- `thing?` for a name the shell doesn't have says so in a line, rather than with a `NameError` traceback - `sql?` in API mode says `sql` is only in live mode ([#44](https://github.com/rhizomatics/homeassistant-repl/issues/44))

## 🧪 Experimental
- An [Event Catalogue](https://homeassistant-repl.rhizomatics.org.uk/events/): the event types Home Assistant core declares and fires, which Home Assistant itself keeps no list of. Found each week by scanning core's source, with what each one is and how that was decided, in one table with a filter and sortable columns, and a CSV download for a spreadsheet
    - A first draft, to see whether it's worth building on: some verdicts are heuristics, marked *probably*, and only Home Assistant core is covered, not Marketplace integrations or other custom components
    - Feedback welcome in [Ideas](https://github.com/rhizomatics/homeassistant-repl/discussions/categories/ideas): missing or wrong events, and what you'd use it for. [RFC 0003](https://homeassistant-repl.rhizomatics.org.uk/developer/rfcs/0003-event-assistance/) has where it might go next

# 0.15.0

## ✨ Enhancements
- For selected string values, completion offers what Home Assistant has for the name the string is given to - a parameter, keyword argument or dict key
    - Entity ids, with their names, for `entity_id` and `entity_ids`: `hass.states.get("`, `entity_id="`, `target={"entity_id": "`, and a list given to any of them
    - Action domains for `domain`, and the actions of the domain already given for `service` and `action`: `hass.services.async_call("light", "`
    - Config entry ids, with their integration and title, for `entry_id` and `config_entry_id`
    - In live mode from Home Assistant itself, which needs the server at this version; in API mode from the cached states and actions, for `hass_api` calls too
    - Implements step 4 of [RFC 0002](https://homeassistant-repl.rhizomatics.org.uk/developer/rfcs/0002-auto-completed/
- The line under the prompt shows where what's typed will run, `HA` or `local`, and why Enter would refuse it, if it would - a statement using both `sql` and `hass`, or a local value that can't be copied over - before it's sent
    - And a syntax error, once the cursor has left the line it's on, in API mode too
    - Implements step 5 of [RFC 0002](https://homeassistant-repl.rhizomatics.org.uk/developer/rfcs/0002-auto-completed/)
- `sql("` completes table names after `from` and `join`, a table's columns after its name or alias and a `.`, and elsewhere the columns of the tables named so far - in single or triple quotes, over several lines. `sql.table("` completes table names

# 0.14.1

## 🐛 Bug Fixes
- The live server loads again on Home Assistant 2026.8.x. 0.14.0 imported `probatio`, which Home Assistant only ships from 2026.9
## 📚 Documentation
- Replaced references to HACS with 'Marketplace'

# 0.14.0

This release brings auto-complete for code and the object tree, integrated help/source-code lookup, much improved CLI history and lots more.

## ✨ Enhancements
### Shell History
- A whole statement or block is edited and kept in history as one entry, in live and API modes alike
  - Up brings back a complete `for` loop, `def` or `with` block, and any line of it can be changed before running it again
  - Enter runs the code once it's complete, and the cursor is at the end. Otherwise it starts a new line, indented to match, one level deeper after a `:` and one shallower after `return`, `pass`, `break`, `continue` or `raise`
  - A block is ended by an empty line, as before. Alt-Enter (Esc then Enter) runs what's there straight away
  - Entries already in the history file from earlier versions are still there, a line each

### Cancel Operations
- Ctrl-C while a command runs stops it, rather than the shell
  - Code running inside Home Assistant is stopped there, and its traceback shows where it had got to. A second Ctrl-C stops waiting for it
  - Local code stuck in a blocking call is interrupted by a second Ctrl-C
  - Also in API mode, for its local code
  - Stopping code inside Home Assistant needs the server component at this version

### Live Server Controls
- Completion's limits, 500 items and 500 milliseconds an answer by default, are options in a **Limits** section of the *Configure* form
- New **Stop running code** button on the integration's device, stopping whatever is running in every live session
- New `ha_repl_server/cancel` websocket command, which Ctrl-C in the shell sends
- Every command is written to the Home Assistant log at `warning`, so it shows by default, with the user who sent it
  - On a logger of its own, `custom_components.ha_repl_server.commands`, to quieten without hiding other warnings
  - The code run, then its outcome: the value or error, how much output, and how long it took
  - Each SQL query, and its row count and time, or its error
  - Each stop and reset

### Auto-Complete
- Tab completes names, attributes and keys in both shells, and a menu opens by itself after a `.`, in a key, and after two letters of a name ([RFC 0002](https://homeassistant-repl.rhizomatics.org.uk/developer/rfcs/0002-auto-completed/), steps 2 and 3)
  - Nothing is run to complete: no property, call, or lookup in anything but a plain `dict`, `list` or `tuple`, or the object tree - return and property annotations are followed instead
  - `obj["` completes paths, and entity ids at the root, and `obj.find("` paths
  - In live mode, a statement using `hass`, `obj` or a variable living in Home Assistant is completed by Home Assistant, from the session itself, even while code runs there. Needs the server component at this version
  - Local code the walk can't follow, such as a loop variable, is completed by [jedi](https://jedi.readthedocs.io), now a dependency
  - What's typed matches anywhere in a name, in any case - names starting with it first
  - Inside a call, its signature is shown under the prompt with the argument being typed in bold, and its parameters not yet given complete as `name=` (step 5)

### Help
- IPython style help in both shells (step 6)
  - `?` on its own: what the shell offers in its mode, and its keys
  - `thing?`: `help(thing)`, run where `thing` lives, so `hass?` is answered by Home Assistant. Never calls anything to get there
  - `thing??`: file and line of its source, and a link to that line on GitHub at the version running - Home Assistant's release or beta tag, this project's, or Python's
  - For an attribute its class declares or documents, `thing?` gives its declared type and what the class's docstring says about it, rather than help on the value's type - `sql.tables?` no longer describes `list`
  - Ctrl-Space (or Ctrl-Shift-Space) describes the name under the cursor, or the call it's in - signature and docstring - above the prompt, without running anything
- New `ha-repl inspect EXPR`, the same description for an agent, routed as `exec` is: `--json` gives it with the source location, `--source` adds the location to plain text
- New `ha_repl_server/complete` websocket command, for completions, signatures (`kind: "signature"`) and source locations (`kind: "source"`), and `ha_repl_server/info` lists the commands a server has

### Object Tree
- `obj["` completes paths, and entity ids at the root, in IPython, Jupyter and Marimo, for `obj` from `connect()` as well as in live mode (step 1 of [RFC 0002](https://homeassistant-repl.rhizomatics.org.uk/developer/rfcs/0002-auto-completed/))
- A registry entry's keys complete as attributes there too: `entity.registry_entry.uni<TAB>`


## 🐛 Fixes

- A connection lost while the shell is open - Home Assistant restarting, say - is reported as `Connection closed`, rather than a traceback from the HTTP library, and leaving the shell still works


## 📚 Documentation
- [RFC 0002](https://homeassistant-repl.rhizomatics.org.uk/developer/rfcs/0002-auto-completed/) has the results of its step 0 spike, and where `ha-repl` would still differ from the Debug console once it's done
- New [Debug Console](https://homeassistant-repl.rhizomatics.org.uk/usage/debug_console/) page, comparing `ha-repl` with the Debug console that Home Assistant 2026.11 adds

## 📝 Other changes
- If `nanoarrow` can't be installed or loaded, only `sql` is switched off, with the reason in the log and the shell, rather than the whole integration failing to load
  - `nanoarrow` and `sqlparse` are installed when the integration starts, no longer as its manifest requirements

# 0.13.0
## ✨ Enhancements
### SQL
- A result column of a Recorder table comes back as what it holds, going by how `db_schema` declares it
  - A `_ts` column (`TIMESTAMP_TYPE`) and a `DATETIME_TYPE` column as a `datetime` in UTC, in place of seconds since the epoch or text
  - `context_id_bin` and `context_parent_id_bin` as the ULID text of `context.id`, and `context_user_id_bin` as the user id, in place of bytes
  - `sql("...", raw=True)` leaves every value as the database has it
  - Needs both the client and the server component at this version
- A result has the `query` it came from

### Object Tree
- Actions (services) are in the tree, in an `action` level beside each integration's entity domains - `obj["/mqtt/action/publish"]`
  - Call one to run it, with its data as keyword arguments and `target` for what it acts on: `obj["/light/action/turn_on"](target={"entity_id": "light.shed"}, brightness=128)`
  - What an action that answers gives back is returned
  - `name`, `description`, `fields` and `supports_response` describe it, as does `obj.show(path)`, with the names and descriptions the frontend shows for the action and each of its fields
  - The find methods go through actions as well as entities: `obj.find_names(domain="action")` gives every action, and a search with no `domain` now gives both
  - `object_type="entity"` or `object_type="action"` keeps a find to the one kind. `"device"` is accepted, for when devices are in the tree
  - In live, exec and API mode alike. An integration with actions and no entities is now in the tree
  - Live mode needs the server component at this version

### Live Mode
- New `rebind()`, to put back any of the shell's own names - `hass`, `obj`, `sql`, `hass_api`, `show`, `help`, `MODE`, `SERVER` - that has been assigned over, and run the plugins again
  - `rebind(plugins=False)` leaves the plugins alone
  - Also in `ha-repl exec` and API mode

### Live Server
- `hass` and `sql` can each be given a time limit, in minutes, from the integration's *Configure* form, after which that one is switched off again
  - Left empty, it stays on, as before
  - The limit survives a restart of Home Assistant, and one that ran out while it was stopped is applied when it starts
  - *Configure* shows the minutes left on a running limit, to change or clear

# 0.12.0
## ✨ Enhancements
### SQL
- New virtual tables, to query as if they were real ones, in place of the join almost every query on these tables needs
  - `state_history` is `states` with each row's `entity_id` as the first column
  - `event_history` is `events` with each row's `event_type`
  - `statistics_history` and `statistics_short_term_history` are `statistics` and `statistics_short_term` with each row's `statistic_id`
  - `sql("select * from state_history where entity_id = 'sensor.outside_temperature'")`
  - They leave out the legacy columns and the join key
  - Nothing is created in the Home Assistant database - a virtual table is added to the query as a `with` clause when the query mentions it
  - `sql.tables` lists them, each as a `VirtualTable` object rather than a `Table`, with a `virtual` flag and the query it stands for as its `definition`
  - Needs both the client and the server component at this version



### Live Mode
- New `show(thing)`, to look inside an object that otherwise prints as little more than its class name: its attributes and their values, in colour, one to a line
  - `show(hass.config)`, `show(hass.states.get("sun.sun"))`
  - Names starting with an underscore are left out unless `private=True`, and methods unless `methods=True`
  - Anything enormous is cut short, with a count of what was left out, so `show(hass.data)` is safe - `max_items`, `max_string` and `depth` set how much is shown
  - Nothing new is installed in Home Assistant: the server sends a description of the object, and the shell draws it
  - Works on local objects too, and in `ha-repl exec`, where it comes back as text

## 📚 Documentation
- The agent skill and *Examples* cover querying state history, events and long term statistics, and looking inside objects with `show()`

# 0.11.1
## 🐛 Fixes
### Live Mode
- A name used only in a type annotation no longer decides which side a statement runs on, and no longer stops it running inside Home Assistant because it "only exists in the local session"
- A bare declaration, such as `hass: HomeAssistant`, is no longer treated as an assignment

## ✨ Enhancements
### Plugins
- `homeassistant_repl.plugin` declares `MODE`, `SERVER`, `hass`, `obj`, `sql` and `hass_api` for linters and type checkers, to import under `TYPE_CHECKING`
- The package now carries a `py.typed` marker

## 📚 Documentation
- *Plugins* covers importing a component's own classes, and type checking a plugin
- A link is given to the example [Supernotify ha-repl plugin code](https://github.com/rhizomatics/supernotify/blob/main/.ha-repl/plugins/10-supernotify-internals.py)

# 0.11.0
## ✨ Enhancements
### Configuration
- Implementation of [RFC-0001: Persistent Config](https://homeassistant-repl.rhizomatics.org.uk/developer/rfcs/0001-persistent-config/)
- Servers can be named in `~/.config/ha-repl/config.toml` and chosen with `--server NAME` or `HASS_SERVER=NAME`, with `default` picking one when neither is given. `--server` still takes a URL
  - A server's token comes from the file, from a command (`token_command`, for a secrets manager) or from a named environment variable (`token_env`)
  - `HASS_TOKEN` is only used with a URL, never with a named server
  - `ha-repl servers` lists the servers configured, without their tokens
- Python files in `~/.config/ha-repl/plugins/` are run at the start of every session, including `ha-repl exec`, for helper functions and bookmarked expressions. `--no-plugins` skips them
  - `MODE` (`"live"`, `"exec"` or `"api"`) and `SERVER` (the configured server's name) are set, so one file can adapt to where it is running
- A repo can carry its own `.ha-repl/` directory, layered over the one in the home directory. It is ignored until allowed with `ha-repl trust`, and again whenever its contents change
- `session`, `ttl` and `auto_await` can be given defaults in `config.toml`. `--auto-await` is new, to turn it back on for one run
- `homeassistant_repl.connect()` accepts a server name, e.g. `connect("house")`
- See the new *Configuration* and *Plugins* pages

### API Mode
- `ApiEntity` is closer to the real `Entity`, so more code works unchanged in both `api` and `live` mode
  - `registry` is renamed `registry_entry`, and can be read by attribute as well as by key: `e.registry_entry.unique_id`
  - `platform` is still the integration's name as a string, and also has `platform_name` and `domain`
  - New properties with the real `Entity` names: `unique_id`, `available`, `enabled`, `device_class`, `unit_of_measurement`, `icon`, `entity_picture`, `supported_features`, `assumed_state`, `attribution`, `entity_category`, `has_entity_name` and `translation_key`
  - The same applies to `obj.mode("api")` in live mode, so the server component needs updating too

## 📚 Documentation
- Reorganized and improved the configuration and installation

# 0.10.0
## ✨ Enhancements
### Help
- `help()` on something local - `obj` in API mode, `sql` and its results, tables and rows - now gives a short summary of what it is for, its methods, properties and attributes, as it already did for objects inside Home Assistant. Special methods, inherited members, data descriptors and the method resolution order are left out
- `help(thing, full=True)` gives Python's own full help page, on either side
- `help(obj)` explains how to use the object tree
- Type annotations in the summary are no longer shown in quotes
### SQL
- `sql.table("states")` returns the `Table` object for a single table, by name
- `Table` objects have `class_name` and `description`, the name and docstring of the class the Recorder maps to the table, e.g. `States` and `State change history.`
- Legacy columns - those Home Assistant marks `UNUSED_LEGACY_COLUMN`, still in a table but no longer written to - are now told apart
  - `Column` objects have a `legacy` flag
  - `columns` and `column_names` on a `Table` leave them out, unless the table came from `sql.table("states", legacy=True)`
  - A query result keeps them out of view - in `show()`, rows, dataframes and exports - unless the query names them or `sql(..., legacy=True)` is used. Setting `legacy = True` on the result afterwards brings them into view without a new query
- `show()` on a result no longer cuts off at 6 columns by default, so it shows the same columns as a row from `result[0]`. Use `max_cols` to cap them
- Indexing a result with a row number, e.g. `sql("select count(*) from events")[0]`, returns a `Row` object - its values, readable by position or column name, with its column names and `Table`
- `columns` and `column_names` on a `Table` object are now properties, not methods
## 📚 Documentation
- Added help on using `ha-repl` from the **Studio Code Server** and **Advanced SSH** Home Assistant apps (aka addons), and using `ttyd`
- Lots more examples of how to use all the builtins

# 0.9.0
## Live Server
- No longer needs `homeassistant-api`: `hass_api` is the shell's own local REST client, and is no longer also bound inside Home Assistant
## Live Shell
- A variable assigned inside Home Assistant now comes back, and is local afterwards, when it holds plain data - so `names = obj.find_names(...)` can be followed by local code using `names`. See *Mixing Both Sides* in the live mode docs
- A statement using `sql` or `hass_api` together with `hass` or `obj` is refused with an explanation, rather than failing inside Home Assistant
- `ha-repl --json exec` reports a plain-data value from inside Home Assistant as data, not as its printed form

# 0.8.0
## Live Server
- No longer uses `rich`, so installing no longer upgrades the much older `rich` bundled with Home Assistant 2026.10 - which could fail setup with `cannot import name 'SyntaxPosition' from 'rich.syntax'` until a second restart
  - Values and errors are now sent to the client as data, and rendered there
  - Needs a matching client: an older `ha-repl` still works, but shows plain values and tracebacks
## Live Shell
- Fix for a class whose body calls something (e.g. a `dataclasses.field()` default) failing with `'await' outside function`
- New gallery of examples of blending local and server side objects, the gallery also acts as a set of automated tests

# 0.7.0
## Live Shell
- The live mode is now local first, so arbitrary local imports can be made.
  - `obj` and `hass` are the only fake objects, redirecting their inputs and outputs to the real equivalents inside the live server
  - Both these objects are limited to accepting local primitive values only as arguments, and can't be combined in a single statement
## SQL
- Results object has new features:
  - It can now be sliced like a list, e.g. `[:-10]` for last 10 rows, `[:10]` for first 10
  - `project()` method which takes a list of columns and produces same table with just those columns
  - `sample()` returns a random sample of rows from the table, defaulting to 20, overridable with `count=` 
  -  `export_csv()` method, with same keyword arguments as `csv.writer`
  - `len()` can be called on result set to get size, subject to row limits
  - The results can be iterated over with a list of values per row
    `for e in sql('select * from events'):
        print(e[0],e[5])`
  - The Apache Arrow / Feather data is available as `arrow()` using the PyCapsule interface for max compatibility
  - Internally the data is more efficiently stored, as single native Arrow object
- Queries all executed under `read_only` session scope so no commits expected (this is not a security measure)
## Live Server
- Config switches now to optionally switch off `sql` and/or `hass` access


# 0.6.0
- Live Mode now has direct SQL query access
 - New `sql` global var, with `sql.tables` to show choice of tables
   - `sql('select data_id,shared_data from event_data')`
   - Tabular `show()` on results using `rich`
   - Zero-copy export to polars or pandas dataframes (optional dependencies)
 - Goes through Home Assistant's *Recorder* integration for maximum compatibility with Home Assistant and with any of the DB types used (e.g. sqlite, MySQL, PostgreSQL)
 - Uses `arrow` format for client/server communication for efficiency and compatibility. 
   - Direct integration into `polars` or `pandas` without relying on these libs
   - `nanofeather` used for lightest Arrow implementation
- `custom` mode is now `live` mode
- Version of REPL client shown at start up, and of server if in live mode
- `help()` response now uses `rich` formatting
- Fix for `rich` lazy import breaking connection

## 0.5.1
- Re lock `uv` for release, no code change

## 0.5.0
- `obj` will take a plain entity name now as well as a path
  - For example, `obj("binary_sensor.kitchen_pir")`
- `obj.find`,`obj.find_names` and `obj.find_paths` now take regular expressions
  - For example, `obj.find_names("/mqtt/binary_sensor/kitchen.*")` or `obj.find_names("/mqtt/binary_sensor/.*_leak")` or just `obj.find_names(".*_leak")`
- Renamed `--url` to `--server` on `ha-repl` for consistency with environment variable names

## 0.4.0
- `live` mode now offers switch back to `api` mode when calling `obj`
  - Use `obj.mode("api")` or `obj.mode("live")` to control session
- To minimize confusion, the [homeassistant-api](https://github.com/HomeAssistant-API/HomeAssistantAPI) integration now uses the `hass_api` variable

## 0.3.0
- Integrated [homeassistant-api](https://github.com/HomeAssistant-API/HomeAssistantAPI) client object as `api` variable for pure REST/WS API access
  - `api.get_state(entity_id="binary_sensor.kitchen_pir")`
  - `api` has its own `AsyncEntity` class which differs from the `ApiEntity` used by the core REPL
     - reason is that `ApiEntity` is designed to offer a subset of the real entity and allow easier prototyping of custom component code whereas `AsyncEntity` is the `homeassistant-api` package way of working purely with API data
- Auto await will do the `await` for you with coroutines if you forget.
  - Can be switched off completely with `--no-auto-await`
  - Can be one-off switched off by doing an `unawait` to get raw coroutine
- Replaced use of `websockets` with `niquests[ws]`

## 0.2.0
- Renamed to `Home Assistant REPL` and cli tool to `ha_repl` to make it clearer what it does and avoid confusion in package name space or terminal with other dev shells.

## 0.1.2
- Simpler `connect` method to use the API and `obj` from any Python async code
- Environment variables can be sourced from an `.env` file

## 0.1.1
- Changed `api` mode prompt to standard Python `>>>`
- Improved docs and tests
- Default Home Assistant URL is now `http://homeassistant.local:8123`

## 0.1.0

Initial working shell, useful in both `api` (API use only) and `custom` (custom server component) modes.

See [Roadmap](./help/roadmap.md) for where this might go next.