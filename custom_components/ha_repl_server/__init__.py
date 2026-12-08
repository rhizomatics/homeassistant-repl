"""Home Assistant REPL: a live Python REPL inside Home Assistant, served over the websocket API.

Set up from Settings > Devices & services > Add integration, or with `ha_repl_server:` in
configuration.yaml (imported as a config entry). Executes arbitrary code as admin; never
enable it on an instance where admin accounts are not fully trusted.
"""

from __future__ import annotations

import logging
from datetime import datetime
from importlib import import_module
from pathlib import Path
from typing import Any

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import SOURCE_IMPORT, ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_point_in_utc_time
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration
from homeassistant.requirements import RequirementsNotFound, async_process_requirements
from homeassistant.util import dt as dt_util

from . import websocket_api
from .activity import LEVELS, activity
from .const import (
    CAPABILITIES,
    DEFAULT_COMMAND_LOG_LEVEL,
    DEFAULT_COMPLETE_BUDGET_MS,
    DEFAULT_COMPLETE_LIMIT,
    DOMAIN,
    SQL_REQUIREMENTS,
)
from .objtree import ObjTree
from .session import HaReplConfigEntry, SessionManager

_LOGGER = logging.getLogger(__name__)

SQL_ISSUE = "sql_unavailable"
SQL_DOCS = "https://homeassistant-repl.rhizomatics.org.uk/configuration/server_install/#if-sql-cant-be-loaded"

CONFIG_SCHEMA = cv.empty_config_schema(DOMAIN)

# The dashboard strategy (frontend/ha-repl-dashboard.js), listed under
# Community dashboards when adding a dashboard.
DASHBOARD_JS = Path(__file__).parent / "frontend" / "ha-repl-dashboard.js"
DASHBOARD_URL = f"/{DOMAIN}/ha-repl-dashboard.js"

# The Stop button (button.py), who is using it (sensor.py, binary_sensor.py)
# and what live sessions are given (switch.py).
PLATFORMS = [Platform.BINARY_SENSOR, Platform.BUTTON, Platform.SENSOR, Platform.SWITCH]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    # Commands stay registered for the life of the process (HA has no unregister);
    # they report an error while no config entry is loaded.
    websocket_api.async_register(hass)
    await _async_register_dashboard(hass)
    if DOMAIN in config:
        hass.async_create_task(hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_IMPORT}, data={}))
    return True


async def _async_register_dashboard(hass: HomeAssistant) -> None:
    """Serve the dashboard strategy and load it into every frontend, once
    for the life of the process, like the commands (a route can't be
    removed). The frontend is an after_dependency, not a dependency: without
    it there is nothing to show a dashboard in."""
    if "frontend" not in hass.config.components:
        return
    await hass.http.async_register_static_paths([
        StaticPathConfig(DASHBOARD_URL, str(DASHBOARD_JS), cache_headers=True)
    ])
    # The version in the URL makes a browser fetch it again after an upgrade.
    integration = await async_get_integration(hass, DOMAIN)
    add_extra_js_url(hass, f"{DASHBOARD_URL}?v={integration.version}")


def _switch_off(hass: HomeAssistant, entry: ConfigEntry, names: list[str]) -> None:
    """Record in the entry's options that the time limit on each of these
    has run out: switched off, as if from Configure, with no limit left."""
    options = dict(entry.options)
    for name in names:
        options[f"expose_{name}"] = False
        options.pop(f"expose_{name}_until", None)
        _LOGGER.warning("Home Assistant REPL: time limit on `%s` reached", name)
    hass.config_entries.async_update_entry(entry, options=options)


