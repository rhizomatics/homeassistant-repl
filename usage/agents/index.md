# Agents

With `ha-repl`, a coding agent that can run Python against a running Home Assistant can now check its ideas instead of guessing them from source

- What a service's schema really is
- What an entity's attributes hold
- What's in the registries
- Why an automation didn't fire.

`ha-repl` gives it that through [Exec Mode](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/index.md), which covers the command, its JSON output and what runs where. This page is about setting an agent up for the two jobs it's most used for, and keeping its access under control.

Warning

Whatever an agent runs through `ha-repl exec` runs inside Home Assistant, with everything `hass` can reach, and whatever it reads goes to its model provider. Read [Privacy](https://homeassistant-repl.rhizomatics.org.uk/help/privacy/index.md) before pointing an agent at an instance with real people's data in it.

## The Skill

The `ha-repl` skill teaches an agent the command, its JSON output and the rules of exec mode, so you don't have to write them into your own instructions. For Claude Code, it comes from the Rhizomatics [plugin marketplace](https://github.com/rhizomatics/agent-plugins):

```bash
claude plugin marketplace add rhizomatics/agent-plugins
claude plugin install homeassistant-repl@rhizomatics
```

For pi, OpenCode, OpenChamber and other agents, see [Agent Skill](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/#agent-skill). The whole of this site is also available to agents as Markdown, from [`llms.txt`](https://homeassistant-repl.rhizomatics.org.uk/llms.txt).

The skill tells the agent to prefer reading to writing, to fetch only what a task needs, and never to show tokens. It's guidance, not a wall: what actually limits an agent is which instance it can reach, with which token, and for how long.

To teach it about your own component or your own way of working, [add skills of your own](#adding-your-own-skills) beside this one.

## Looking Without Running Code

To an agent's permission system, every `ha-repl exec` looks the same, whether it reads a state or opens a door. These only look, so you can allow them and still be asked about `exec`:

| Command          | What it does                                                                                                                                              | Needs the Live Server        |
| ---------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------- |
| `ha-repl find`   | Entities and actions, with [`obj.find()`](https://homeassistant-repl.rhizomatics.org.uk/usage/obj_tree/index.md)'s filters, and [events](#finding-events) | No                           |
| `ha-repl sql`    | One `SELECT` on the recorder                                                                                                                              | Yes                          |
| `ha-repl doctor` | Checks the set-up                                                                                                                                         | No, but says if it's missing |

```bash
ha-repl find --domain light --area Kitchen
ha-repl --json find 'sensor.shed_.*' --type entity --limit 20
ha-repl find light.shed --attributes
ha-repl find --type event 'timer.*'
ha-repl --json sql 'select state from state_history' --max-rows 10
```

`--attributes` adds each entity's state attributes: what it supports, such as a light's `supported_color_modes`, and details such as its brightness. Credentials that Home Assistant is known to put there are left out, such as a camera's access token, and pictures, whose addresses have a token in them.

Finding nothing isn't an error, but `find` says so if nothing at all has the domain, integration or path you gave, with the closest there is: on standard error, or in `notes` with `--json`. An area or label that doesn't exist is an error.

A failed query exits with status `1`, and with `--json` gives an `error` as `exec` does, without a traceback.

`ha-repl inspect` runs nothing in the expression it's given, but does run your [plugins](https://homeassistant-repl.rhizomatics.org.uk/configuration/plugins/index.md) first, unless given `--no-plugins`.

### Finding Events

Home Assistant accepts any name when something listens for an event, so a listener for a misspelt one never runs, with no error. It has no list of its events to check against either, so `ha-repl find --type event` uses the [Event Catalogue](https://homeassistant-repl.rhizomatics.org.uk/events/index.md), with its corrections. A copy comes with `ha-repl`, so this works without a Home Assistant to connect to:

```text
$ ha-repl find --type event 'timer.fin'
timer.finished  timer  homeassistant.components.timer.const.EVENT_TIMER_FINISHED  (0 listeners)
timer_finished  (not in the catalogue, 1 listener)
    Did you mean: 'timer.finished'?
```

- Give an event type, the name of its constant, or a regular expression for either, matched from its start. `--platform hue` gives an integration's events, and `--platform homeassistant` those of Home Assistant itself
- *Probably* is for one that the code suggests is fired, without it being certain
- With a Home Assistant to ask, each event has the number of listeners it has now. Any that are listened for but aren't in the catalogue are shown too. Those may well be right, as the catalogue doesn't cover custom integrations
- If a name is something else, such as the `event_type` of an event entity, it says so
- With `--json`, `catalogue_release` is the Home Assistant release the catalogue was made from, not the one you're connected to, `constant` where to import the name from, and `source` a link to its code

Looking isn't private

An entity's state can say who is at home, its attributes where they are, and a query where they've been. Whatever an agent reads goes to its model provider. `ha-repl find` and `ha-repl mcp` read Home Assistant's own API, so [shielded entities](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#shielding-entities) aren't hidden from them. They are from [`ha-repl mcp live`](#live-mode-server).

## MCP Server

`ha-repl mcp` gives an agent the same look-ups as tools of their own, over the [Model Context Protocol](https://modelcontextprotocol.io), so it doesn't need a shell.

For development, not for running your home

These tools are for working on integrations and finding out why something went wrong. To ask an agent about your home, or have it turn things on and off, use an MCP server made for that, such as [Home Assistant's own](https://www.home-assistant.io/integrations/mcp_server/).

It works in [API mode](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/api_mode/index.md), with nothing to install in Home Assistant, and none of its tools can change anything:

| Tool            | What it does                                                                                                                 |
| --------------- | ---------------------------------------------------------------------------------------------------------------------------- |
| `find_entities` | Entities by id, path, domain, integration, area or label, with their state, unit and area, and their attributes if asked for |
| `find_actions`  | Actions by name, path or integration, with the fields each one takes. It describes them, and can't run one                   |
| `find_events`   | The [events Home Assistant fires](#finding-events), by name, constant or integration, and how many listeners each has        |
| `doctor`        | Whether the configuration, connection and token are in order                                                                 |

It needs the `mcp` extra. The agent starts it, once you've added it with the one of these for your agent:

```bash
claude mcp add home-assistant -- uvx --from 'homeassistant-repl[mcp]' ha-repl mcp
opencode mcp add home-assistant -- uvx --from 'homeassistant-repl[mcp]' ha-repl mcp
pi mcp add home-assistant -- uvx --from 'homeassistant-repl[mcp]' ha-repl mcp
```

Which Home Assistant it uses is settled when it starts, as for any other command: `HASS_SERVER` and `HASS_TOKEN`, or your [`config.toml`](https://homeassistant-repl.rhizomatics.org.uk/configuration/client_configuration/index.md). To name one, put `--server dev` before `mcp`. The agent can't change it.

The server lasts as long as the agent's session, but lets go of its connection and token after 5 minutes with nothing to do. A `token_command` is run again for the next connection, so once access [on a lease](#keeping-access-on-a-lease) has ended, that fails. A token in the server's environment stays there until the agent stops it.

### Live Mode Server

`ha-repl mcp live` is a second server, for developing and debugging. It has the same tools and three more, and one of those, `exec`, runs any Python inside Home Assistant:

| Tool                            | What it does                                                                                                                                                   | Can change things |
| ------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------- |
| `find_entities`, `find_actions` | As above, but leaving out [hidden entities](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#shielding-entities), and disabled ones | No                |
| `find_events`                   | As above                                                                                                                                                       | No                |
| `doctor`                        | As above, and the Live Server too                                                                                                                              | No                |
| `inspect`                       | What a name in Home Assistant is: its type, signature, docstring and source, without running it                                                                | No                |
| `sql`                           | One `SELECT` on the recorder, with up to 100 rows unless asked for more                                                                                        | No                |
| `exec`                          | Any Python, as [`ha-repl exec`](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/exec_mode/index.md) runs it                                          | **Yes, anything** |

It can change anything

What `exec` runs takes effect at once, with everything `hass` can reach. Adding this server is what lets an agent do that: there's no other switch. Give it a development instance, and [make your agent ask first](#being-asked-about-exec).

It needs the [Live Server](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/index.md) in Home Assistant, and a token made by an administrator. You can have both servers at once, under different names:

```bash
claude mcp add ha-live -- uvx --from 'homeassistant-repl[mcp]' ha-repl --server dev mcp live
opencode mcp add ha-live -- uvx --from 'homeassistant-repl[mcp]' ha-repl --server dev mcp live
pi mcp add ha-live -- uvx --from 'homeassistant-repl[mcp]' ha-repl --server dev mcp live
```

pi doesn't ask

pi has no rule to set, and [doesn't ask before each tool call](https://pi.dev/docs/latest/security), so `exec` runs straight away. See [below](#being-asked-about-exec) before adding this server to it.

- **Variables last from one `exec` to the next**, in a session of this server's own, so two agents don't overwrite each other's. It's reset when the agent stops the server. To use a session you've named, and keep it afterwards, put `-s NAME` before `mcp`.
- **Cancelling a call stops its code in Home Assistant**, and so does taking longer than its `timeout`, 30 seconds unless the agent asks for more, up to 10 minutes. Code there that never waits for anything, such as a loop that doesn't end, holds up all of Home Assistant, and is out of reach of cancelling, but is stopped by its `timeout`.
- **Its answers are cut** to 20,000 characters for each of `stdout`, `value` and the error's text, unless the agent asks for more.
- **Your [plugins](https://homeassistant-repl.rhizomatics.org.uk/configuration/plugins/index.md) run before the first `exec`**, unless you put `--no-plugins` before `mcp`. The other tools never run them.

### Being Asked About `exec`

The tools tell the agent which of them only look, but what's asked about is up to your agent's own settings, and may be nothing. So set a rule for `exec`, by the name you gave the server.

OpenCode [allows any tool that no rule mentions](https://opencode.ai/docs/permissions). In `opencode.jsonc`:

```text
{
  "permissions": [{ "action": "ha-live_exec", "resource": "*", "effect": "ask" }]
}
```

At its prompt, choose **Allow once**. **Allow always** is saved for the project, and `exec` then runs there without asking, whatever this rule says, until you remove the saved approval.

In Claude Code, whether you're asked depends on the [permission mode](https://code.claude.com/docs/en/permission-modes), and an `ask` rule asks in all of those that can. In `settings.json`:

```json
{
  "permissions": { "ask": ["mcp__ha-live__exec"] }
}
```

pi needs an [extension](https://pi.dev/docs/latest/extensions) to ask. One that handles its `tool_call` event can stop a call until you've confirmed it, going by the hints that each tool comes with: `exec` is marked as destructive, and the others as read-only. Without one, give pi only `ha-repl mcp`, or a Home Assistant you don't mind it changing.

Try it once with something harmless, such as `1 + 1`, before relying on it. If you say no, nothing is sent to Home Assistant. It isn't a security boundary: an agent that also has a shell, and can read the token, can run `ha-repl exec` there.

## Developing a Marketplace Integration

You're working on a custom component for the [Home Assistant Marketplace](https://www.home-assistant.io/integrations/marketplace/), and the agent is writing code with you. With `ha-repl` it can try an expression on a live instance before putting it in the code, see how the component actually behaved with real configuration, and reproduce an issue someone has reported.

Give it a development instance, never the one running your house. The quickest is a [scratch Home Assistant](https://homeassistant-repl.rhizomatics.org.uk/usage/scratch/index.md): `ha-repl scratch start --component custom_components/mycomponent` starts one on your machine, with your component and demo devices in it, and the skill has an agent start its own. A devcontainer, or a preview environment that starts Home Assistant with your component and `ha_repl_server` already installed, means the agent can call services and change things without anything real at stake.

A repository can carry everything the agent needs, so anyone who clones it, and their agent, gets the same set-up:

- **`homeassistant-repl` as a development dependency**, so `uv run ha-repl` works after `uv sync`.

- **A `.ha-repl/config.toml`** that makes the development instance the default, so the agent connects there without being told, and not to whatever your own config's default is. See [Layering a Repo Over Home](https://homeassistant-repl.rhizomatics.org.uk/configuration/client_configuration/#layering-a-repo-over-home).

  ```toml
  default = "preview"

  [servers.preview]
  url = "http://localhost:9123"
  token_command = "cat preview/homeassistant/.preview_token"
  ```

- **A [plugin](https://homeassistant-repl.rhizomatics.org.uk/configuration/plugins/index.md)** in `.ha-repl/plugins/` that puts your component's own objects at the prompt - its coordinator, its runtime data, its registries - as ordinary variables, so neither you nor the agent has to dig them out of `hass` each time.

- **A paragraph in the project's instructions** for agents (`CLAUDE.md`, `AGENTS.md` or similar) saying when to use it, against which instance, and what the plugin provides:

  ```markdown
  ### Checking against a running Home Assistant

  Check how the component really behaves on a running instance rather than guessing
  from source, with `ha-repl` (the `ha-repl` skill, from the `homeassistant-repl`
  plugin in the rhizomatics/agent-plugins marketplace). Use the preview environment
  (`mise run preview-start`). The repo's `.ha-repl` plugin puts `coordinator` and
  `devices` at the prompt once the user has run `ha-repl trust`. Use any other
  instance only when the user asks, and read-only unless told otherwise.
  ```

- **[Skills of its own](#adding-your-own-skills)**, for jobs that take more explaining than a paragraph.

`ha-repl` ignores a repository's `.ha-repl` directory until you approve it with `ha-repl trust`, since its plugins run code and its config chooses the server - see [Trusting a Repo Directory](https://homeassistant-repl.rhizomatics.org.uk/configuration/client_configuration/#trusting-a-repo-directory). The skill tells the agent not to run `ha-repl trust` itself.

### Checking What Your Integration Does

Say yours has an action, `mycomponent.evening`, that sets some lights. Whether it works is more than whether a light came on: it's what your code asked for, and what the light made of it. An agent can run the action on the development instance, and see both:

```python
async def try_it(hass):
    from homeassistant.core import callback

    calls = []

    @callback
    def note(event):
        calls.append(event.data)

    stop = hass.bus.async_listen("call_service", note)
    try:
        await hass.services.async_call("mycomponent", "evening", {}, blocking=True)
    finally:
        stop()
    light = hass.states.get("light.office")
    return {
        "calls": [(c["domain"], c["service"], c["service_data"]) for c in calls],
        "state": light.state,
        "brightness": light.attributes.get("brightness"),
        "supports": [str(mode) for mode in light.attributes.get("supported_color_modes", [])],
    }


await try_it(hass)
```

`calls` has every action run in the meantime, starting with your own, so a light that ignored a colour can be told from code that never sent one. Once it's right, have the agent turn what it found into a test in your integration's own suite.

### Supernotify as an Example

[Supernotify](https://supernotify.rhizomatics.org.uk) is set up this way, and its [Developer Shell](https://supernotify.rhizomatics.org.uk/latest/developer/ha_repl/) page describes it from the component developer's side:

- [`.ha-repl/plugins/10-supernotify-internals.py`](https://github.com/rhizomatics/supernotify/blob/main/.ha-repl/plugins/10-supernotify-internals.py) puts the engine, deliveries, scenarios, people and the archive at the prompt, with a guard so the parts that need `hass` are only run in live and exec modes.
- Its preview environment starts Home Assistant with Supernotify and `ha_repl_server` installed, and seeded with configuration to try things against.
- Its [`AGENTS.md`](https://github.com/rhizomatics/supernotify/blob/main/AGENTS.md) points the agent at the preview environment and the plugin's variables.

So an agent asked why a notification went to the wrong place can look at `engine.last_notification` and each delivery's `last_skip_reason` on the preview instance, rather than reading the delivery code and guessing.

## Adding Your Own Skills

The `ha-repl` skill covers the command. What to use it for is yours to add, as skills of your own: how to diagnose your component, reproduce a reported issue, check a release on a real instance, or look for unavailable entities at home. They work alongside the `ha-repl` skill, so needn't repeat it, and there can be as many as you have jobs for.

Each kind of help has its place:

|                                                                                                      | What it is                                                 | Use it for                                                      |
| ---------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- | --------------------------------------------------------------- |
| **[`ha-repl` plugin](https://homeassistant-repl.rhizomatics.org.uk/configuration/plugins/index.md)** | Python, run by `ha-repl` when a session starts             | Names to have ready: your component's objects, helper functions |
| **Skill**                                                                                            | Instructions, read by the agent when a task calls for them | How to do a particular job, and what the answers mean           |
| **`AGENTS.md` or `CLAUDE.md`**                                                                       | Instructions, read by the agent every time                 | Rules that always apply, such as which instance to use          |

A skill is a directory with a `SKILL.md` in it, in the [Agent Skills](https://agentskills.io) format. This one is for a component's developers:

````markdown
---
name: mycomponent-diagnose
description: Find out why mycomponent isn't working on a running Home Assistant. Use when
  its entities are unavailable, its setup fails, or someone reports that it doesn't update.
---

# Diagnose mycomponent

Use the `ha-repl` skill for how to run the snippets. Only read: propose any change, don't make it.

1. Is it set up? Anything but `LOADED` is the place to start, and `reason` often says why:

   ```bash
   ha-repl --json exec -t 30 - <<'PY'
   {e.title: {"state": str(e.state), "reason": e.reason} for e in hass.config_entries.async_entries("mycomponent")}
   PY
````

2. What is unavailable? `ha-repl --json find --platform mycomponent --limit 500`
1. If all of a device's entities are unavailable, the device is offline. If only some are, suspect our parsing.

````

The `description` is what the agent goes by in deciding whether to read the rest, so say when to use it, in the words someone would ask with. The third step is the sort of thing worth writing down: what you know, and the agent can't find in the source.

Where to put it depends on who it's for:

| For | Claude Code | OpenCode | pi |
| --- | --- | --- | --- |
| Everyone working on a repo | `.claude/skills/` | `.agents/skills/` or `.claude/skills/` | `.agents/skills/` |
| You, in every project | `~/.claude/skills/` | `~/.agents/skills/` or `~/.claude/skills/` | `~/.agents/skills/` |

To keep one copy for all of them, put it in `.agents/skills/`, and link to it from `.claude/skills/`:

```bash
mkdir -p .claude/skills
ln -s ../../.agents/skills/mycomponent-diagnose .claude/skills/mycomponent-diagnose
````

- **Keep private things in your own.** A skill for your house, with its entities and routines, belongs in your home directory, not a public repo. No tokens in either.
- **A repo's skills aren't covered by `ha-repl trust`**, which is only for `.ha-repl/`. They're instructions your agent may follow, so read the ones in a repo you've cloned.
- **If a skill relies on names from a plugin**, say so in it, and what to do without them: they're not there until you've run `ha-repl trust`, nor with `--no-plugins`.

### Sharing Skills

A skill committed to a repo reaches the people who work on it. For anyone else, such as your component's users, or if you have several repos, publish it:

- **For any agent**, the folder in a public repo is enough, with the [skills](https://github.com/vercel-labs/skills) installer: `npx skills add https://github.com/OWNER/REPO/tree/main/plugin/skills/NAME`
- **For Claude Code**, as a plugin, listed in a [marketplace](https://code.claude.com/docs/en/plugins/create-marketplace), which is a repo with a `.claude-plugin/marketplace.json`

[rhizomatics/agent-plugins](https://github.com/rhizomatics/agent-plugins) is a marketplace to copy from. Its `marketplace.json` holds only the list. Each skill stays in its own tool's repo, so it changes along with the code it describes, as `ha-repl`'s does:

```text
plugin/
  .claude-plugin/plugin.json     # name, description, licence
  skills/ha-repl/SKILL.md
```

The marketplace's entry points to that folder:

```json
{
  "name": "homeassistant-repl",
  "source": {
    "source": "git-subdir",
    "url": "https://github.com/rhizomatics/homeassistant-repl.git",
    "path": "plugin"
  },
  "description": "Teaches an agent to run Python against a running Home Assistant with ha-repl"
}
```

OpenChamber's catalog and OpenCode need the files themselves, not a pointer, so the marketplace also has a [workflow](https://github.com/rhizomatics/agent-plugins/blob/main/.github/workflows/sync-skills.yml) that copies each skill into its `skills/` folder every day, with the [`index.json`](https://opencode.ai/docs/skills#catalogs) that OpenCode reads.

Check both with `claude plugin validate`, on the marketplace's repo and on the `plugin` folder.

## Debugging Your Own Home Assistant

Here the instance is the real one: something at home isn't working - an automation didn't fire, an integration keeps going unavailable, the database has grown - and you want an agent to help find out why. With `ha-repl` it can read states and their history through [`sql`](https://homeassistant-repl.rhizomatics.org.uk/usage/sql/index.md), the entity and device registries, config entries and their state, and anything else `hass` holds, then explain what it found.

The stakes are different from a development instance, so:

- **Ask for reading, not fixing.** Say so in the prompt, and have it propose any change for you to make. A service call or a change to a `hass` object takes effect at once.
- **Open access for the piece of work, not for good.** The server component's switches for `hass` and `sql` each take a time limit - see [Limiting What Is Exposed](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#limiting-what-is-exposed).
- **Shield entities an agent should leave alone.** The server component can hide them, or make them read-only - see [Shielding Entities](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#shielding-entities). It stops mistakes, not an agent set on getting round it, and doesn't cover API mode.
- **Give `ha-repl` its own Home Assistant user and token**, so it can be revoked without disturbing anything else.
- **Keep the token where the agent can't read it.** A `.env` file, or a `token` in `config.toml`, is readable by the agent too, and it can be copied into a prompt or a log. A lease, below, keeps it out of the agent's reach altogether.

Tip

To really supercharge debugging, use a log aggregation service, and feed all the Home Assistant, Frigate, docker, firewall etc logs in there, then give the agent query access to that as well. See [Remote Logger](https://remote-logger.rhizomatics.org.uk) for how to get high quality event logging at any level down to DEBUG out of Home Assistant, and guidance on setting up home log aggregation, with a [Frigate example](https://remote-logger.rhizomatics.org.uk/usage/frigate/).

## Keeping Access on a Lease

This is how the `ha-repl` maintainer gives agents access to a production Home Assistant, with [fnox](https://fnox.jdx.dev) and [mise](https://mise.jdx.dev). [Secrets with fnox](https://homeassistant-repl.rhizomatics.org.uk/configuration/fnox/index.md) covers the basics, and this builds on its [Agents and Other Unattended Use](https://homeassistant-repl.rhizomatics.org.uk/configuration/fnox/#agents-and-other-unattended-use).

The idea:

- The token is kept in fnox, encrypted with an age key that is itself protected by a passphrase.
- Only a person at a terminal can open a **lease**, by typing the passphrase. An agent has no terminal, so it can't open one, and never sees the passphrase.
- While the lease is open, the agent runs `ha-repl` through a mise task, which hands the token to that one command and hides it in the output. The token never appears in the agent's environment, its config or its context.
- The lease ends by itself: 30 minutes after the token was last read, or an hour after the passphrase was typed, whichever is first. Or at once with `mise run lease-end`.

Development instances need none of this: their tokens can be in a profile with an unprotected key, or fetched with `token_command`, and the same `mise run ha-repl` runs straight through to them.

### fnox

Secrets are grouped into profiles, one per service, named `prod-<service>` for the ones that need a lease. `ha-repl`'s token gets a profile of its own, so a command run with it sees nothing else.

```toml
# ~/.config/fnox/config.toml
[audit]
enabled = true            # `fnox audit` lists which secrets were read, never their values

[providers.prod]
type = "age"
recipients = ["age1..."]
key_file = "~/.config/fnox/prod-key.age"   # the age identity, encrypted with a passphrase
# A value read once is cached until 30 minutes after its last read, or 1 hour
# after the passphrase was typed, whichever comes first (fnox 1.50.0 or later)
cache_ttl = "30m"
max_cache_ttl = "1h"

[daemon]
enabled = true
idle_timeout = "30m"

[profiles.prod-ha-repl.secrets]
HA_REPL_TOKEN = { provider = "prod", value = "..." }   # set with: fnox -P prod-ha-repl set HA_REPL_TOKEN
```

The identity is encrypted with `age -p`, which asks for the passphrase. fnox's daemon holds the decrypted values for the lease, which is what lets a later command without a terminal reach them.

### ha-repl

The production server reads its token from the environment, so on its own `ha-repl` can't connect to it at all: it stops with `environment variable HA_REPL_TOKEN is not set`.

```toml
# ~/.config/ha-repl/config.toml
default = "prod"

[servers.prod]
url = "https://homeassistant.example.org"
token_env = "HA_REPL_TOKEN"

[servers.dev]
url = "http://localhost:8123"
token_command = "fnox -c /home/me/.config/fnox/config.toml -P dev-hass --non-interactive get HASS_TOKEN"
```

To keep the production address out of a dotfiles repository as well, see [Keeping the URL Out of Dotfiles](https://homeassistant-repl.rhizomatics.org.uk/configuration/fnox/#keeping-the-url-out-of-dotfiles).

### mise Tasks

Four tasks in the global mise config do the work. Two environment variables keep them all to the same fnox config, whichever directory they run in, and record which profiles the open lease covers:

```toml
# ~/.config/mise/config.toml
[env]
FNOX_SECRETS = "{{ env.HOME }}/.config/fnox/config.toml"
FNOX_LEASE_FILE = "{{ env.HOME }}/.local/state/fnox/lease-profiles"
```

| Task                                       | Run by             | Does                                                                                                                                                 |
| ------------------------------------------ | ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| `mise run lease-start ha-repl`             | You, at a terminal | Asks for the passphrase, checks every secret decrypted, and records the lease. Several services can share one lease: `lease-start ha-repl hass`      |
| `mise run lease-end`                       | Either             | Stops fnox's daemons, dropping the cached values, and removes the record                                                                             |
| `mise run lease-status`                    | Either             | Which profiles are leased, which daemons are running, and the names of the secrets read most recently                                                |
| `mise run ha-repl ...`                     | The agent          | `ha-repl` with all its arguments. For the production server it goes through `prod-run`, and stops with the command to give you when there's no lease |
| `mise run prod-run <service> -- <command>` | The agent          | Any other command with one leased service's secrets, output redacted                                                                                 |

The things fnox needs to be told, which the tasks take care of:

- A daemon serves exactly the set of profiles and the global flags that unlocked it, so `prod-run` reads with the lease's whole profile set, as recorded by `lease-start`, and narrows that to one service's secrets with `exec --only`.
- `--non-interactive` makes a read fail at once, rather than wait for a passphrase nobody is there to type, once the lease has ended.
- `--redact` replaces the secrets' values wherever they appear in the command's output.
- fnox exits `0` even when a secret didn't decrypt, so `lease-start` checks that every one arrived, and `prod-run` that its first one did - by name, never printing a value.

`lease-start`, `lease-end` and `lease-status`

```toml
[tasks.lease-start]
description = "Open a lease on production secrets (asks for the passphrase: run it yourself, not an agent)"
usage = 'arg "<service>" var=#true help="one or more prod services, e.g. ha-repl"'
run = '''
#!/usr/bin/env bash
set -euo pipefail
if [ ! -t 0 ]; then echo "lease-start needs a terminal: the maintainer runs it and types the passphrase" >&2; exit 1; fi
eval "set -- $usage_service"
profiles=$(for s in "$@"; do printf 'prod-%s,' "$s"; done); profiles=${profiles%,}
mise run -q lease-end >/dev/null 2>&1 || true
keys=$(for s in "$@"; do fnox -c "$FNOX_SECRETS" -P "prod-$s" --no-defaults --no-color list | awk 'NR>1 && $1 ~ /^[A-Za-z_]/ {print $1}'; done)
[ -n "$keys" ] || { echo "No secrets defined for $profiles" >&2; exit 1; }
# fnox exits 0 even when the identity fails to decrypt, so check every secret arrived (names only)
# shellcheck disable=SC2086  # one word per key
if ! fnox -c "$FNOX_SECRETS" -P "$profiles" exec -- \
    bash -c 'for k; do [ -n "${!k:-}" ] || { echo "not decrypted: $k" >&2; exit 97; }; done' bash $keys; then
  mise run -q lease-end >/dev/null 2>&1 || true
  echo "Lease NOT opened for $profiles: secrets did not decrypt (wrong or no passphrase?)" >&2
  exit 1
fi
mkdir -p "$(dirname "$FNOX_LEASE_FILE")"; ( umask 077; echo "$profiles" > "$FNOX_LEASE_FILE" )
echo "Lease open for: $profiles. Ends after the idle timeout, or with: mise run lease-end"
'''

[tasks.lease-end]
description = "End every open lease: stop all fnox daemons and drop their cached secrets"
run = '''
#!/usr/bin/env bash
set -uo pipefail
# Each daemon is stopped by the binary that started it, with its own flags: after an upgrade
# that changes fnox's daemon protocol, a new client can't reach an older daemon.
# `daemon stop` exits 0 even when it reached nothing, so check the process is gone.
n=0
while read -r pid cmd; do
  bin=${cmd%% *}; args=${cmd#* }; args=${args% daemon serve}
  # shellcheck disable=SC2086  # the daemon's own flags, as it was started
  "$bin" -c "$FNOX_SECRETS" $args daemon stop >/dev/null 2>&1
  for _ in 1 2 3 4 5; do kill -0 "$pid" 2>/dev/null || break; sleep 0.2; done
  kill -0 "$pid" 2>/dev/null && kill "$pid" 2>/dev/null && sleep 0.5
  kill -0 "$pid" 2>/dev/null || n=$((n+1))
done < <(ps -U "$(id -u)" -o pid=,command= | grep -E '^ *[0-9]+ [^ ]*fnox .*daemon serve$')
rm -f "$FNOX_LEASE_FILE"
left=$(ps -U "$(id -u)" -o command= | grep -cE '^[^ ]*fnox .*daemon serve$')
echo "Stopped $n fnox daemon(s); $left left running"
[ "$left" -eq 0 ]
'''

[tasks.lease-status]
description = "Is a lease open, which fnox daemons are running, and recent secret reads (names only)"
run = '''
#!/usr/bin/env bash
if [ -f "$FNOX_LEASE_FILE" ]; then echo "Lease profiles: $(cat "$FNOX_LEASE_FILE")"; else echo "No lease recorded"; fi
echo "fnox daemons:"; ps -U "$(id -u)" -o pid=,command= | grep -E 'fnox .*daemon serve$' | sed -E 's#[^ ]*/fnox ##; s# daemon serve$##; s#^#  #' || echo "  none"
echo "Recent reads:"; fnox -c "$FNOX_SECRETS" audit 2>/dev/null | tail -8
'''
```

`prod-run` and `ha-repl`

```toml
[tasks.prod-run]
description = "Run a command with one prod service's secrets, from an open lease; output redacted"
usage = '''
arg "<service>" help="prod service, e.g. ha-repl"
arg "<command>" var=#true help="command and arguments, after --"
'''
run = '''
#!/usr/bin/env bash
set -euo pipefail
svc=$usage_service; eval "set -- $usage_command"
ask="the maintainer runs: mise run lease-start $svc"
[ -f "$FNOX_LEASE_FILE" ] || { echo "No lease open for $svc ($ask)" >&2; exit 1; }
profiles=$(cat "$FNOX_LEASE_FILE")
case ",$profiles," in *",prod-$svc,"*) ;; *) echo "The open lease ($profiles) doesn't cover prod-$svc ($ask)" >&2; exit 1 ;; esac
keys=$(fnox -c "$FNOX_SECRETS" -P "prod-$svc" --no-defaults --no-color list | awk 'NR>1 && $1 ~ /^[A-Za-z_]/ {print $1}')
[ -n "$keys" ] || { echo "prod-$svc has no secrets" >&2; exit 1; }
only=(); for k in $keys; do only+=(--only "$k"); done
first=${keys%%$'\n'*}
fnox -c "$FNOX_SECRETS" -P "$profiles" --non-interactive exec --redact "${only[@]}" -- \
  bash -c '[ -n "${!1:-}" ] || { echo "Lease for $2 has ended or is not serving: $3" >&2; exit 97; }; shift 3; exec "$@"' \
  bash "$first" "prod-$svc" "$ask" "$@"
'''

[tasks.ha-repl]
description = "ha-repl with all its args; the prod server goes through a lease"
run = '''
#!/usr/bin/env bash
set -euo pipefail
ha=(uvx --from homeassistant-repl ha-repl)
# Which server ha-repl will pick: --server, else HASS_SERVER, else config.toml's default.
# (no hash-length expansions in here: mise's template engine reads brace-hash as a comment)
server=${HASS_SERVER:-}; local_only=; prev=
for a in "$@"; do
  [ "$prev" = --server ] && server=$a
  case $a in
    --server=*) server=${a#--server=} ;;
    -h|--help|servers|trust) local_only=1 ;;
  esac
  prev=$a
done
if [ -z "$server" ]; then
  server=$(awk -F'"' '/^default[[:space:]]*=/ {print $2; exit}' "$HOME/.config/ha-repl/config.toml" 2>/dev/null || true)
fi
if [ "$server" != prod ] || [ -n "$local_only" ]; then exec "${ha[@]}" "$@"; fi

# prod: needs a lease covering prod-ha-repl. Open one, keeping any services already
# leased, if at a terminal; otherwise ask the maintainer.
profiles=$(cat "$FNOX_LEASE_FILE" 2>/dev/null || true)
case ",$profiles," in
  *",prod-ha-repl,"*) ;;
  *)
    services=$(tr ',' '\n' <<<"$profiles" | sed -n 's/^prod-//p' | tr '\n' ' ')
    if [ ! -t 0 ]; then
      echo "ha-repl on prod needs a lease: the maintainer runs: mise run lease-start ${services}ha-repl" >&2; exit 1
    fi
    echo "ha-repl on prod needs a lease; opening one for: ${services}ha-repl" >&2
    # shellcheck disable=SC2086  # one word per service
    mise run lease-start $services ha-repl
    ;;
esac
exec mise run prod-run ha-repl -- "${ha[@]}" "$@"
'''
```

Tip

For Home Assistant developers, managing these environments, `mise` tooling and agents can be much easier with a product management tool like [HQ](https://hq.rhizomatics.org.uk), which gathers stats, sets policies, and uses a team of agents with different personae to manage one or more open source products.

### Telling the Agent

The agent needs to know the rules as well as the commands. In its global instructions, such as `~/.claude/CLAUDE.md`:

```markdown
## Production Home Assistant

Production is reached only when I ask in this session, through a lease I open. Secrets never
appear in your environment.

- `mise run -q lease-status` shows what lease is open. Check it before saying a lease isn't
  reaching you.
- `mise run -q ha-repl --json exec ...` runs ha-repl, through the lease for the prod server.
- `mise run -q prod-run <service> -- <command>` runs any other command with that service's
  secrets, output redacted.
- With no lease, ask me to run `mise run lease-start <service>`. Never open one, read secrets
  with `fnox`, or ask for the passphrase.
- Never write the server's address into docs, issues, commits or memories: name the fnox key
  instead.
- Read only, unless I ask for a change.
```

A session then goes like this: the agent tries `mise run ha-repl exec ...`, is told there's no lease, and asks you. You run `mise run lease-start ha-repl` in a terminal and type the passphrase. The agent carries on for as long as it's working, and half an hour after it stops, the lease has ended without anyone having to remember.
