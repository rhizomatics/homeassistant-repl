"""On while code is running in any live session - what the Stop button would
stop - with the sessions running it."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .entity import ActivityEntity
from .session import HaReplConfigEntry

# Nothing is polled: written when a run starts or stops.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaReplConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([RunningSensor(entry)])


class RunningSensor(ActivityEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.RUNNING

    def __init__(self, entry: HaReplConfigEntry) -> None:
        super().__init__(entry, "running")

    def _refresh(self) -> None:
        self._attr_is_on = bool(self._manager.running)
        self._attr_extra_state_attributes = {"sessions": self._manager.running}