def _apply_time_limits(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Switch off what ran out of time while this wasn't running, and
    arrange for the rest to be when their time comes."""
    now = dt_util.utcnow()
    limits = {
        name: until
        for name in CAPABILITIES
        if entry.options.get(f"expose_{name}", True)
        and (until := dt_util.parse_datetime(entry.options.get(f"expose_{name}_until") or ""))
    }
    if expired := [name for name, until in limits.items() if until <= now]:
        _switch_off(hass, entry, expired)

    def _expire(name: str) -> Any:
        @callback
        def expire(_now: datetime) -> None:
            _switch_off(hass, entry, [name])
            # a reload is how any change of options takes effect
            hass.config_entries.async_schedule_reload(entry.entry_id)

        return expire

    for name, until in limits.items():
        if name not in expired:
            entry.async_on_unload(async_track_point_in_utc_time(hass, _expire(name), until))


async def async_setup_entry(hass: HomeAssistant, entry: HaReplConfigEntry) -> bool:
    _apply_time_limits(hass, entry)
    # In entry.options, not entry.data: editable after setup via Configure
    # (see config_flow.py's HaReplServerOptionsFlow), not fixed at creation.
    # Missing (not just False) means an entry from before these existed -
    # both default on, matching that version's always-on behaviour.
    bindings: dict[str, Any] = {"obj": ObjTree(hass)}
    if entry.options.get("expose_hass", True):
        bindings["hass"] = hass
        # The registries most code starts from, without the import and
        # async_get() each time. With `hass`, since they can change what's
        # registered as freely as it can.
        bindings["ent_reg"] = er.async_get(hass)
        bindings["dev_reg"] = dr.async_get(hass)
    # sql isn't a session binding: the client's own `sql` object fetches
    # Arrow data through ha_repl_server/sql, which checks this feature.
    features: set[str] = set()
    unavailable: dict[str, str] = {}
    if entry.options.get("expose_sql", True):
        if (reason := await _load_sql(hass)) is None:
            features.add("sql")
        else:
            unavailable["sql"] = reason
            _LOGGER.warning(
                "Home Assistant REPL: sql is unavailable, everything else works: %s",
                reason,
            )
    _report_sql(hass, unavailable.get("sql"))

    act = activity(hass)
    act.level = LEVELS[entry.options.get("command_log_level", DEFAULT_COMMAND_LOG_LEVEL)]
    entry.runtime_data = SessionManager(
        bindings,
        frozenset(features),
        complete_limit=entry.options.get("complete_limit", DEFAULT_COMPLETE_LIMIT),
        complete_budget=entry.options.get("complete_budget_ms", DEFAULT_COMPLETE_BUDGET_MS) / 1000,
        unavailable=unavailable,
        on_change=act.changed,
    )
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _LOGGER.warning("Home Assistant REPL is enabled: admin users can execute arbitrary Python in this instance")
    return True


def _report_sql(hass: HomeAssistant, reason: str | None) -> None:
    """A repair issue while sql is wanted but couldn't be loaded, which a
    reload can fix once the cause has gone, or switching sql off can end -
    and none once it loads, or is switched off."""
    if reason is None:
        ir.async_delete_issue(hass, DOMAIN, SQL_ISSUE)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        SQL_ISSUE,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=SQL_ISSUE,
        translation_placeholders={"reason": reason},
        learn_more_url=SQL_DOCS,
    )


async def _load_sql(hass: HomeAssistant) -> str | None:
    """Install and import what `sql` needs. None if that worked, otherwise
    why not - for `sql` alone to be switched off."""
    try:
        await async_process_requirements(hass, DOMAIN, SQL_REQUIREMENTS, is_built_in=False)
        # In the executor: an import reads files, which the loop mustn't.
        await hass.async_add_executor_job(import_module, f"{__package__}.sql")
    except (RequirementsNotFound, ImportError) as err:
        return f"{type(err).__name__}: {err}"
    return None


async def async_unload_entry(hass: HomeAssistant, entry: HaReplConfigEntry) -> bool:
    if not await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        return False
    entry.runtime_data.cancel(None, "Stopped: Home Assistant REPL unloaded")
    return True
