# RFC0005 - MCP Server for Agents

| Raised | Status | Closed | Implementation |
| --- | --- | --- | --- |
| 2026-12-31 | Draft | | |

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

### Tools

| Tool | What it does | Built on | Read-only |
| --- | --- | --- | --- |
| `doctor` | Whether the configuration, connection, token and Live Server are in order | `ha-repl doctor` | Yes |
| `find` | Entities by path, name, domain, integration, area or label, with their states | `obj.find()` | Yes |
| `inspect` | What an expression names: type, signature, docstring and source | `ha-repl inspect` | Yes |
| `sql` | One `SELECT` on the recorder | `sql()` | Yes |
| `exec` | Any Python, as `ha-repl exec` runs it | `ha-repl exec` | No |

- Each tool carries MCP's `readOnlyHint` and `destructiveHint`
- Results are the same JSON as the commands give with `--json`, cut to a default length as `--max-output` does, and saying so
- `sql` and `find` have a row limit, low by default
- The server's `instructions` hold the few rules that matter most, on personal data and shielded entities. The rest stays in the skill, so there's one text to maintain

### `exec` Is Asked For

By default the server offers only the four read-only tools. `ha-repl mcp --allow-exec` adds `exec`.

This is because the hints don't do anything by themselves. From each project's documentation, on 2026-12-31:

| Agent | A tool with no rule set | Setting a rule for one tool |
| --- | --- | --- |
| OpenCode 2 | Allowed: its base policy allows every action | `permissions`, by `<server>_<tool>`, enforced inside its Code Mode too |
| pi | Runs: hints are passed on, for a permission extension to use | By an extension, on `tool_call` |

So a server that offered `exec` from the start would, in both, run any Python inside Home Assistant without asking. That's against the first [design principle](../design_principles.md), safe-ish by default.

With `--allow-exec`, the documentation gives the rule to go with it. For OpenCode:

```jsonc
{
  "mcp": {
    "servers": {
      "ha-repl": {
        "type": "local",
        "command": ["uvx", "--from", "homeassistant-repl[mcp]", "ha-repl", "--server", "dev", "mcp", "--allow-exec"]
      }
    }
  },
  "permissions": [{ "action": "ha-repl_exec", "resource": "*", "effect": "ask" }]
}
```

### What "Read-only" Has to Mean

- **No plugins in the read-only tools.** `ha-repl inspect` runs the user's [plugins](../../configuration/plugins.md) first, since it opens the same session as `exec`. Plugins are any Python, so the MCP tools leave them out, and only `exec` runs them
- **`find` builds its own code**, with its arguments passed as data, never pasted in as Python
- **`find` goes through the Live Server where there is one**, so hidden entities stay hidden. Without one it reads Home Assistant's own API, as API mode does, where shielding doesn't apply. The result says which was used
- **Read-only isn't private.** `find` and `sql` can return people's whereabouts and history, which go to the model's provider. The documentation says so where it shows how to allow them

### One Server, Chosen by the User

The Home Assistant to use is settled when the server starts, by `--server`, `HASS_SERVER` or `config.toml`, as for every other command. It isn't a tool argument, so an agent given the development instance can't pick the real one. Two instances are two entries in the agent's configuration, each with its own name and permissions.

### Tokens and Leases

A command lasts seconds, but an MCP server lasts as long as the agent's session, which matters for [access on a lease](../../usage/agents.md#keeping-access-on-a-lease):

- The connection is opened at the first call, and closed after a few idle minutes
- The token is resolved again for each new connection, and not kept between them, so a `token_command` whose lease has ended stops the next connection
- A token in the server's own environment can't be taken back while it runs. For a production instance the documentation says to use a `token_command`, or keep to `ha-repl exec` through the lease

### Sessions

Each server process has a [session](../../usage/modes/exec_mode.md) name of its own, so two agents don't overwrite each other's variables. It's reset when the server stops. An agent that cancels a call cancels the code running in Home Assistant, with the Live Server's existing `cancel` command.

### Dependency

The official Python SDK, `mcp`, as an optional extra, `homeassistant-repl[mcp]`. Installed beside `homeassistant-repl` 1.5.1, `mcp` 2.4.1 added 22 packages, among them a web server and `cryptography`, and took the environment from 77 MB to 102 MB. People who only want a shell shouldn't have to install that. `ha-repl mcp` without it says what to install.

### The Skill

It stays, and stays the way in for an agent with a shell. It gains a short section: use the MCP tools if they're there, and don't use the shell to get round a refused `exec`.

## What It Doesn't Do

**It isn't a security boundary.** An agent that has a shell, and can reach the token, can still run `ha-repl exec`. What the tools give is a clear question to approve, and a stop to accidents. The limits that hold are the ones there already: which instance, which token, for how long, and what the Live Server exposes.

Also out of scope:

- An MCP server inside Home Assistant. It has one of its own, for controlling a home by voice or chat, and this is for developing and debugging
- Serving over HTTP, which would need its own authentication
- A separate tool for calling actions. `exec` does it, and an action is as much of a change

## Phases

1. `doctor`, `find`, `inspect` and `sql`, with the connection handling. Useful by itself, and can't change anything
2. `exec`, behind `--allow-exec`, with sessions and cancelling
3. Documentation: a page with a tested configuration for each of Claude Code, OpenCode and pi, and the skill's section

Each phase has tests against a mocked Live Server, and is checked with a real agent on a development instance. For phase 2 that includes confirming that a refused `exec` never reaches Home Assistant.

## Alternatives Considered

- **Leave it at the skill.** No work, and still the widest reach, but permissions stay all or nothing
- **Permission rules on the shell command.** `ha-repl --json inspect *` can be allowed by itself today, and `doctor` too. But `sql` and `find` go through `exec`, so there's no rule for them. New `ha-repl sql` and `ha-repl find` commands would fix that without MCP, for agents with a shell. They'd be cheap to add alongside, since the code is shared
- **A plugin for each agent.** Each has its own language and API to keep up with, to do what one MCP server does for all of them. A pi extension could add confirmation, and an [OpenChamber](https://openchamber.dev) extension an object browser, but neither is needed for this
- **Speaking the protocol directly**, without the SDK. Fewer packages, but the protocol has had two styles of connection since its 2026-07-28 revision, and agents use both

## Open Questions

1. Is `exec` off by default right, or is it enough to document the permission rule?
2. Should `ha-repl sql` and `ha-repl find` be added as commands too, so that a shell rule can allow them?
3. Is the name `find` right for a tool, where an agent sees it with no `obj` in front, or is `find_entities` clearer?

## Decisions

- 2026-12-31: One MCP server for every agent, in the Python client, rather than a plugin for each. A native pi extension waits until someone asks for one
- 2026-12-31: No OpenChamber extension. Its audience is too small, for now, to be worth a separate JavaScript package
