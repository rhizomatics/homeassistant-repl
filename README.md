# Home Assistant REPL

[![Rhizomatics Open Source](https://img.shields.io/badge/rhizomatics%20open%20source-lightseagreen)](https://github.com/rhizomatics) [![managed by hq](https://raw.githubusercontent.com/rhizomatics/hq/main/assets/badge-managed-by-hq.svg)](https://hq.rhizomatics.org.uk/) [![Home Assistant Marketplace][marketplacebadge]][marketplace] [![Quality scale: Platinum (self-assessed)](https://img.shields.io/badge/quality%20scale-platinum%20(self--assessed)-e5e4e2)](https://github.com/rhizomatics/homeassistant-repl/blob/main/custom_components/ha_repl_server/quality_scale.yaml)
<!-- ha-marketplace:exclude-start -->
![GitHub Workflow Status](https://img.shields.io/github/actions/workflow/status/rhizomatics/homeassistant-repl/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/homeassistant-repl)](https://pypi.org/project/homeassistant-repl/)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/homeassistant-repl)](https://www.python.org/downloads/)
<!-- ha-marketplace:exclude-end -->
[![Docs](https://img.shields.io/badge/docs-latest-blue)](https://homeassistant-repl.rhizomatics.org.uk)
<!-- ha-marketplace:exclude-start -->
![GitHub](https://img.shields.io/github/license/rhizomatics/homeassistant-repl)
![GitHub last commit](https://img.shields.io/github/last-commit/rhizomatics/homeassistant-repl)
<!-- ha-marketplace:exclude-end -->

<img src="https://homeassistant-repl.rhizomatics.org.uk/assets/icon.png" width="128" height="128" align="left" alt="A slice of cherry pie, drawn like a 1990s Visual Basic icon">

A REPL shell designed for Home Assistant custom component developers, tinkerers and native Python speakers. Makes it easy as pie!

It is an opinionated REPL ([Read-Eval-Print-Loop](https://en.wikipedia.org/wiki/Read–eval–print_loop)) shell, with an optional Live Server on Home Assistant Marketplace, makes it easier to:

- Explore APIs in context of a live working instance
- Trial snippets of code
- Debug code (but see note below)
- Hotfix issues that don't have built in support to do so from existing components.

<!-- termynal -->
```bash
$ uvx --from homeassistant-repl ha-repl --token=<insert token here>
Home Assistant REPL (API client mode) connected to ws://homeassistant.local:8123/api/websocket. `obj` only, read-only - no `hass`. Ctrl-D to exit.
>>> obj["/mqtt/binary_sensor/kitchen_terrace_window_tilt"].state
'off'
>>> [o.name for o in obj["/rflink/binary_sensor"].values() if o.state=='unavailable']
['Shed Intruder Alarm', 'Panic Keyfob']
>>> {(o.entity_id, o.state) for o in obj.find(domain="binary_sensor",platform="mqtt")}
{
    ('binary_sensor.terrace_pir_occupancy', 'unavailable'),
    ('binary_sensor.scullery_smoke_alarm_battery_low', 'off'),
    ('binary_sensor.kitchen_terrace_window_tweaked', 'off'),
    ('binary_sensor.scullery_water_detector_water_leak', 'dry'),
    ('binary_sensor.boiler_co_detector_battery_low', 'off'),
    ('binary_sensor.pantry_sensor_occupancy', 'off')
}
>>>
>>> { e.original_device_class for e in ent_reg.entities.values() if e.platform=='home_connect'}
{None, 'door', 'duration', 'connectivity', 'timestamp', 'temperature', 'light', 'enum'}
```

!!! tip inline end "Event Catalogue"
    There's no good single source of Events in Home Assistant, so Home Assistant REPL provides one, every week
    analyzing the code base for core platform and all the integrations that ship with Home Assistant. The resulting
    [Event Catalogue](https://homeassistant-repl.rhizomatics.org.uk/events/) has a sortable table of events, shows ones
    being added or removed in the next release, and an RSS feed to keep up to date. Its companion, the
    [Domain Catalogue](https://homeassistant-repl.rhizomatics.org.uk/domains/), does the same for integrations' domains.

If you're not already comfortable using Python tools to manipulate data on the fly, or better REPL shells in other languages, this is a great way to learn, and faster at the keyboard than clicking around Jupyter notebooks.

This is primarily for developers of custom components, and their LLM agents, though may be of interest for other folk tinkering with Home Assistant. It is a potentially sharp tool, so NOT appropriate for general Home Assistant users.

Get started with a single line at [Quick Start](https://homeassistant-repl.rhizomatics.org.uk/quick_start/)

## Try It

Start a throwaway Home Assistant on your own machine, with demo devices and your integration in it, and explore it from the inside. It needs only [uv](https://docs.astral.sh/uv/), and deletes itself after 4 hours:

```bash
uv tool install homeassistant-repl
ha-repl scratch start --component custom_components/mything
ha-repl live
```

Leave out `--component` to explore Home Assistant itself. See [Scratch Home Assistant](https://homeassistant-repl.rhizomatics.org.uk/usage/scratch/).

## Features

### API Mode (No Server Required)

- Usable from command line, inside `ipython` shell, Marimo notebooks, Home Assistant Debug Console or plain `python -m asyncio`
- Full featured Python shell
    - Dedicated shell that can be run without installation with `uv`
    - Multi-line editing
      - Whole statement or block per history entry - Up brings back the complete `for` loop, to edit any line of it
    - Integrated with `rich` and `pygments` for pretty object printouts and stack traces
    - Reuses session and history features from `prompt-toolkit`
    - Auto-awaits coroutines for easy shell use (can be switched off or overridden)
- Easy access to Home Assistant
  - Access to all entities via an [Object Tree](https://homeassistant-repl.rhizomatics.org.uk/usage/obj_tree/) dictionary like interface
 - Tab completion for objects, function signatures, entity IDs and Object Tree paths.
 - IPython style `thing?` help, and `thing??` for a link to its source on GitHub at the version running
- Integrated with [homeassistant-api](https://pypi.org/project/HomeAssistant-API/) as `hass_api` object
- Extensible
  - Save time with commonly used routines by adding your own [plugins](https://homeassistant-repl.rhizomatics.org.uk/configuration/plugins/) 
  - Package up a plugin with your component to help other developers
  - Add [skills of your own](https://homeassistant-repl.rhizomatics.org.uk/usage/agents/#adding-your-own-skills) for coding agents

API Mode with standard Home Assistant REST and WebSocket APIs, find out more at [`api` mode](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/api_mode/).


## Advanced Modes

[`live`](https://homeassistant-replrhizomaticsorguk/usage/modes/live_mode/) and [`exec`](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/) modes require a Live Server to be [installed](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/) on the target Home Assistant server as a Marketplace component (or use the supplied scripts to install on a local devcontainer). 

`live` mode is for interactive human use, and `exec` mode geared for agents or shell scripts. Both modes have:

- Direct access to the core Home Assistant Python API via `hass` variable
  - Code executes as if it were running on server, including type-ahead on objects inside server memory
- Read/write access to entities, devices, config entries and other Home Assistant Python objects
- An `sql` variable with direct access to Home Assistant's internal database, where state lives
  - Browse tables and schemas, send SQL queries, extract dataframes, use the simplified virtual views
- A frisson of danger

The live server also has entities, switches and a pre-built dashboard to make it easier to monitor and control, and all remote access is controlled by standard Home Assistant tokens.

## Installing the Live Server

Requires Home Assistant 2026.8 or later, and since admin users can run any Python inside Home Assistant, only install it where
every admin account is fully trusted.

1. In the Marketplace (HACS on older Home Assistant), search for *Home Assistant REPL* and choose **Download**. It's in the default repository, so need to register a custom repo first.
2. Restart Home Assistant
3. Go to **Settings > Devices & services > Add integration**, choose **Home Assistant REPL Live Server**, and confirm
   that you understand what it allows. There is nothing else to fill in

Its options, under **Configure** on the integration's page:

| Option | What it does |
| --- | --- |
| Expose `hass` | Gives live sessions `hass`, `ent_reg` and `dev_reg`. Off, they get only the read-only `obj` tree |
| Expose `sql` | Lets the shell's `sql` run read-only `SELECT` queries on the recorder's database |
| Switch off after (minutes) | A time limit for either of the above, after which it switches itself off again. Empty for no limit |
| Log commands at | The log level each command is written at, with the user who sent it: `info` unless changed |
| Limits | How many completions one answer can hold, and how long finding them may take: 500 and 500 ms unless changed |

The integration's device also has a **Stop running code** button, **Expose hass** and **Expose sql** switches (only
an admin can switch one on), and sensors counting clients, commands and data. Admins can see who is connected on the
dashboard it adds to **Community dashboards**. See [Server Installation](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/)
for the details, and for removing it.

## Future Developments

See the [Roadmap](https://homeassistant-repl.rhizomatics.org.uk/help/roadmap/) for where this might go, and your feedback welcome.

!!! note
    It is not intended to ever be a replacement for a Python debugger, although it may complement one. It also does not intend to replicate [PyScript](https://pyscript.net), instead focusing on standard python (PyScript uses MicroPython) even at expense of general usability or home assistance access, and not a general automation script execution service. For most non-developer cases, [homeassistant-cli](https://pypi.org/project/homeassistant-cli/) is a better choice, with pre-packaged access to devices, entities, services etc, or for occasional use the built-in [Debug Console](https://www.home-assistant.io/integrations/debug_console).

## Home Assistant's Debug Console

Home Assistant 2026.11 added its own browser-based Python console, the [Debug console](https://www.home-assistant.io/integrations/debug_console/). See [Debug Console](https://homeassistant-repl.rhizomatics.org.uk/usage/debug_console/) for how it compares, and which suits what, and how to use REPL features from inside Debug Console.

## Agent Support

For coding agents, there is [Exec Mode](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/) and a [marketplace skill](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/#agent-skill).

To install the skill in Claude Code (2.1.275 or later) as a plugin:

```bash
/plugin install homeassistant-repl --marketplace rhizomatics/agent-plugins
```

In [pi](https://pi.dev):

```bash
pi install git:github.com/rhizomatics/homeassistant-repl
```

In [OpenChamber](https://openchamber.dev), add `rhizomatics/agent-plugins` as a source in Settings → Skills → Catalog.

For other agents, `npx skills add https://github.com/rhizomatics/homeassistant-repl/tree/main/plugin/skills/ha-repl`; OpenCode's own configuration, older Claude Code versions and the details are in
[Agent Skill](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/#agent-skill).

**Privacy:** an agent using `ha-repl` can read anything in Home Assistant, including people's names, emails and
locations, and sends what it reads to its model provider. See [Privacy](https://homeassistant-repl.rhizomatics.org.uk/help/privacy/) before using it on the Home
Assistant that runs your home.

## Other Python REPLs

These are all current with Python v3, there are others like dreampie that didn't make it past Python 2.

### Out of the Box
- [Home Assistant Debug console](https://www.home-assistant.io/integrations/debug_console/) - browser console inside Home Assistant itself, from 2026.11 - see [comparison](https://homeassistant-repl.rhizomatics.org.uk/usage/debug_console/)
- [Python Interactive Mode](https://docs.python.org/3/tutorial/appendix.html#tut-interac) - Core python REPL, greatly enhanced in v3.13 with PyPi code, and now the default Python terminal experience.
- [VSCode Python REPL](https://code.visualstudio.com/docs/python/run#_native-repl) - Notebook style with Intellisense, bundled with the standard Microsoft VSCode Python bundle 
### Classics
- [Terminal iPython](https://ipython.org) - Progenitor of Jupyter notebooks, rich formatting, syntax help, shell integration etc
- [ptpython](https://github.com/prompt-toolkit/ptpython) - Syntax help and formatting, mouse support and more. Part of the [prompt-toolkit](https://python-prompt-toolkit.readthedocs.io/en/latest/) project, also used by Home Assistant REPL.
- [IDLE](https://docs.python.org/3/library/idle.html) - the original Python Foundation enhanced shell, colourized text, multi-window etc
### Others
- [nrepl-python](https://git.sr.ht/~ngraves/nrepl-python) - based on the Clojure `nrepl` protocol, a simpler alternative to LSP
- [bpython](https://bpython-interpreter.org) - Syntax help, auto-complete, improved history
- [xon.sh](https://xon.sh) - python-centric shell
### Other Home Assistant CLIs
- [ha-tool](https://github.com/szsolt/ha-tool) - Query tool for entities and history
- [homeassistant-cli](https://pypi.org/project/homeassistant-cli/) - Simplified API calls for command line use

[marketplace]: https://www.home-assistant.io/integrations/marketplace
[marketplacebadge]: https://img.shields.io/badge/Home%20Assistant-Marketplace-blue.svg