# Known Limitations

## Live Server

What the Live Server doesn't do, by design:

- **Code inside Home Assistant runs on its event loop.** Code that blocks it - `time.sleep()`, a blocking HTTP call - holds up all of Home Assistant while it runs, and can't be stopped by Ctrl-C or the Stop button. `await` asynchronous calls, and run blocking ones with `await hass.async_add_executor_job(...)`
- **A session's variables inside Home Assistant last until the integration reloads or Home Assistant restarts.** Saving **Configure**, or a time limit running out, reloads it. Nothing is written to disk
- **One statement at a time per session.** A second command waits for the first to finish; completion still answers meanwhile
- **Only plain data crosses between the shell and Home Assistant** - strings, numbers, and lists and dicts of them. See [What Runs Where](../modes/live_mode.md#what-runs-where)
- **The shell and the Live Server are released together.** Different versions may work with each other for point releases, but aren't tested that way
- **`sql` needs a build of `nanoarrow` for the platform Home Assistant runs on.** Where there isn't one, `sql` is switched off and everything else works
- **It isn't a debugger.** There are no breakpoints or stepping through code