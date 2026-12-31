---
icon: material/wrench-outline
title: Troubleshooting
description: Known limitations of Home Assistant REPL, and how to report a problem.
---

# Troubleshooting


## Checking the Setup

`ha-repl doctor` checks everything `ha-repl` needs, in order, and says what to do about anything that's wrong:

```bash
$ ha-repl doctor
ok       configuration  1 named server
ok       server         dev (ws://localhost:8123/api/websocket), token from config.toml's `token_command`
ok       connection     Home Assistant answers
ok       token          accepted
ok       live server    v1.5.0
ok       versions       client and Live Server match
ok       hass           switched on
warning  sql            switched off in the Live Server's options, perhaps on purpose
                        Its owner can switch on Expose sql
```

It takes the same `--server` and `--token` as any other command. It runs no code or plugins inside Home Assistant, and says where the token comes from without showing it. It does show the server's address, so check before posting the output anywhere.

The exit status is `1` if any check failed. A warning, for something that may well be intended, leaves it at `0`. With `ha-repl --json doctor` the result is an object with `ok`, and `checks`, each with a `name`, `status`, `message` and `hint`.

API mode needs only the first four: without the Live Server, that check fails but `ha-repl api` still works.

## Reporting a Problem with Server Integration

Download the diagnostics from the entry's menu (⋮ > **Download diagnostics**) and attach them to an
[issue](https://github.com/rhizomatics/homeassistant-repl/issues). Check the contents of the diagnostic bundle to make sure the integration has correctly removed or redacted any information that shouldn't be shared.

## Using `ha-repl` for `ha-repl`

Agents find `ha-repl` useful in diagnosing issues, even for `ha-repl` itself.


## Known Limitations

### Live Server

What the Live Server doesn't do, by design:

- **Code inside Home Assistant runs on its event loop.** Code that blocks it - `time.sleep()`, a blocking HTTP call - holds up all of Home Assistant while it runs, and can't be stopped by Ctrl-C or the Stop button. Only a [timeout](../usage/modes/exec_mode.md) given beforehand, `ha-repl exec -t 30`, stops it. `await` asynchronous calls, and run blocking ones with `await hass.async_add_executor_job(...)`
- **A session's variables inside Home Assistant last until the integration reloads or Home Assistant restarts.** Saving **Configure**, or a time limit running out, reloads it. Nothing is written to disk
- **One statement at a time per session.** A second command waits for the first to finish; completion still answers meanwhile
- **Only plain data crosses between the shell and Home Assistant** - strings, numbers, and lists and dicts of them. See [What Runs Where](../usage/modes/live_mode.md#what-runs-where)
- **The shell and the Live Server are released together.** Different versions may work with each other for point releases, but aren't tested that way
- **It isn't a debugger.** There are no breakpoints or stepping through code