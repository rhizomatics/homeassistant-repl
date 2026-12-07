"""Switches for what live sessions are given, `hass` (with `ent_reg` and
`dev_reg`) and `sql`: the same options as Configure's, from a dashboard or an
automation. Switching either reloads the integration, as saving Configure
does, which ends the live sessions' server-side state.

Any user can call a switch's actions, not only admins, so switching one on
is refused to a user who isn't an admin: what's switched on is for admins
only. Switching off, which only takes something away, isn't. An automation
or script, with no user, can do either - only an admin can make one.

Switched either way here, a time limit set in Configure is dropped."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import Unauthorized
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CAPABILITIES
from .entity import HaReplEntity
from .session import HaReplConfigEntry

_LOGGER = logging.getLogger(__package__)

# Switching only updates the entry's options: nothing to limit.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaReplConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(ExposeSwitch(entry, name) for name in CAPABILITIES)


class ExposeSwitch(HaReplEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, entry: HaReplConfigEntry, name: str) -> None:
        super().__init__(entry, f"expose_{name}")
        self._name = name
        # Made afresh at each reload, which any change of options brings
        self._attr_is_on = bool(entry.options.get(f"expose_{name}", True))
        # When it switches itself off, if it has a time limit
        until = entry.options.get(f"expose_{name}_until")
        self._attr_extra_state_attributes = {"until": until} if until and self._attr_is_on else {}

    async def async_turn_on(self, **kwargs: Any) -> None:
        user = None
        if self._context and self._context.user_id:
            user = await self.hass.auth.async_get_user(self._context.user_id)
            if user is None or not user.is_admin:
                raise Unauthorized(context=self._context)
        self._switch(True, user.name if user else None)

    async def async_turn_off(self, **kwargs: Any) -> None:
        user = None
        if self._context and self._context.user_id:
            user = await self.hass.auth.async_get_user(self._context.user_id)
        self._switch(False, user.name if user else None)

    def _switch(self, on: bool, who: str | None) -> None:
        options = {**self._entry.options, f"expose_{self._name}": on}
        options.pop(f"expose_{self._name}_until", None)
        _LOGGER.warning(
            "Home Assistant REPL: %s switched `%s` %s",
            who or "Home Assistant",
            self._name,
            "on" if on else "off",
        )
        self.hass.config_entries.async_update_entry(self._entry, options=options)
        # a reload is how any change of options takes effect
        self.hass.config_entries.async_schedule_reload(self._entry.entry_id)
