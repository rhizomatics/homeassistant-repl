# RFC0005 - MCP Server for Agents

| Raised | Status | Closed | Implementation |
| --- | --- | --- | --- |
| 2026-12-31 | Implemented | 2026-12-31 | 1.6.0, with `exec`'s timeout for code that never waits to follow in 1.7.0 |

`ha-repl mcp`: the client as a local [Model Context Protocol](https://modelcontextprotocol.io) server, so an agent has separate tools for looking and for running code, and its user can give each a different permission.

## Problem

An agent uses `ha-repl` today by way of a skill and a shell command, [Exec Mode](../../usage/modes/exec_mode.md). It works in any agent that has a shell, but the agent's permission system sees only a command line:

- Reading a state and unlocking a door are both `ha-repl --json exec -`, with the difference in the Python on standard input. A rule can allow both, or ask about both
- So the user either approves every lookup, and stops reading what they approve, or allows everything
- An agent with no shell, or whose shell is denied, can't use it at all
- Each call starts Python, connects and authenticates again

[Shielding](../../configuration/server_install.md#shielding-entities) and the **Expose hass** and **Expose sql** switches limit what any client can reach. They don't tell a lookup from a change.

## Proposal

`ha-repl mcp` runs an MCP server over standard input and output, started by the agent like any other local MCP server. It's part of the client: the Live Server doesn't change, and Home Assistant gets no new dependency.

### Two Servers, for the Two Modes

There are two, matching the modes `ha-repl` already has. The user picks one, or adds both under different names:

| | `ha-repl mcp` | `ha-repl mcp live` |
| --- | --- | --- |
| Mode | [API](../../usage/modes/api_mode.md), the default as it is for `ha-repl` | [Live](../../usage/modes/live_mode.md) |
| Needs | A token | The Live Server, and an administrator's token |
| Can change anything | No: none of its tools runs code or calls an action | Yes, anything Home Assistant can |
| For | Looking up what's there | Developing and debugging, by people who know what live mode is |

Choosing live mode is the decision to let an agent run Python inside Home Assistant, so `exec` comes with it and needs no further switch.

### Tools

| Tool | What it does | Built on | API | Live | Read-only |
| --- | --- | --- | --- | --- | --- |
| `doctor` | Whether what that mode needs is in order | `ha-repl doctor` | Yes | Yes | Yes |
| `find_entities` | Entities by path, name, domain, integration, area or label, with their states, and their attributes if asked for | `obj.find()` | Yes | Yes | Yes |
| `find_actions` | Actions by name, path or integration, with the fields each takes | `obj.find()` | Yes | Yes | Yes |
| `inspect` | What an expression names: type, signature, docstring and source | `ha-repl inspect` | | Yes | Yes |
| `sql` | One `SELECT` on the recorder | `sql()` | | Yes | Yes |
| `exec` | Any Python, as `ha-repl exec` runs it | `ha-repl exec` | | Yes | No |

- `find_entities` and `find_actions` are named for what they give. The object tree may come to hold more, which would get tools of their own
- `find_actions` describes actions, and can't run one
- Each tool carries MCP's `readOnlyHint` and `destructiveHint`
- Results are JSON, cut to a default length, and saying so
- `sql` and the find tools have a limit, low by default. It's lower for actions, as each comes with its fields
- The server's `instructions` hold the few rules that matter most, on personal data and shielded entities. The rest stays in the skill, so there's one text to maintain

### Asking Before `exec`

Within live mode the tools are still separate, so a user can allow the lookups and be asked about `exec`. That takes a rule, since the hints don't do anything by themselves. From each project's documentation, on 2026-12-31:

| Agent | A tool with no rule set | Setting a rule for one tool |
| --- | --- | --- |
| OpenCode 2 | Allowed: its base policy allows every action | `permissions`, by `<server>_<tool>`, enforced inside its Code Mode too |
| pi | Runs: hints are passed on, for a permission extension to use | By an extension, on `tool_call` |

The documentation gives the rule beside the live server's configuration. For OpenCode:

```jsonc
{
  "mcp": {
    "servers": {
      "ha-live": {
        "type": "local",
        "command": ["uvx", "--from", "homeassistant-repl[mcp]", "ha-repl", "--server", "dev", "mcp", "live"]
      }
    }
  },
  "permissions": [{ "action": "ha-live_exec", "resource": "*", "effect": "ask" }]
}
```

### Commands to Match

`ha-repl find` and `ha-repl sql` do the same from a shell, so that a permission rule for shell commands can allow them by themselves, as it can `doctor` and `inspect`. `ha-repl find` works in API mode, and `ha-repl sql` needs the Live Server.

### What "Read-only" Has to Mean

- **No plugins in the read-only tools.** `ha-repl inspect` runs the user's [plugins](../../configuration/plugins.md) first, since it opens the same session as `exec`. Plugins are any Python, so the MCP tools leave them out, and only `exec` runs them
- **Arguments are data.** In live mode `find_entities` runs inside Home Assistant, with its arguments passed as data, never pasted in as Python
- **Shielding applies in live mode only**, as it does everywhere else. A hidden entity is still found by the API server and `ha-repl find`, since they read Home Assistant's own API. The documentation says so
- **Read-only isn't private.** `find_entities` and `sql` can return people's whereabouts and history, which go to the model's provider. The documentation says so where it shows how to allow them

### One Server, Chosen by the User

The Home Assistant to use is settled when the server starts, by `--server`, `HASS_SERVER` or `config.toml`, as for every other command. It isn't a tool argument, so an agent given the development instance can't pick the real one. Two instances are two entries in the agent's configuration, each with its own name and permissions.

### Tokens and Leases

A command lasts seconds, but an MCP server lasts as long as the agent's session, which matters for [access on a lease](../../usage/agents.md#keeping-access-on-a-lease):

- The connection is opened at the first call, and closed after a few idle minutes
- The token is resolved again for each new connection, and not kept between them, so a `token_command` whose lease has ended stops the next connection
- A token in the server's own environment can't be taken back while it runs. For a production instance the documentation says to use a `token_command`, or keep to `ha-repl exec` through the lease

### Sessions

Each live server process has a [session](../../usage/modes/exec_mode.md) name of its own, so two agents don't overwrite each other's variables. It's reset when the server stops, unless it was named with `-s` or `HASS_SESSION`. The look-ups have a connection apart from `exec`'s, so they aren't held up by it. An agent that cancels a call cancels the code running in Home Assistant, with the Live Server's existing `cancel` command.

### Dependency

The official Python SDK, `mcp`, as an optional extra, `homeassistant-repl[mcp]`. Installed beside `homeassistant-repl` 1.5.1, `mcp` 2.4.1 added 22 packages, among them a web server and `cryptography`, and took the environment from 77 MB to 102 MB. People who only want a shell shouldn't have to install that. `ha-repl mcp` without it says what to install.

### The Skill

It stays, and stays the way in for an agent with a shell. It gains a short section: use the MCP tools if they're there, and don't use the shell to get round a refused `exec`.

## What It Doesn't Do

**It isn't a security boundary.** An agent that has a shell, and can reach the token, can still run `ha-repl exec`. What the tools give is a clear question to approve, and a stop to accidents. The limits that hold are the ones there already: which instance, which token, for how long, and what the Live Server exposes.

Also out of scope:

- Being a general MCP server for Home Assistant, for asking about or controlling a home. There are others for that, and this is for developing and debugging
- An MCP server inside Home Assistant. It has one of its own
- Serving over HTTP, which would need its own authentication
- A tool for calling actions. In live mode `exec` does it, and the API server is one that can't change anything

## Phases

1. `ha-repl mcp`, the API server, with `doctor`, `find_entities` and `find_actions`, the connection handling, and the `ha-repl find` and `ha-repl sql` commands. Useful by itself, and can't change anything
2. `ha-repl mcp live`, with sessions and cancelling
3. Documentation: a page with a tested configuration for each of Claude Code, OpenCode and pi, and the skill's section

Each phase has tests against a mocked Home Assistant, and is checked with a real agent on a development instance. For phase 2 that includes confirming that an `exec` the user refuses never reaches Home Assistant.

## Alternatives Considered

- **Leave it at the skill.** No work, and still the widest reach, but permissions stay all or nothing
- **Permission rules on the shell command alone.** With `ha-repl find` and `ha-repl sql` that covers an agent with a shell, but not one without, and each call still connects again
- **One server, with `exec` behind an `--allow-exec` flag.** A second way of saying what the choice of mode says already
- **A plugin for each agent.** Each has its own language and API to keep up with, to do what one MCP server does for all of them. A pi extension could add confirmation, and an [OpenChamber](https://openchamber.dev) extension an object browser, but neither is needed for this
- **Speaking the protocol directly**, without the SDK. Fewer packages, but the protocol has had two styles of connection since its 2026-07-28 revision, and agents use both

## Decisions

- 2026-12-31: One MCP server for every agent, in the Python client, rather than a plugin for each. A native pi extension waits until someone asks for one
- 2026-12-31: No OpenChamber extension. Its audience is too small, for now, to be worth a separate JavaScript package
- 2026-12-31: Two servers, API and live, rather than one with a flag for `exec`. People choose live mode knowing what it needs and its dangers
- 2026-12-31: `ha-repl find` and `ha-repl sql` are added as commands too
- 2026-12-31: The tool is `find_entities`, giving entities only, though the object tree holds more
- 2026-12-31: The API server has `find_actions` too, since an agent often needs to know what an action takes
- 2026-12-31: It's for developing integrations, and isn't to become a general MCP server for Home Assistant. Changing a device is a use for it only as part of testing code that does so
- 2026-12-31: `exec` doesn't have `anthropic/requiresUserInteraction` in its `_meta`, which would make Claude Code ask before every use whatever the user's rules. It would be safe without a rule, but could never be allowed, even on a throwaway instance
- 2026-12-31: `exec`'s `timeout` stops code inside Home Assistant that never waits, by a timer signal set only while that code runs. Cancelling still can't, as it's the event loop that would hear of it
- 2026-12-31: Phase 3's page is [Agents](../../usage/agents.md#mcp-server), rather than one of its own. Refusing an `exec` was tried in OpenCode and in Claude Code, each with the documented `ask` rule: the user was asked, the agent stopped, and nothing was sent. pi has no such rule, and runs a tool without asking unless an extension does, so there was nothing to refuse there, and the page says so
