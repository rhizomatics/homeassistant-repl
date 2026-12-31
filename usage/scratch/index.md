# Scratch Home Assistant

One command starts a throwaway Home Assistant on your own machine, ready for `ha-repl`:

```bash
ha-repl scratch start
```

It has Home Assistant's demo devices, the Live Server, a user and a token, so there's nothing to configure:

```bash
ha-repl exec 'hass.states.get("light.kitchen_lights")'
ha-repl live
```

```bash
ha-repl scratch stop
```

`stop` deletes everything. If you forget, it does that by itself after 4 hours.

It needs [uv](https://docs.astral.sh/uv/getting-started/installation/), and Linux, macOS or WSL. There's no container, so Docker isn't needed. The first start downloads Home Assistant, which takes a minute or two. After that it's ready in about 20 seconds. Allow about 1 GB of disk and 330 MB of memory while it's there.

## Exploring from the Inside

Some of what Home Assistant does isn't clear from its source: it depends on what is loaded, on which class overrides what, and on the order things happen in. It's often quicker to ask one that's running. Here nothing is at stake, so you can go further than looking.

What does a light make of a colour it's given?

```bash
ha-repl exec - <<'PY'
await hass.services.async_call("light", "turn_on", {"entity_id": "light.bed_light", "rgb_color": [255, 128, 0]}, blocking=True)
{str(k): v for k, v in hass.states.get("light.bed_light").attributes.items() if "color" in k}
PY
```

The answer has the colour converted to `hs_color` and `xy_color`, and `color_mode` changed to `hs`.

Which of an entity's own methods does Home Assistant call for that, and in what order? Wrap them, and see:

```bash
ha-repl exec - <<'PY'
async def order(hass, entity_id):
    entity = hass.data["entity_components"]["light"].get_entity(entity_id)
    called = []
    for name in dir(type(entity)):
        method = getattr(entity, name) if name.startswith("async_") else None
        if callable(method):
            def watched(*args, _name=name, _method=method, **kwargs):
                called.append(_name)
                return _method(*args, **kwargs)
            setattr(entity, name, watched)
    await hass.services.async_call("light", "turn_on", {"entity_id": entity_id}, blocking=True)
    return called

await order(hass, "light.kitchen_lights")
PY
```

```text
['async_request_call', 'async_set_context', 'async_turn_on', 'async_write_ha_state']
```

`ha-repl scratch restart` puts everything you've changed in memory back as it was. For the object tree, `show()`, and `thing??` for a link to the source, use [the live shell](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/live_mode/index.md).

## With Your Integration

```bash
ha-repl scratch start --component custom_components/mything
```

It's linked, not copied, so after changing the code:

```bash
ha-repl scratch restart
```

That takes about 10 seconds, and keeps the configuration. What your integration's manifest requires is installed for you. Repeat `--component` to have more than one.

To set it up:

- **From the interface**, open the address that `ha-repl scratch status` gives, and log in as `scratch`. The password is in the file it names

- **From YAML**, edit `configuration.yaml` in the `config` directory it names, and restart

- **From code**, run its config flow:

  ```bash
  ha-repl exec 'await hass.config_entries.flow.async_init("mything", context={"source": "user"}, data={"host": "192.0.2.1"})'
  ```

Your integration logs at `debug` level, to the `log` that `status` names. Two errors in that log, about FFmpeg and `libturbojpeg`, are only from demo cameras on a machine without them.

## Options

| `ha-repl scratch start` |                                                                                  |
| ----------------------- | -------------------------------------------------------------------------------- |
| `--component PATH`      | An integration's own directory, the one with `manifest.json` in it               |
| `--ha-version VERSION`  | The Home Assistant to use, such as `2026.11.3` or a beta, rather than the latest |
| `--hours N`             | How long before it's stopped and deleted, up to 168: 4 unless given              |

- `ha-repl scratch status` says where it is and how long it has left. Its exit status is `1` if there isn't one
- `start` when it's running already gives it its hours again
- Every command gives JSON with `--json`, before `scratch`

There's one for each project, which is the git repository or worktree you're in. Agents working in separate worktrees don't share one.

## Which Server Is Used

`ha-repl` uses the scratch Home Assistant by itself only if you've set no other server and no token. If you have, name it:

```bash
ha-repl --server scratch exec '...'
```

It's never used in place of a server you've configured. See [Which Server Is Used](https://homeassistant-repl.rhizomatics.org.uk/configuration/client_configuration/#which-server-is-used).

## For Coding Agents

The [skill](https://homeassistant-repl.rhizomatics.org.uk/usage/agents/#the-skill) tells an agent to start one when it has no server to use, without asking: it's local, temporary, and holds nothing real. An [MCP server](https://homeassistant-repl.rhizomatics.org.uk/usage/agents/#mcp-server) with nothing else set uses it too, whichever was started first.

## What It Isn't

**It isn't a sandbox.** Home Assistant and your integration run as you, with everything you can reach, just as they do under `pytest`. Don't use it to try code you don't trust.

Only your own machine can connect to it, and its token is in a file only you can read. It isn't cut off from the network: Home Assistant and your integration can still reach out. For something others can open, or with add-ons or an MQTT broker, use a devcontainer or a preview environment.
