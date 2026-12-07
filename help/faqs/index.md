# Frequently Asked Questions

## Why do I get `... not available: is the ha_repl_server integration installed ...`?

- **Cause**: the Live Server isn't installed, or Home Assistant hasn't been restarted since it was downloaded, so its commands don't exist
- **Resolution**: install it as described in [Server Installation](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#marketplace-component), restart Home Assistant, and add the integration. `api` mode works without it

## Why do I get `... failed: Home Assistant REPL integration is not loaded`?

- **Cause**: the integration is installed, but its entry isn't loaded - disabled, failed to start, or reloading
- **Resolution**: open **Settings → Devices & services → Home Assistant REPL**. Enable or reload the entry, and check the log for why it didn't start

## Why do I get `... failed: Unauthorized`?

- **Cause**: every command needs an administrator, and the token belongs to a user who isn't one
- **Resolution**: use a long-lived access token created by an administrator

## Why is `sql` missing, with a repair issue saying it couldn't be loaded?

- **Cause**: the packages `sql` needs couldn't be installed or imported - see [If `sql` Can't Be Loaded](https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#if-sql-cant-be-loaded)
- **Resolution**: if the cause has gone, such as no network while Home Assistant was starting, reload the integration. If `sql` can't run on this platform, switch it off under **Configure**, which also clears the repair issue

## Why does the shell say completion inside Home Assistant needs a newer Live Server?

- **Cause**: the shell is newer than the Live Server
- **Resolution**: update the Live Server in Marketplace and restart Home Assistant, so the two are on the same version

## Why does Home Assistant stop responding while code runs?

- **Cause**: the code is blocking Home Assistant's event loop - see [Known Limitations](https://homeassistant-repl.rhizomatics.org.uk/help/troubleshooting/#known-limitations)
- **Resolution**: if it doesn't finish, restart Home Assistant. Run blocking calls with `await hass.async_add_executor_job(...)` next time

## Why have variables gone from a session?

- **Cause**: the integration was reloaded - **Configure** was saved, or a time limit ran out - or Home Assistant restarted. The shell says which have gone when it reconnects after a restart
- **Resolution**: run the statements that made them again, or put the ones you always want in a [plugin](https://homeassistant-repl.rhizomatics.org.uk/configuration/plugins/index.md)
