"""Diagnostics for the Live Server: how it's configured, what loaded, and the
sessions it holds - by name and variable name only, never a variable's value,
which could be anything a session has computed or fetched. And how much it's
being used, but not by whom or from where: diagnostics get attached to public
issues, and the sensors already say who, to those who can see them."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .activity import activity
from .const import DOMAIN, HIDDEN_ENTITIES, READ_ONLY_ENTITIES
from .session import HaReplConfigEntry


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: HaReplConfigEntry) -> dict[str, Any]:
    manager = entry.runtime_data
    act = activity(hass)
    integration = await async_get_integration(hass, DOMAIN)
    return {
        "version": integration.version,
        # Switches, time limits and completion limits: no secrets among them.
        # Which entities are shielded says what there is to protect, so only
        # how many.
        "options": {k: v for k, v in entry.options.items() if k not in (HIDDEN_ENTITIES, READ_ONLY_ENTITIES)},
        "shielded": {"hidden": len(manager.shield.hidden), "read_only": len(manager.shield.read_only)},
        "sql": {
            "available": manager.has_feature("sql"),
            "unavailable_because": manager.unavailable.get("sql"),
        },
        "complete": {
            "limit": manager.complete_limit,
            "budget_seconds": manager.complete_budget,
        },
        "sessions": manager.describe(),
        "activity": {
            "clients": len(act.clients),
            "connected_since": act.connected_since,
            "last_disconnected": act.last_disconnected,
            "last_command": None
            if act.last_command is None
            else {"at": act.last_command.at, "command_type": act.last_command.command_type},
            "running": manager.running,
            "commands": act.commands,
            "bytes_in": act.bytes_in,
            "bytes_out": act.bytes_out,
        },
    }
