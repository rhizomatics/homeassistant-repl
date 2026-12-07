"""What every entity of the Live Server shares: the integration's own service
device, and for those showing what's going on, being told of each change by
activity.py rather than polled."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .activity import Activity, activity
from .const import DOMAIN
from .session import HaReplConfigEntry, SessionManager


class HaReplEntity(Entity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: HaReplConfigEntry, key: str) -> None:
        self._entry = entry
        self._manager: SessionManager = entry.runtime_data
        self._attr_translation_key = key
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            entry_type=DeviceEntryType.SERVICE,
        )


class ActivityEntity(HaReplEntity):
    """Updated whenever a client connects or leaves, a command runs, or a
    session is made, reset, or starts or stops running code."""

    @property
    def _activity(self) -> Activity:
        return activity(self.hass)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._refresh()
        self.async_on_remove(self._activity.listen(self._changed))

    def _changed(self) -> None:
        self._refresh()
        self.async_write_ha_state()

    def _refresh(self) -> None:
        """Set the entity's `_attr_`s from the activity and sessions now."""
        raise NotImplementedError
