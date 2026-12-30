# Server Installation

This step is only required if you need to use Live or Exec mode - it's not needed for the simpler API mode.

This is a powerful component, so treat with care, especially if its on your home server. It has controls to limit it to Home Assistant API and/or SQL access.

## Marketplace Component

A Home Assistant Marketplace (HACS on older versions of Home Assistant) component that taps into the Home Assistant and acts as a session server over web sockets. It has been designed for HomeAssistant 2026.8 or greater.

Needed for `live` mode only, since `api` mode only uses standard Home Assistant APIs.

Install via Marketplace (in the *Tools* page), its one of the built-in repos, so can be found in the main catalogue:

- Search for *Home Assistant REPL* in the Marketplace menu and choose *Download*
- Restart Home Assistant for it to recognize the new custom component available
- From **Settings → Devices & services → Add integration** find **Home Assistant REPL Server** in the list and install, there's no further config needed
- The component will quiz you first to make sure you know what you're doing
- Alternatively add `ha_repl_server:` to `configuration.yaml`, which is imported as a config entry)

### If `sql` Can't Be Loaded

`sql` needs two Python packages beyond Home Assistant itself, `nanoarrow` and `sqlparse`, which are among the integration's listed requirements, so Home Assistant installs them with it. Should `nanoarrow` still fail to load - its native library broken, say - only `sql` is switched off. `hass`, `obj` and everything else still work, a repair issue and the log say why `sql` isn't there, and so does the shell when it starts.

### Limiting What Is Exposed

**Configure**, on the integration's own page, has a switch for each of the two things a live session can reach: `hass`, and `sql`.

Each switch has a time limit beside it, in minutes. Enter one and that capability is switched off again once the time is up, as if from the form - so it can be opened up for one piece of work without being left on. Leave the limit empty and it stays on.

The same two switches are also entities on the integration's device, **Expose hass** and **Expose sql**, to use from a dashboard or an automation - to switch `hass` off overnight, say. While one has a time limit running, its `until` attribute says when it ends. Switching either entity drops that limit.

- **Only an admin can switch one on.** Any Home Assistant user can use a switch, so turning one on is refused to a user who isn't an admin. Turning one off, which only takes access away, is open to anyone who can use the switch. An automation or script can do either, since only an admin can make one
- Switching either way reloads the integration, as saving **Configure** does
- The limit is counted from when the form is saved, and carries on through a restart of Home Assistant
- Opening **Configure** again shows the minutes left, to change, or to clear for no limit
- Saving the form, or a limit running out, reloads the integration, which ends any live sessions' server-side state

### Shielding Entities

**Configure** has a **Shielded entities** section, for entities a shell or an agent should leave alone - the switches that open your firewall, say, or a door lock. There are two lists:

