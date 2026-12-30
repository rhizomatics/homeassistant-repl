"""What Home Assistant has to offer inside a string, for complete.py's
`strings`: entity ids, action domains and names, and config entry ids,
chosen by the name the string is given to - a parameter, keyword or dict
key - so most of Home Assistant's own API, and most custom components',
complete without a list of methods to keep up to date. See RFC 0002.

Only reads what's already in memory: the state machine, the action
registry and the config entries. Called on the event loop, where they're
meant to be read.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from homeassistant.core import HomeAssistant

from .complete import ACTIONS, DOMAINS, ENTITY_IDS, ENTRY_IDS, Item, Strings
from .shield import Shield


def ha_strings(hass: HomeAssistant, shield: Shield) -> Strings:
    def strings(name: str, given: Mapping[str, str]) -> Iterable[Item] | None:
        if name in ENTITY_IDS:
            return [
                Item(state.entity_id, "entity", state.name)
                for state in hass.states.async_all()
                if not shield.hides(state.entity_id)
            ]
        if name in DOMAINS:
            return [
                Item(domain, "domain", f"{len(actions)} actions")
                for domain, actions in hass.services.async_services().items()
            ]
        if name in ACTIONS and (domain := given.get("domain")):
            return [Item(action, "action", domain) for action in hass.services.async_services_for_domain(domain)]
        if name in ENTRY_IDS:
            return [
                Item(entry.entry_id, "config entry", f"{entry.domain}: {entry.title}")
                for entry in hass.config_entries.async_entries()
            ]
        return None

    return strings
