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

To see what you can find out with it, see [Exploring from the Inside](https://homeassistant-repl.rhizomatics.org.uk/usage/exploring/index.md).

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

### When It's Already Running

`start --component` can't add an integration to one that's running. Either `stop` it, which deletes everything in it, and `start` again with every `--component` you want, or keep what's in it and link the integration yourself, in the `config` directory that `status` names:

```bash
ln -s "$PWD/custom_components/mything" CONFIG/custom_components/mything
ha-repl scratch restart
```

Name the link after the `domain` in `manifest.json`, and give the whole path to your code. What the manifest requires is installed when the integration is first set up, so that takes longer than usual. `status` doesn't list it, and it logs at `info` unless you add it to `logger` in `configuration.yaml`.

## With One From the Marketplace

Home Assistant 2026.12 has the [Marketplace](https://www.home-assistant.io/integrations/marketplace/) built in, so a scratch one does too, running already or not:

1. Open the address that `ha-repl scratch status` gives, and log in as `scratch`
1. Open the Marketplace, which isn't in the sidebar, by adding `/marketplace` to that address. Find the integration and choose **Install**. The first time, it asks you to accept the risks
1. Run `ha-repl scratch restart`, then set the integration up as you would your own

Integrations in its catalogue don't need a GitHub account. Adding one that isn't, from a GitHub link, does.

To do it from a script, or for a release that the Marketplace doesn't offer, download it and use `--component`. Many integrations attach a zip to each release, with `manifest.json` at the top of it, so unpack it into a directory of its own:

```bash
gh release download -R OWNER/REPO -p 'mything.zip'
unzip mything.zip -d mything
ha-repl scratch start --component mything
```

If there's no zip, clone the repository at the release's tag, and give its `custom_components/mything`. If there is one, prefer it, as the repository may not have built files such as a dashboard card's.

It runs as you, with [nothing to contain it](#what-it-isnt), so only install what you'd trust on your own machine.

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