|               | Hidden                                 | Read-only                                                                                                                                                   |
| ------------- | -------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `obj`         | Not there                              | A copy with its state and attributes, as [API mode](https://homeassistant-repl.rhizomatics.org.uk/usage/modes/api_mode/index.md) gives, and nothing to call |
| `hass.states` | Not there                              | There to read, and can't be written                                                                                                                         |
| Actions       | Refused                                | Refused                                                                                                                                                     |
| Completion    | Not offered                            | Offered                                                                                                                                                     |
| `sql`         | Its states and statistics are left out | There to query                                                                                                                                              |

An action is refused, with a `ShieldedError`, if it would reach a shielded entity in any of these ways: by entity id, by area, device, floor or label, with `entity_id: all`, or through a group or scene that includes it. None of it is run, rather than running it on the rest. One domain's own action, such as `light.turn_on`, can still be used on an area where only a switch is shielded. This is so whether it's called from `hass.services` or `obj`.

An entity given a new entity id stays shielded under it. Saving the form reloads the integration, which ends any live sessions' server-side state.

A guard against mistakes, not a security boundary

Live and exec mode run any Python inside Home Assistant, so code that sets out to get round this can. To keep something from someone you don't trust, don't give them an administrator's token.

These aren't covered:

- **API mode, and `hass_api` in any mode.** They use Home Assistant's own API, with the token's own access, and never come through the Live Server
- **Scripts and automations that act on a shielded entity.** Shield those too. The same goes for an action that has an effect some other way, such as publishing the MQTT message a switch listens for
- **The registries**, `ent_reg` and `dev_reg`: a hidden entity's name, integration and area are still listed there, and either kind can be disabled, renamed or removed
- **Events.** A listener on `hass.bus` hears of every entity, and in `sql` the `events`, `event_data` and `state_attributes` tables have what the recorder kept about them
- **Home Assistant's own Debug console**, which has a `hass` of its own

While anything is hidden, a query has to name the recorder's tables without their schema: `states`, not `main.states`.

### Completion's Limits

**Configure** also has a **Limits** section, folded away, setting how much one completion answer can hold, and how long it may take to find it: 500 items and 500 milliseconds unless changed. They keep completing through something very large - every path of a big `obj`, say - from holding up Home Assistant. An answer cut short by either still shows what it found, and narrows as more is typed.

### Watching Who Uses It

The integration's device has sensors on who is using it, to watch on a dashboard or to trigger an automation, such as a notification whenever someone connects. The integration comes with a [dashboard](https://homeassistant-repl.rhizomatics.org.uk/usage/dashboard/index.md) for them, added from Home Assistant's Community dashboards:

| Entity                | What it shows                                                                                                                           |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------------- |
| **Connected clients** | How many shells, `ha-repl exec` calls and editors are connected now                                                                     |
| **Connected since**   | When the client connected longest is connected since, or unknown with none                                                              |
| **Last disconnected** | When a client last disconnected                                                                                                         |
| **Last command**      | When code, a query, a stop or a reset last came, with the `command_type` (`exec`, `sql`, `cancel`, `reset` or `stop`) and the `session` |
| **Commands**          | How many commands have come since Home Assistant started, from every client                                                             |
| **Data received**     | How much has come from clients since Home Assistant started, in KiB unless changed: every message, completions included                 |
| **Data sent**         | How much has gone back to clients since Home Assistant started                                                                          |
| **Running code**      | On while code is running in any session - what **Stop running code** would stop - with the `sessions` running it                        |
| **Sessions**          | How many named sessions Home Assistant holds, with their `names`                                                                        |

Who - each client's user and address, when it connected, how many commands it has run and in which sessions, and its data in and out, and who last sent a command and last disconnected - isn't in these entities' attributes, since every Home Assistant user can read those, admin or not. Admins see it on the dashboard's **Who is connected** card, which asks the server for it with the admin-only `ha_repl_server/clients` websocket command. The log has it too.

A client is counted from its first command until its connection closes. Completing as you type counts as connecting, but isn't a command. **Last command** and **Last disconnected** carry on through a restart. **Commands**, **Data received** and **Data sent** start again from nothing at a restart, but not at a reload, such as saving **Configure**; Home Assistant keeps their long-term statistics across restarts.

Data sent is exact. Data received is close, a little over what came, as the server counts each message encoded again with its defaults filled in, rather than as it arrived. A change in data alone shows in these sensors and on the **Who is connected** card at most every 10 seconds, so a burst of completions as you type doesn't write a state for each; a command, a connection or a disconnection shows at once.

### Stopping Code and the Log

The integration's device has a **Stop running code** button. Pressing it stops whatever is running in every live session - for when the shell that started it has gone, or from a dashboard or automation. Ctrl-C in the shell does the same for its own session.

Every command a shell sends is written to the Home Assistant log, with the user who sent it: the code run and how it went (its value or error, and how long it took), each SQL query and how many rows it returned, and each stop and reset, as is each client connecting and disconnecting. **Configure** sets the level they're logged at, `info` unless changed, or `debug` or `warning`. Something that went wrong - code that raised an error or was stopped, a query that failed, a run cut off by its connection closing - is logged a level higher: at `warning`, or at `error` if the level chosen is `warning`.

Home Assistant's log shows `warning` and above unless told otherwise, so at `info` only what went wrong shows. To see every command, choose `warning` in **Configure**, or keep `info` and add this to `configuration.yaml`:

```yaml
logger:
  logs:
    custom_components.ha_repl_server.commands: info
```

The commands have that logger of their own, so this shows them without the rest of the integration's `info`.

### Removing

1. If `ha_repl_server:` is in `configuration.yaml`, take it out first. Otherwise the entry is imported again at the next restart
1. In **Settings → Devices & services → Home Assistant REPL**, open the three-dot menu and choose **Delete**. Any live sessions end, and the Stop button and the integration's device go with it
1. In Marketplace, open *Home Assistant REPL* and choose **Remove**, then restart Home Assistant

`nanoarrow`, `pygments` and `sqlparse`, installed with the integration, stay in Home Assistant's Python environment until it is next rebuilt (as on an upgrade). Nothing uses them.

See the [Known Limitations](https://homeassistant-repl.rhizomatics.org.uk/help/troubleshooting/#known-limitations) for what the server can't do.
