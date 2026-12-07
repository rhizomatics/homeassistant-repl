"""Sensors on who is using the Live Server, to watch or automate on: how many
clients are connected and since when, when the last one left, the last
command that ran something and who sent it, the sessions held, and the
commands and bytes in and out since Home Assistant started. See activity.py
for what a client is, and what's counted.

The last command and the last to leave are restored at a restart, which
would otherwise forget them just when they might be wanted. The totals start
again from nothing, which `total_increasing` tells the statistics."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    RestoreSensor,
    SensorDeviceClass,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import EntityCategory, UnitOfInformation
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.typing import StateType

from .activity import Activity, Command
from .entity import ActivityEntity
from .session import HaReplConfigEntry, SessionManager

# Nothing is polled or fetched: each sensor is written when activity.py says
# something changed.
PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class HaReplSensorDescription(SensorEntityDescription):
    value: Callable[[Activity, SessionManager], StateType | datetime]
    attributes: Callable[[Activity, SessionManager], dict[str, Any]] = lambda _a, _m: {}


def _last_command(act: Activity, _manager: SessionManager) -> dict[str, Any]:
    if (command := act.last_command) is None:
        return {}
    return {"user": command.user, "command_type": command.command_type, "session": command.session}


SENSORS = (
    HaReplSensorDescription(
        key="clients",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda act, _m: len(act.clients),
        attributes=lambda act, _m: {
            "users": sorted({c.user for c in act.clients.values()}),
            "clients": [c.as_dict() for c in act.clients.values()],
        },
    ),
    HaReplSensorDescription(
        key="connected_since",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda act, _m: act.connected_since,
    ),
    HaReplSensorDescription(
        key="last_disconnected",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda act, _m: act.last_disconnected,
        attributes=lambda act, _m: {"user": act.last_disconnected_user} if act.last_disconnected_user else {},
    ),
    HaReplSensorDescription(
        key="last_command",
        device_class=SensorDeviceClass.TIMESTAMP,
        value=lambda act, _m: act.last_command.at if act.last_command else None,
        attributes=_last_command,
    ),
    HaReplSensorDescription(
        key="commands",
        state_class=SensorStateClass.TOTAL_INCREASING,
        value=lambda act, _m: act.commands,
    ),
    HaReplSensorDescription(
        key="data_received",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.KIBIBYTES,
        suggested_display_precision=1,
        value=lambda act, _m: act.bytes_in,
    ),
    HaReplSensorDescription(
        key="data_sent",
        device_class=SensorDeviceClass.DATA_SIZE,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfInformation.BYTES,
        suggested_unit_of_measurement=UnitOfInformation.KIBIBYTES,
        suggested_display_precision=1,
        value=lambda act, _m: act.bytes_out,
    ),
    HaReplSensorDescription(
        key="sessions",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value=lambda _a, manager: len(manager.names),
        attributes=lambda _a, manager: {"names": manager.names},
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HaReplConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities(HaReplSensor(entry, description) for description in SENSORS)


class HaReplSensor(ActivityEntity, RestoreSensor):
    entity_description: HaReplSensorDescription  # ty: ignore[incompatible-mutable-override]
    # Each client's last command changes with every command: kept out of the
    # recorder, which has who is connected in `users` already.
    _unrecorded_attributes = frozenset({"clients"})

    def __init__(self, entry: HaReplConfigEntry, description: HaReplSensorDescription) -> None:
        super().__init__(entry, description.key)
        self.entity_description = description

    async def async_added_to_hass(self) -> None:
        # Restored first, so the first state written has it
        await self._restore()
        await super().async_added_to_hass()

    async def _restore(self) -> None:
        """Pick up, after a restart, when the last client left and the last
        command came - unless something has happened since."""
        key = self.entity_description.key
        if key not in ("last_disconnected", "last_command"):
            return
        act = self._activity
        if (act.last_disconnected if key == "last_disconnected" else act.last_command) is not None:
            return
        data = await self.async_get_last_sensor_data()
        state = await self.async_get_last_state()
        if data is None or not isinstance(data.native_value, datetime) or state is None:
            return
        attrs = state.attributes
        if key == "last_disconnected":
            act.last_disconnected = data.native_value
            act.last_disconnected_user = attrs.get("user")
        else:
            # 1.2.0 called `command_type` `command`
            command_type = attrs.get("command_type", attrs.get("command", ""))
            act.last_command = Command(data.native_value, attrs.get("user", ""), command_type, attrs.get("session"))

    def _refresh(self) -> None:
        description = self.entity_description
        self._attr_native_value = description.value(self._activity, self._manager)
        self._attr_extra_state_attributes = description.attributes(self._activity, self._manager)
