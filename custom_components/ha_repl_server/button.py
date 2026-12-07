"""A Stop button, on the integration's own device, stopping the code running
in every live session - from Home Assistant itself, a dashboard or an
automation, when the shell that started it can't (gone, or stuck waiting)."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .activity import activity
from .entity import HaReplEntity
from .session import HaReplConfigEntry

# Pressing only cancels tasks on the event loop: nothing to limit.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaReplConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([StopButton(entry)])


class StopButton(HaReplEntity, ButtonEntity):
    def __init__(self, entry: HaReplConfigEntry) -> None:
        super().__init__(entry, "stop")

    async def async_press(self) -> None:
        manager = self._manager
        who = "Home Assistant"
        if self._context and self._context.user_id:
            user = await self.hass.auth.async_get_user(self._context.user_id)
            who = user.name or user.id if user else who
        stopped = manager.cancel(None, f"Stopped by {who}, from the Stop button")
        act = activity(self.hass)
        act.ran(None, who, "stop")
        act.log(
            "%s stopped %s from the Stop button",
            who,
            ", ".join(f"session {name!r}" for name in stopped) or "nothing (none running)",
        )
